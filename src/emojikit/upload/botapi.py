"""Bot API channel: createNewStickerSet / addStickerToSet with custom_emoji packs."""

from __future__ import annotations

import json
import re
from pathlib import Path

from emojikit.upload.base import Item, Summary
from emojikit.upload.http import BotApi, TelegramError

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
MAX_NAME = 64


def full_pack_name(name: str, bot_username: str) -> str:
    suffix = f"_by_{bot_username}"
    full = name if name.lower().endswith(suffix.lower()) else name + suffix
    if not _NAME.match(full) or "__" in full or len(full) > MAX_NAME:
        raise ValueError(
            "pack name must start with a letter, use only letters, digits and single "
            f"underscores, and be at most {MAX_NAME} characters including '{suffix}'"
        )
    return full


def _input_sticker(item: Item, sticker: str) -> dict:
    data = {"sticker": sticker, "format": item.format, "emoji_list": item.emoji}
    if item.keywords:
        data["keywords"] = item.keywords
    return data


class BotApiUploader:
    def __init__(self, api: BotApi, owner_id: int):
        self.api = api
        self.owner_id = owner_id
        self._username: str | None = None

    def pack_name(self, name: str) -> str:
        if self._username is None:
            self._username = self.api.call("getMe")["username"]
        return full_pack_name(name, self._username)

    def get_set(self, name: str) -> int | None:
        try:
            return len(self.api.call("getStickerSet", {"name": name})["stickers"])
        except TelegramError as exc:
            if exc.code == 400 and "STICKERSET_INVALID" in exc.description:
                return None
            raise

    def create_set(self, name: str, title: str, items: list[Item], adaptive: bool) -> None:
        files, stickers = {}, []
        for i, item in enumerate(items):
            key = f"f{i}"
            files[key] = (Path(item.path).name, Path(item.path).read_bytes())
            stickers.append(_input_sticker(item, f"attach://{key}"))
        data = {
            "user_id": str(self.owner_id),
            "name": name,
            "title": title,
            "sticker_type": "custom_emoji",
            "stickers": json.dumps(stickers, ensure_ascii=False),
        }
        if adaptive:
            data["needs_repainting"] = "true"
        self.api.call("createNewStickerSet", data, files)

    def add(self, name: str, item: Item) -> None:
        files = {"f0": (Path(item.path).name, Path(item.path).read_bytes())}
        data = {
            "user_id": str(self.owner_id),
            "name": name,
            "sticker": json.dumps(_input_sticker(item, "attach://f0"), ensure_ascii=False),
        }
        self.api.call("addStickerToSet", data, files)

    def notify(self, summary: Summary, preview: Path | None) -> None:
        link = f"https://t.me/addemoji/{summary.name}"
        verb = "Created" if summary.created else "Updated"
        caption = f"{verb}: {summary.after} emoji ({summary.after - summary.before} new)\n{link}"
        data = {"chat_id": str(self.owner_id)}
        if preview and Path(preview).exists():
            data["caption"] = caption
            self.api.call("sendPhoto", data, {"photo": ("preview.png", Path(preview).read_bytes())})
        else:
            self.api.call("sendMessage", {**data, "text": caption})
