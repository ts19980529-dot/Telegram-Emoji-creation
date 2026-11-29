"""Decide which emoji format a source file should become."""

from __future__ import annotations

import enum
from pathlib import Path

from PIL import Image

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
LOTTIE_SUFFIXES = {".json", ".tgs"}


class Kind(enum.Enum):
    STATIC = "static"  # -> WEBP
    ANIMATED = "animated"  # GIF, animated WEBP/PNG, video -> WEBM
    LOTTIE = "lottie"  # Lottie JSON or TGS -> TGS


class UnsupportedInput(ValueError):
    pass


def detect(path: Path) -> Kind:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in LOTTIE_SUFFIXES:
        return Kind.LOTTIE
    if suffix in VIDEO_SUFFIXES:
        return Kind.ANIMATED
    try:
        with Image.open(path) as img:
            frames = getattr(img, "n_frames", 1)
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedInput(f"{path.name}: not a supported image, video or Lottie file") from exc
    return Kind.ANIMATED if frames > 1 else Kind.STATIC
