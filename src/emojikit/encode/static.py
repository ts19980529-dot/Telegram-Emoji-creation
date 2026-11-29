"""Static emoji: 100x100 WEBP with alpha."""

from __future__ import annotations

from pathlib import Path

from PIL import Image


def encode(img: Image.Image, out: Path) -> Path:
    img.convert("RGBA").save(out, "WEBP", lossless=True, method=6)
    return Path(out)
