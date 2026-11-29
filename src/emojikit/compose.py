"""Crop to content, fit into the 100x100 emoji canvas and draw an outline.

Work happens at ``supersample`` times the final size and is downscaled once at
the end, so outlines stay smooth at 100x100.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from PIL import Image

SIZE = 100
ALPHA_THRESHOLD = 16


class EmptyImage(ValueError):
    pass


def _union_bbox(frames: Sequence[Image.Image]) -> tuple[int, int, int, int]:
    box = None
    for f in frames:
        b = f.getchannel("A").point(lambda v: 255 if v > ALPHA_THRESHOLD else 0).getbbox()
        if b is None:
            continue
        box = (
            b
            if box is None
            else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
        )
    if box is None:
        raise EmptyImage("nothing left after background removal")
    return box


def _disk(radius: int) -> list[tuple[int, int]]:
    return [
        (dy, dx)
        for dy in range(-radius, radius + 1)
        for dx in range(-radius, radius + 1)
        if dy * dy + dx * dx <= radius * radius
    ]


def _dilate(alpha: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return alpha
    h, w = alpha.shape
    padded = np.pad(alpha, radius)
    out = np.zeros_like(alpha)
    for dy, dx in _disk(radius):
        np.maximum(
            out, padded[radius + dy : radius + dy + h, radius + dx : radius + dx + w], out=out
        )
    return out


def add_outline(img: Image.Image, radius: int, color=(255, 255, 255)) -> Image.Image:
    """Put a solid ring of ``radius`` px around the opaque area of an RGBA image."""
    if radius <= 0:
        return img
    alpha = np.asarray(img.getchannel("A"))
    ring = Image.new("RGBA", img.size, (*color, 0))
    ring.putalpha(Image.fromarray(_dilate(alpha, radius)))
    return Image.alpha_composite(ring, img)


def compose(
    frames: Sequence[Image.Image],
    outline_px: int = 3,
    outline_color: tuple[int, int, int] = (255, 255, 255),
    margin_px: int = 4,
    size: int = SIZE,
    supersample: int = 4,
) -> list[Image.Image]:
    """Return ``size``x``size`` RGBA frames sharing one crop, so animation does not jitter."""
    frames = [f.convert("RGBA") for f in frames]
    left, top, right, bottom = _union_bbox(frames)
    big = size * supersample
    inner = big - 2 * (margin_px + outline_px) * supersample
    scale = inner / max(right - left, bottom - top)
    w = max(1, round((right - left) * scale))
    h = max(1, round((bottom - top) * scale))
    out = []
    for f in frames:
        piece = f.crop((left, top, right, bottom)).resize((w, h), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        canvas.alpha_composite(piece, ((big - w) // 2, (big - h) // 2))
        canvas = add_outline(canvas, outline_px * supersample, outline_color)
        # BOX is an exact area average for the integer downscale: no ringing past the margin.
        out.append(canvas.resize((size, size), Image.Resampling.BOX))
    return out
