"""Background removal.

The default remover is rembg with the Apache-2.0 ``isnet-general-use`` model:
about 1.7 GB peak memory and about 1 s per frame on CPU. ``birefnet-general``
(MIT) can be chosen with ``--model`` but needs far more memory (the lite variant
alone peaked at 12.7 GB). rembg's own default (``bria-rmbg``) needs a paid
licence for commercial use, so it is never picked implicitly.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
from PIL import Image

Remover = Callable[[Image.Image], Image.Image]

DEFAULT_MODEL = "isnet-general-use"
# A source counts as already cut out when at least this share of pixels is clear.
TRANSPARENT_SHARE = 0.01


def has_transparency(img: Image.Image) -> bool:
    if "A" not in img.getbands() and "transparency" not in img.info:
        return False
    alpha = np.asarray(img.convert("RGBA"))[:, :, 3]
    return float((alpha < 128).mean()) >= TRANSPARENT_SHARE


class RembgRemover:
    """Lazily loads one rembg session and reuses it for every frame."""

    def __init__(self, model: str = DEFAULT_MODEL):
        self.model = model
        self._session = None

    def __call__(self, img: Image.Image) -> Image.Image:
        from rembg import new_session, remove  # imported lazily: heavy dependency

        if self._session is None:
            self._session = new_session(self.model)
        return remove(img.convert("RGB"), session=self._session).convert("RGBA")


def ensure_alpha(frames: Sequence[Image.Image], remover: Remover) -> list[Image.Image]:
    """Return RGBA frames, running the remover only when the source is not cut out."""
    if frames and all(has_transparency(f) for f in frames):
        return [f.convert("RGBA") for f in frames]
    return [remover(f) for f in frames]
