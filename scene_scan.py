"""Read-only, local shot and phrase suggestions. No ComfyUI model or edit."""
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np


RATE = 16000
MAX_SECONDS = 600
MAX_FRAMES = MAX_SECONDS * 120
MAX_LINES = 256
MODES = ("dialogue", "singing", "animation")
LOCAL_INPUT = ("-protocol_whitelist", "file", "-format_whitelist",
               "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav")


def _run(args, timeout, cwd=None):
    try:
        return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The scan timed out. Try a shorter clip.") from exc
    except subprocess.CalledProcessError as exc:
        raise ValueError("FFmpeg could not read this source. Check the media or try a shorter file.") from exc


def _probe(path):
    if not path.is_file():
        raise ValueError("The source file is missing.")
    fields = ("format=format_name,start_time,duration:stream=codec_type,start_time,duration,"
              "sample_rate,channels,width,height:stream_disposition=attached_pic")
    raw = _run(["ffprobe", "-v", "error", *LOCAL_INPUT,
                "-show_entries", fields, "-of", "json", str(path)], 15)
    data = json.loads(raw)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video, audio = [next((s for s in streams if s.get("codec_type") == k), None)
                    for k in ("video", "audio")]
    duration = float(fmt.get("duration") or 0)
    if not 0 < duration <= MAX_SECONDS:
        raise ValueError("Choose a clip with known duration up to 10 minutes.")
    if audio and not (1 <= int(audio.get("channels", 0)) <= 32 and
                      8000 <= int(audio.get("sample_rate", 0)) <= 384000):
        raise ValueError("Unsupported audio channel count or sample rate.")
    start = float(fmt.get("start_time", 0))
    for stream in (video, audio):
        if stream is not None:
            offset = float(stream.get("start_time", start)) - start
            length = float(stream.get("duration", duration))
            if not -.1 <= offset < duration or not 0 < length <= MAX_SECONDS:
                raise ValueError("Invalid media timestamps.")
            stream["offset"] = max(0., offset)
    return fmt.get("format_name"), duration, video, audio


def _video(path, duration):
    # Use integer presentation timestamps. Sampling by frame index drifts on VFR.
    vf = ("scale=128:72:flags=area,format=yuv420p,settb=AVTB,select=gte(scene\\,0),"
          "metadata=print:key=lavfi.scene_score:file=frames.txt,"
          "scale=32:18:flags=area,format=gray")
    with tempfile.TemporaryDirectory(prefix="studio-scan-") as tmp:
        raw = _run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "4",
                    *LOCAL_INPUT, "-i", str(path), "-an", "-map", "0:v:0",
                    "-filter_threads", "2", "-vf", vf, "-fps_mode", "passthrough",
                    "-frames:v", str(MAX_FRAMES+1), "-f", "rawvideo", "-"], 180, tmp)
        log = (Path(tmp)/"frames.txt").read_text(encoding="ascii")
    t = np.array([int(p) for p in re.findall(r"\bpts:\s*(-?\d+)", log)])/1e6
    scores = np.array([float(v) for v in re.findall(r"scene_score=([0-9.]+)", log)])
    if len(t) > MAX_FRAMES:
        raise ValueError("Too many frames for this scan. Try a shorter clip.")
    if (not len(t) or len(t) != len(scores) or len(raw) != len(t)*576
            or t[0] < -.001 or np.any(np.diff(t) <= 0) or t[-1] >= duration):
        raise ValueError("The video needs valid, increasing picture timestamps.")
    frames = np.frombuffer(raw, "u1").reshape(-1, 576)
    return t, scores, frames


def _audio(path, seconds):
    # Normalize gaps relative to the first audio sample. scan() restores
    # the initial stream delay on the common presentation clock.
    af = f"asetpts=PTS-STARTPTS,aresample={RATE}:async=1:first_pts=0:min_hard_comp=0.005"
    raw = _run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "2",
                *LOCAL_INPUT, "-i", str(path), "-map", "0:a:0", "-vn",
                "-af", af, "-t", str(seconds), "-ac", "1", "-f", "f32le", "-"], 65)
    data = np.frombuffer(raw, "<f4")
    if not len(data) or not np.isfinite(data).all():
        raise ValueError("Could not read finite audio samples.")
    return data


def _runs(active):
    """Start inclusive, end exclusive."""
    return np.flatnonzero(np.diff(np.r_[False, active, False])).reshape(-1, 2).tolist()


