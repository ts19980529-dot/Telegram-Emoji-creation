"""Check finished files against Telegram's custom emoji requirements.

Requirements: https://core.telegram.org/stickers (checked 2026-11-29).
Byte limits use 1 KB = 1000 bytes, the stricter reading of "256 KB" and "64 KB".
"""

from __future__ import annotations

import gzip
import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image

EMOJI_SIZE = 100
VIDEO_MAX_SECONDS = 3.0
VIDEO_MAX_FPS = 30
VIDEO_MAX_BYTES = 256_000
TGS_CANVAS = 512
TGS_FPS = 60
TGS_MAX_SECONDS = 3.0
TGS_MAX_BYTES = 64_000

# Layer types Bodymovin-TG rejects: 1 solid, 2 image, 5 text, 13 camera.
FORBIDDEN_LAYER_TYPES = {1: "solid layer", 2: "image layer", 5: "text layer", 13: "camera layer"}
# Shape items: merge paths, repeater, gradient stroke.
FORBIDDEN_SHAPE_TYPES = {"mm": "merge paths", "rp": "repeater", "gs": "gradient stroke"}


@dataclass(frozen=True)
class Violation:
    code: str
    message: str

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"{self.code}: {self.message}"


# ---------------------------------------------------------------- static


def validate_static(path: Path) -> list[Violation]:
    out: list[Violation] = []
    try:
        with Image.open(path) as img:
            fmt, size = img.format, img.size
    except Exception as exc:  # noqa: BLE001 - any decode failure is a violation
        return [Violation("format", f"cannot open image: {exc}")]
    if fmt not in ("PNG", "WEBP"):
        out.append(Violation("format", f"must be PNG or WEBP, got {fmt}"))
    if size != (EMOJI_SIZE, EMOJI_SIZE):
        out.append(Violation("size", f"must be exactly 100x100, got {size[0]}x{size[1]}"))
    return out


# ---------------------------------------------------------------- video


def probe(path: Path) -> dict:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def _rate(value: str | None) -> float:
    if not value or value == "0/0":
        return 0.0
    return float(Fraction(value))


def validate_video(path: Path) -> list[Violation]:
    out: list[Violation] = []
    try:
        info = probe(path)
    except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        return [Violation("format", f"ffprobe failed: {exc}")]

    fmt = info.get("format", {}).get("format_name", "")
    if "webm" not in fmt:
        out.append(Violation("format", f"container must be WEBM, got {fmt}"))

    streams = info.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video"]
    if any(s.get("codec_type") == "audio" for s in streams):
        out.append(Violation("audio", "must not contain an audio stream"))
    if len(videos) != 1:
        out.append(Violation("format", f"must contain exactly one video stream, got {len(videos)}"))
        return out

    v = videos[0]
    if v.get("codec_name") != "vp9":
        out.append(Violation("codec", f"must be VP9, got {v.get('codec_name')}"))
    w, h = v.get("width"), v.get("height")
    if (w, h) != (EMOJI_SIZE, EMOJI_SIZE):
        out.append(Violation("size", f"must be exactly 100x100, got {w}x{h}"))

    fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate"))
    if fps > VIDEO_MAX_FPS + 1e-6:
        out.append(Violation("fps", f"must be at most {VIDEO_MAX_FPS} FPS, got {fps:.2f}"))

    duration = float(v.get("duration") or info.get("format", {}).get("duration") or 0)
    if duration > VIDEO_MAX_SECONDS + 1e-3:
        out.append(Violation("duration", f"must be at most 3 s, got {duration:.3f} s"))

    size = Path(path).stat().st_size
    if size > VIDEO_MAX_BYTES:
        out.append(Violation("filesize", f"must be at most {VIDEO_MAX_BYTES} bytes, got {size}"))
    return out


# ---------------------------------------------------------------- tgs


def load_tgs(path: Path) -> dict:
    return json.loads(gzip.decompress(Path(path).read_bytes()))


def lottie_violations(doc: dict) -> list[Violation]:
    """Checks that apply to the Lottie document inside a TGS file."""
    out: list[Violation] = []
    if (doc.get("w"), doc.get("h")) != (TGS_CANVAS, TGS_CANVAS):
        out.append(
            Violation("canvas", f"canvas must be 512x512, got {doc.get('w')}x{doc.get('h')}")
        )
    fr = doc.get("fr")
    if fr != TGS_FPS:
        out.append(Violation("fps", f"must run at exactly 60 FPS, got {fr}"))
    if fr:
        seconds = (float(doc.get("op", 0)) - float(doc.get("ip", 0))) / float(fr)
        if seconds > TGS_MAX_SECONDS + 1e-9:
            out.append(Violation("duration", f"must be at most 3 s, got {seconds:.3f} s"))
    out.extend(Violation("forbidden", f) for f in sorted(set(_forbidden_features(doc))))
    return out


def _forbidden_features(node, in_layer_list: bool = False):
    if isinstance(node, list):
        for item in node:
            yield from _forbidden_features(item, in_layer_list)
        return
    if not isinstance(node, dict):
        return

    if node.get("ddd") == 1:
        yield "3D layer"
    # An animatable property carrying an expression string.
    if isinstance(node.get("x"), str) and ("k" in node or "a" in node):
        yield "expression"
    if in_layer_list:
        ty = node.get("ty")
        if ty in FORBIDDEN_LAYER_TYPES:
            yield FORBIDDEN_LAYER_TYPES[ty]
        if node.get("hasMask") or node.get("masksProperties"):
            yield "mask"
        if node.get("ef"):
            yield "layer effect"
        if "tm" in node:
            yield "time remapping"
        if node.get("sr", 1) != 1:
            yield "time stretching"
        if node.get("ao") == 1:
            yield "auto-oriented layer"
    else:
        ty = node.get("ty")
        if isinstance(ty, str):
            if ty in FORBIDDEN_SHAPE_TYPES:
                yield FORBIDDEN_SHAPE_TYPES[ty]
            if ty == "sr" and node.get("sy") == 1:
                yield "star shape"
    if "p" in node and "u" in node and "w" in node:
        yield "embedded image asset"

    for key, value in node.items():
        yield from _forbidden_features(value, in_layer_list=(key == "layers"))


def validate_tgs(path: Path) -> list[Violation]:
    try:
        doc = load_tgs(path)
    except (OSError, gzip.BadGzipFile, json.JSONDecodeError, EOFError) as exc:
        return [Violation("format", f"must be gzip-compressed Lottie JSON: {exc}")]
    out = lottie_violations(doc)
    size = Path(path).stat().st_size
    if size > TGS_MAX_BYTES:
        out.append(Violation("filesize", f"must be at most {TGS_MAX_BYTES} bytes, got {size}"))
    return out


def validate_file(path: Path) -> list[Violation]:
    suffix = Path(path).suffix.lower()
    if suffix in (".png", ".webp"):
        return validate_static(path)
    if suffix == ".webm":
        return validate_video(path)
    if suffix == ".tgs":
        return validate_tgs(path)
    return [Violation("format", f"unsupported output type {suffix}")]
