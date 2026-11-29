"""One contact sheet of every result, on a checkerboard so transparency is visible."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw

CELL = 120
LABEL = 16


def _checker(w: int, h: int, step: int = 10) -> Image.Image:
    img = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    for y in range(0, h, step):
        for x in range(0, w, step):
            if (x // step + y // step) % 2:
                d.rectangle((x, y, x + step - 1, y + step - 1), fill=(204, 204, 204, 255))
    return img


def contact_sheet(results: Sequence, out: Path, columns: int = 5) -> Path:
    rows = max(1, -(-len(results) // columns))
    sheet = Image.new("RGBA", (columns * CELL, rows * (CELL + LABEL)), (255, 255, 255, 255))
    d = ImageDraw.Draw(sheet)
    for i, r in enumerate(results):
        x, y = (i % columns) * CELL, (i // columns) * (CELL + LABEL)
        tile = _checker(100, 100)
        if r.preview is not None:
            tile.alpha_composite(r.preview)
        elif r.ok:
            ImageDraw.Draw(tile).text((38, 44), "TGS", fill=(0, 0, 0, 255))
        else:
            ImageDraw.Draw(tile).text((32, 44), "FAILED", fill=(200, 0, 0, 255))
        sheet.alpha_composite(tile, (x + 10, y + 10))
        mark = "" if r.ok else "x "
        d.text((x + 10, y + CELL - 6), (mark + r.source)[:18], fill=(0, 0, 0, 255))
    sheet.convert("RGB").save(out)
    return Path(out)
