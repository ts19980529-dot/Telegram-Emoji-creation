"""Video emoji: frames -> 100x100 VP9 WEBM with alpha, no audio, at most 3 s and 30 FPS."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageSequence

from emojikit import validate
from emojikit.detect import VIDEO_SUFFIXES

CRF_STEPS = (30, 36, 42, 48, 54, 63)


def load_frames(src: Path) -> tuple[list[Image.Image], list[float]]:
    """Decode every frame with its display time in seconds."""
    src = Path(src)
    if src.suffix.lower() in VIDEO_SUFFIXES:
        return _load_with_ffmpeg(src)
    frames, durations = [], []
    with Image.open(src) as img:
        for frame in ImageSequence.Iterator(img):
            frames.append(frame.convert("RGBA"))
            durations.append(max(frame.info.get("duration", 100), 20) / 1000)
    return frames, durations


def _load_with_ffmpeg(src: Path) -> tuple[list[Image.Image], list[float]]:
    info = validate.probe(src)
    stream = next(s for s in info["streams"] if s.get("codec_type") == "video")
    fps = validate._rate(stream.get("avg_frame_rate")) or validate._rate(stream.get("r_frame_rate"))
    fps = fps or 30.0
    decoder = []
    if stream.get("codec_name") == "vp9":
        decoder = ["-c:v", "libvpx-vp9"]  # the native decoder drops the alpha plane
    elif stream.get("codec_name") == "vp8":
        decoder = ["-c:v", "libvpx"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                *decoder,
                "-i",
                str(src),
                "-t",
                "3.5",
                "-an",
                "-pix_fmt",
                "rgba",
                f"{tmp}/%05d.png",
            ],
            check=True,
        )
        frames = []
        for p in sorted(Path(tmp).glob("*.png")):
            with Image.open(p) as img:
                frames.append(img.convert("RGBA"))
    return frames, [1 / fps] * len(frames)


def resample(
    frames: Sequence[Image.Image],
    durations: Sequence[float],
    max_fps: int = validate.VIDEO_MAX_FPS,
    max_seconds: float = validate.VIDEO_MAX_SECONDS,
) -> tuple[list[Image.Image], int]:
    """Pick frames on an even timeline: FPS capped, length cut to ``max_seconds``."""
    total = sum(durations)
    source_fps = len(frames) / total if total else max_fps
    fps = max(1, min(max_fps, round(source_fps)))
    count = max(
        1, min(math.floor(min(total, max_seconds) * fps + 1e-9), math.floor(max_seconds * fps))
    )
    starts, t = [], 0.0
    for d in durations:
        starts.append(t)
        t += d
    out, j = [], 0
    for i in range(count):
        at = i / fps
        while j + 1 < len(starts) and starts[j + 1] <= at + 1e-9:
            j += 1
        out.append(frames[j])
    return out, fps


def _encode_once(frame_dir: str, fps: int, crf: int, out: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-framerate",
            str(fps),
            "-i",
            f"{frame_dir}/%05d.png",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-crf",
            str(crf),
            "-b:v",
            "0",
            "-deadline",
            "good",
            "-row-mt",
            "1",
            "-an",
            # Same frames -> same bytes, so re-uploading a file is a no-op for Telegram.
            # Without this the WEBM muxer writes a random segment UID.
            "-fflags",
            "+bitexact",
            "-metadata:s:v:0",
            "alpha_mode=1",
            str(out),
        ],
        check=True,
    )


def encode(frames: Sequence[Image.Image], fps: int, out: Path) -> Path:
    """Encode, raising the CRF step by step until the file fits the size limit."""
    out = Path(out)
    with tempfile.TemporaryDirectory() as tmp:
        for i, f in enumerate(frames, start=1):
            f.convert("RGBA").save(f"{tmp}/{i:05d}.png")
        for crf in CRF_STEPS:
            _encode_once(tmp, fps, crf, out)
            if out.stat().st_size <= validate.VIDEO_MAX_BYTES:
                return out
    raise ValueError(
        f"cannot fit under {validate.VIDEO_MAX_BYTES} bytes even at CRF {CRF_STEPS[-1]}; "
        "try a shorter clip or a lower frame rate"
    )


def describe(path: Path) -> str:  # pragma: no cover - debugging helper
    return json.dumps(validate.probe(path), indent=2)
