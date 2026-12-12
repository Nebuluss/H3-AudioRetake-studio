"""Whole-source A/V timing adjustment. Positive delays audio."""
import array
import json
import math
import subprocess
import sys
from pathlib import Path


# A recording can have gaps between audio packets. Reconstruct them before
# mapping sample indices to picture time. The stream's initial PTS is handled
# separately, so a late-starting track does not acquire its delay twice.
_AUDIO_CLOCK = "asetpts=PTS-STARTPTS,aresample=async=1:first_pts=0:min_hard_comp=0.005"


def source_audio_options(source, flags):
    """Keep the original encoded soundtrack when it can be copied into an MP4."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name", "-of", "json", str(source)],
        capture_output=True, text=True, timeout=30, check=True, creationflags=flags,
    )
    streams = json.loads(probe.stdout).get("streams", [])
    if not streams:
        raise ValueError("This video has no audio stream. Choose an audio take instead.")
    if streams[0].get("codec_name") in {"aac", "mp3", "alac", "ac3", "eac3"}:
        return ["-c:a", "copy"]
    return ["-c:a", "aac", "-b:a", "256k", "-aac_coder", "fast"]


def _tempo_latency_ms(source, tempo, flags):
    """Estimate atempo's residual lag, which depends on the sound.

    Compare onset envelopes of the same audio before/after stretching.
    This corrects filter latency only, never guesses lip-sync from a face.
    Bound cost to the first 12 s and ignore weak or ambiguous matches.
    """
    envelope = "aeval=abs(val(ch)):c=same,aformat=channel_layouts=mono,aresample=1000"
    graph = (f"[0:a:0]{_AUDIO_CLOCK},asplit[a][b];[a]{envelope}[raw];[b]atempo={tempo},{envelope}[slow];"
             "[raw][slow]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR[out]")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-t", "12", "-i", str(source),
           "-filter_complex", graph, "-map", "[out]", "-f", "f32le", "-"]
    try:
        probe = subprocess.run(cmd, capture_output=True, timeout=60, creationflags=flags)
    except subprocess.TimeoutExpired:
        return 0
    if probe.returncode:
        return 0
    pair = array.array("f", probe.stdout)
    if sys.byteorder != "little":
        pair.byteswap()

    def onsets(samples):
        return [max(0., b-a) for a, b in zip(samples, samples[8:])]

    raw, slow = onsets(pair[::2]), onsets(pair[1::2])
    stop = min(len(slow), int(len(raw)/tempo)) - 32
    x = [raw[round(i*tempo)] for i in range(32, stop, 2)]
    xx = sum(v*v for v in x)
    if xx < 1e-6 or len(x) < 40:
        return 0

    def score(lag):
        y = slow[32+lag:stop+lag:2]
        norm = math.sqrt(xx * sum(v*v for v in y))
        return sum(a*b for a, b in zip(x, y))/norm if norm > 1e-9 else 0

    scores = {lag: score(lag) for lag in range(-30, 31)}
    best = max(scores, key=scores.get)
    if scores[best] < .45 or scores[best] < max(s for i, s in scores.items() if abs(i-best) > 8) + .08:
        return 0
    return best


def shift_audio(source: Path, dest: Path, offset_ms, flags=0, *, end_offset_ms=None):
    """Map each event at t to offset + t * stretch, measured from picture start."""
    end_ms = offset_ms if end_offset_ms is None else end_offset_ms
    if not all(type(v) in (int, float) and -2000 <= v <= 2000 for v in (offset_ms, end_ms)):
        raise ValueError("Choose audio offsets within ±2000 ms.")
    if offset_ms == end_ms == 0:
        raise ValueError("Choose a nonzero shift or a different end offset.")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,start_time,duration,sample_rate", "-of", "json", str(source)],
        capture_output=True, text=True, timeout=30, check=True, creationflags=flags,
    )
    streams = json.loads(probe.stdout).get("streams", [])
    video, audio = [next((s for s in streams if s["codec_type"] == kind), None)
                    for kind in ("video", "audio")]
    if not video or not audio:
        raise ValueError("Open a video with an audio stream first.")
    length = float(video.get("duration") or 0)
    rate = int(audio["sample_rate"])
    if not math.isfinite(length) or not 0 < length <= 100000 or not 8000 <= rate <= 192000:
        raise ValueError("A known video duration and a supported audio sample rate are required.")
    change_ms = end_ms - offset_ms
    if abs(change_ms) > 50 * length + 1e-8:
        raise ValueError("The change from start to end must stay within 5% of the picture duration.")
    stretch = 1 + change_ms / (1000 * length)
    # The existing lead/lag is on the source clock too. Scale it before
    # adding the requested offset, which is on the output clock.
    picture_start = float(video.get("start_time", 0))
    start = float(audio.get("start_time", 0)) - picture_start
    if not math.isfinite(start):
        raise ValueError("Invalid media timestamps.")
    delta, count = round((start * stretch + offset_ms / 1000) * rate), round(length * rate)
    duration = float(audio.get("duration") or 0)
    if delta >= count or (duration > 0 and -delta >= round(duration * stretch * rate)):
        raise ValueError("The shift would move the entire soundtrack out of the picture.")
    tempo_filter = ""
    if change_ms:
        # Skip time stretching entirely for fixed slips, even with equal endpoints.
        tempo = 1 / stretch
        delta -= round(_tempo_latency_ms(source, tempo, flags) * rate / 1000)
        tempo_filter = f"atempo={tempo},"
    shift = f"adelay={delta}S:all=1" if delta >= 0 else f"atrim=start_sample={-delta}"
    # Derive the new timestamps from emitted samples. The decoder's original
    # packet timestamps no longer describe the audio after padding or trimming.
    filters = (f"{_AUDIO_CLOCK},{tempo_filter}{shift},apad=whole_len={count},"
               f"atrim=end_sample={count},asetpts=N/SR/TB")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-copyts", "-itsoffset", f"{-picture_start:.9f}", "-i", str(source),
           "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", filters,
           "-c:a", "aac", "-b:a", "256k", "-aac_coder", "fast", "-movflags", "+faststart", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=1200, creationflags=flags)
    if proc.returncode:
        raise RuntimeError("Could not copy the picture to MP4 and shift the audio. " + proc.stderr[-550:])
    # A track may overlap the picture only in its silent portion. Check the
    # actual AAC output, stopping as soon as the first non-silent frame arrives.
    check = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(dest), "-map", "0:a:0",
             "-af", "silenceremove=start_periods=1:start_threshold=-110dB:detection=peak:window=0",
             "-frames:a", "1", "-f", "f32le", "-"]
    if not subprocess.run(check, check=True, capture_output=True, timeout=1200, creationflags=flags).stdout:
        Path(dest).unlink(missing_ok=True)
        raise ValueError("This correction leaves only silence. Check both offsets and the source audio.")
