"""Animated emoji: Lottie JSON (or an existing TGS) -> gzip-compressed TGS."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from emojikit import validate


class InvalidLottie(ValueError):
    pass


def encode(src: Path, out: Path) -> Path:
    raw = Path(src).read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    doc = json.loads(raw)
    problems = validate.lottie_violations(doc)
    if problems:
        raise InvalidLottie("; ".join(f"{p.code}: {p.message}" for p in problems))
    doc["tgs"] = 1
    data = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    Path(out).write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
    return Path(out)
