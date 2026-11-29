"""Optional ``emoji.json``: maps an output file name (or its stem) to its emoji."""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT = ["⭐"]
MAX_EMOJI = 20


def load(path: Path | None) -> dict[str, list[str]]:
    if path is None or not Path(path).exists():
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for key, value in raw.items():
        values = [value] if isinstance(value, str) else list(value)
        if not 1 <= len(values) <= MAX_EMOJI:
            raise ValueError(f"{key}: give 1 to {MAX_EMOJI} emoji, got {len(values)}")
        out[key] = values
    return out


def pick(mapping: dict[str, list[str]], filename: str) -> list[str]:
    return mapping.get(filename) or mapping.get(Path(filename).stem) or list(DEFAULT)
