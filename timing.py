"""Non-generative, whole-source A/V timing adjustment. Positive delays audio."""
import json
import math
import subprocess
from pathlib import Path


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


def shift_audio(source: Path, dest: Path, offset_ms, flags=0):
    """Shift the first audio stream on the video clock. Never re-encode video."""
    if type(offset_ms) not in (int, float) or not math.isfinite(offset_ms) or not 0 < abs(offset_ms) <= 2000:
        raise ValueError("Choose a nonzero audio shift within ±2000 ms.")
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
    # asetpts resets the first audio timestamp. Preserve its existing lead/lag relative to video.
    picture_start = float(video.get("start_time", 0))
    start = float(audio.get("start_time", 0)) - picture_start
    if not math.isfinite(start):
        raise ValueError("Invalid media timestamps.")
    delta, count = round((start + offset_ms / 1000) * rate), round(length * rate)
    if abs(delta) >= count:
        raise ValueError("The shift would move the entire soundtrack out of the picture.")
    shift = f"adelay={delta}S:all=1" if delta >= 0 else f"atrim=start_sample={-delta}"
    filters = f"{shift},asetpts=PTS-STARTPTS,apad=whole_len={count},atrim=end_sample={count}"
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-n", "-copyts", "-itsoffset", f"{-picture_start:.9f}", "-i", str(source),
           "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy", "-af", filters,
           "-c:a", "aac", "-b:a", "256k", "-aac_coder", "fast", "-movflags", "+faststart", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1200, creationflags=flags)
    if proc.returncode:
        raise RuntimeError("Could not copy the picture to MP4 and shift the audio. " + proc.stderr[-550:])