def _shots(t, scores, frames):
    cuts = []
    for i in np.flatnonzero(scores >= .20):
        if i == 0:
            continue
        lo, hi = np.searchsorted(t, [t[i]-.20, t[i]+.20])
        near = max(scores[lo:i].max(initial=0), scores[i+1:hi].max(initial=0))
        if scores[i] < .30 and scores[i] < 2.4 * near:
            continue
        # Reject the leading and trailing edges of brief flashes.
        a = frames[max(i-16, np.searchsorted(t, t[i]-.13)):i].astype("f")
        b = frames[i:min(i+16, np.searchsorted(t, t[i]+.13))]
        diff = np.abs(a[:, None] - b[None, :]).mean(-1)
        if diff.min() >= min(255*.046, .24*diff[-1, 0]):
            cuts.append(int(i))
    if len(cuts) > 2048:
        raise ValueError("Too many picture changes. Check for flashing or choose a shorter shot.")

    # Flag smooth blends as regions to inspect, never as single-frame cuts.
    hot = np.zeros(len(t), dtype=bool)
    count = np.cumsum(np.isin(np.arange(len(t)), cuts))
    for i, j in enumerate(np.searchsorted(t, t+.30)):
        if j >= len(t) or not 5 <= j-i <= 60 or count[i] != count[j]:
            continue
        delta = frames[j].astype("f") - frames[i]
        change = np.mean(abs(delta))
        if change < 255*.085:
            continue
        u = ((t[i:j+1]-t[i])/(t[j]-t[i]))[:, None]
        if np.mean(abs(frames[i:j+1] - (frames[i] + u*delta))) < .095*change:
            hot[i:j+1] = True
    return [float(t[i]) for i in cuts], [[float(t[a]), float(t[b-1])] for a,b in _runs(hot)]


def _silero(x):
    """Optional faster-whisper v6 asset. Its VAD wrapper uses ONNX on CPU."""
    try:
        from faster_whisper.utils import get_assets_path
        from faster_whisper.vad import get_speech_timestamps, get_vad_model
        if not (Path(get_assets_path())/"silero_vad_v6.onnx").is_file():
            return None
        if get_vad_model().session.get_providers() != ["CPUExecutionProvider"]:
            return None
        segments = get_speech_timestamps(x, sampling_rate=RATE, threshold=.5,
                                        min_silence_duration_ms=100,
                                        min_speech_duration_ms=100, speech_pad_ms=60)
        return [(s["start"]/RATE, s["end"]/RATE) for s in segments]
    except Exception:
        # Incompatible/missing optional libraries must not prevent a local scan.
        return None


