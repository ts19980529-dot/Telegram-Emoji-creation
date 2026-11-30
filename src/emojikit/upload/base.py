"""Channel-neutral upload flow; each channel implements :class:`Uploader`."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

MAX_PACK = 200  # custom emoji per pack
MAX_CREATE = 50  # stickers accepted by createNewStickerSet

FORMATS = {".webp": "static", ".png": "static", ".webm": "video", ".tgs": "animated"}


class PackFull(Exception):
    pass


@dataclass(frozen=True)
class Item:
    path: Path
    emoji: list[str]
    keywords: list[str] = field(default_factory=list)

    @property
    def format(self) -> str:
        return FORMATS[Path(self.path).suffix.lower()]


@dataclass(frozen=True)
class Summary:
    name: str
    created: bool
    before: int
    after: int


class Uploader(Protocol):
    def pack_name(self, name: str) -> str: ...
    def get_set(self, name: str) -> int | None: ...
    def create_set(self, name: str, title: str, items: list[Item], adaptive: bool) -> None: ...
    def add(self, name: str, item: Item) -> None: ...


def upload_pack(
    up: Uploader, name: str, title: str, items: list[Item], adaptive: bool = False
) -> Summary:
    if not items:
        raise ValueError("nothing to upload")
    name = up.pack_name(name)
    before = up.get_set(name)
    if (before or 0) + len(items) > MAX_PACK:
        raise PackFull(
            f"pack would hold {(before or 0) + len(items)} emoji; the limit is {MAX_PACK}"
        )
    rest = items
    if before is None:
        up.create_set(name, title, items[:MAX_CREATE], adaptive)
        rest = items[MAX_CREATE:]
    for item in rest:
        up.add(name, item)
    after = up.get_set(name) or 0
    return Summary(name=name, created=before is None, before=before or 0, after=after)