def _levels(x):
    """20 ms windows, every 10 ms. Limit temporary FFT storage on long clips."""
    hop = RATE//100
    blocks = np.lib.stride_tricks.sliding_window_view(
        np.pad(x, (hop//2,hop)), 2*hop)[::hop]
    window = np.hanning(2*hop).astype("f")
    band = np.empty(len(blocks))
    full = np.empty(len(blocks))
    for i in range(0, len(blocks), 1024):
        chunk = blocks[i:i+1024]
        power = abs(np.fft.rfft(chunk*window, axis=-1))**2
        band[i:i+len(chunk)] = power[:,3:91].sum(axis=1)*2/.375/(2*hop)**2
        full[i:i+len(chunk)] = (chunk**2).mean(axis=1)
    return [10*np.log10(np.maximum(v, 1e-16)) for v in (band, full)]


def _islands(active, pause, margin):
    spans = []
    for a,b in _runs(active):
        if b-a < 4:
            continue
        if spans and a-spans[-1][1] < pause:
            spans[-1][1] = b
        else:
            spans.append([a,b])
    return [(max(0, a-margin)/100, (b+margin)/100) for a,b in spans if b-a >= 10]


def _energy(db):
    floor, high = np.percentile(db, [15,95])
    threshold = max(-58., high-22, min(high-6, floor+7))
    spans = _islands(db > threshold, 20, 6)
    trial = _islands(db > threshold-3, 20, 6)
    unstable = (high-floor < 16 or len(spans) != len(trial) or
                any(max(abs(a-x),abs(b-y)) > .12 for (a,b),(x,y) in zip(spans,trial)))
    return spans, bool(unstable)


def _protected(full, speech):
    # A note held during a VAD gap must not silently disappear from the review.
    active = full > -35
    for a,b in speech:
        active[math.floor(a*100):math.ceil(b*100)] = False
    return [(a/100,b/100) for a,b in _runs(active) if b-a >= 16]


def _merge(ranges):
    merged = []
    for a,b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a,b])
    return merged


def _phrases(x, mode, stem, warnings):
    band, full = _levels(x)
    energy, unsure = _energy(band)
    speech = _silero(x)
    flags = []
    protected = []
    if speech is None:
        warnings.append("Local Silero VAD v6 is unavailable. Check energy-based boundaries by ear.")
    elif stem:
        protected = _protected(full, speech)
        if protected:
            warnings.append("The Voices stem remains active in speech gaps. Listen for breaths or held notes.")
    if mode == "singing":
        # Retain soft breaths and vowels through gaps up to 320 ms. Join any
        # overlapping speech suggestions rather than using VAD to cut a note.
        level = max(-60., min(-35., float(np.percentile(full,95))-27))
        spans = _islands(full > level, 32, 12)
        spans = _merge(spans + (speech or []) + protected)
        method = "Vocal envelope" if stem else "Mix envelope"
        if not stem:
            flags.append("mixed_audio")
            warnings.append("Music can hide breaths and notes. Split tracks and scan Voices for clearer boundaries.")
        if unsure:
            flags.append("uncertain_edges")
    elif speech is not None and (speech or mode != "animation"):
        spans, method = speech, "Silero VAD v6"
    else:
        spans, method = energy, "Audio energy"
        if unsure:
            flags.append("uncertain_edges")
            warnings.append("Energy boundaries are unstable. Listen before using these timings.")
    if mode == "animation":
        flags.append("manual")
    return spans, protected, method, flags


def _lines(ranges, cuts, transitions, protected, flags, warnings):
    result = []
    for a,b in ranges:
        within = [c for c in cuts if a < c < b]
        points = [a, *within, b]
        for x,y in zip(points,points[1:]):
            if len(result) == MAX_LINES:
                warnings.append("Showing only the first 256 passages. Scan a shorter clip for the rest.")
                return result
            tags = list(flags)
            if within:
                tags.append("cut_in_line")
            if y-x < .25:
                tags.append("too_short")
            if y-x > 7:
                tags.append("split_manually")
            if any(start < y and end > x for start,end in transitions):
                tags.append("transition")
            if any(start < y and end > x for start,end in protected):
                tags.append("sustained_voice")
            result.append({"start":x, "end":y, "flags":tags})
    return result


def scan(path, mode, voice_path=None):
    """Return suggestions in seconds on the file clock. No source or project is modified."""
    if mode not in MODES:
        raise ValueError("Choose dialogue, singing or animation.")
    path = Path(path).resolve()
    _, duration, video, audio = _probe(path)
    if not video or video.get("disposition",{}).get("attached_pic"):
        raise ValueError("Open a video with a picture stream.")
    if not all(16 <= int(video.get(k, 0)) <= 8192 for k in ("width","height")):
        raise ValueError("Unsupported video dimensions.")
    stem = voice_path is not None
    source = path
    if stem:
        source = Path(voice_path).resolve()
        kind, length, picture, audio = _probe(source)
        if kind != "wav" or picture or not audio or abs(length-duration) > .25:
            raise ValueError("Use a WAV Voices stem aligned to the full video.")
    t, scores, frames = _video(path, duration)
    cuts, transitions = _shots(t, scores, frames)
    del frames
    warnings = []
    if mode == "animation":
        warnings.append("Animation needs manual review. Check each drawing, face and mouth before rendering.")
    if transitions:
        warnings.append("Possible fades or dissolves. Check the shot boundaries by eye.")
    result = dict(duration=duration, cuts=cuts, transitions=transitions, protected=[],
                  method="Picture only", lines=[], warnings=warnings)
    if not audio:
        warnings.append("No audio stream. Showing picture markers only.")
        return result

    delay = 0 if stem else audio["offset"]
    x = _audio(source, duration-delay)
    spans, protected, method, flags = _phrases(x, mode, stem, warnings)
    # The source can include leading sound or an audio tail outside the picture.
    first = max(0., float(t[0]))
    last = min(duration, first + float(video.get("duration") or duration))
    if last < t[-1]:
        last = duration

    def aligned(ranges):
        output = []
        for a,b in ranges:
            start = round(max(first, a+delay), 6)
            end = round(min(last, b+delay, len(x)/RATE+delay), 6)
            if end > start:
                output.append([start,end])
        return output

    result["method"] = method
    result["protected"] = aligned(protected)
    result["lines"] = _lines(aligned(spans), cuts, transitions, result["protected"], flags, warnings)
    if any("cut_in_line" in line["flags"] for line in result["lines"]):
        warnings.append("A picture cut splits a passage. Keep the audio continuous and check both shots.")
    if not result["lines"]:
        warnings.append("No clear passage found. Mark the selection manually.")
    return result
