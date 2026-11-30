import hashlib
import json

import httpx
import pytest
from PIL import Image, ImageDraw

from conftest import requires_ffmpeg
from emojikit import cli
from emojikit.encode import video
from emojikit.upload import base, botapi, emojis, http

TOKEN = "123456:SECRET-token-value"
BOT = "kit_bot"


class FakeTelegram:
    """Just enough of the Bot API to exercise the uploader."""

    def __init__(
        self, existing: dict[str, int] | None = None, throttle: dict[str, int] | None = None
    ):
        self.sets: dict[str, list[dict]] = {
            name: [{"sticker": f"old{i}"} for i in range(n)] for name, n in (existing or {}).items()
        }
        self.throttle = dict(throttle or {})  # method -> how many 429s to return first
        self.calls: list[tuple[str, dict]] = []
        self.photos: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path.startswith(f"/bot{TOKEN}/")
        method = request.url.path.rsplit("/", 1)[1]
        fields = _form_fields(request)
        self.calls.append((method, fields))
        if self.throttle.get(method):
            self.throttle[method] -= 1
            return _err(429, "Too Many Requests: retry after 3", retry_after=3)
        if method == "getMe":
            return _ok({"id": 1, "is_bot": True, "username": BOT})
        if method == "getStickerSet":
            if fields["name"] not in self.sets:
                return _err(400, "Bad Request: STICKERSET_INVALID")
            return _ok({"name": fields["name"], "stickers": self.sets[fields["name"]]})
        if method == "createNewStickerSet":
            stickers = json.loads(fields["stickers"])
            if not 1 <= len(stickers) <= 50:
                return _err(400, "Bad Request: too many stickers")
            if fields["name"] in self.sets:
                return _err(400, "Bad Request: sticker set name is already occupied")
            self.sets[fields["name"]] = stickers
            return _ok(True)
        if method == "addStickerToSet":
            items = self.sets[fields["name"]]
            if len(items) >= 200:
                return _err(400, "Bad Request: STICKERS_TOO_MUCH")
            items.append(json.loads(fields["sticker"]))
            return _ok(True)
        if method == "sendPhoto":
            self.photos.append(fields)
            return _ok({"message_id": 1})
        return _err(404, "Not Found")


def _form_fields(request: httpx.Request) -> dict:
    ctype = request.headers.get("content-type", "")
    body = request.read()
    if ctype.startswith("multipart/form-data"):
        boundary = ctype.split("boundary=")[1].encode()
        out = {}
        for part in body.split(b"--" + boundary):
            if b"\r\n\r\n" not in part:
                continue
            head, value = part.split(b"\r\n\r\n", 1)
            name = head.split(b'name="')[1].split(b'"')[0].decode()
            if b"filename=" not in head:
                out[name] = value.rstrip(b"\r\n").decode()
        return out
    if ctype.startswith("application/x-www-form-urlencoded"):
        return dict(httpx.QueryParams(body.decode()))
    return {}


def _ok(result):
    return httpx.Response(200, json={"ok": True, "result": result})


def _err(code, description, retry_after=None):
    body = {"ok": False, "error_code": code, "description": description}
    if retry_after is not None:
        body["parameters"] = {"retry_after": retry_after}
    return httpx.Response(code, json=body)


def make_api(fake: FakeTelegram, sleeps: list | None = None) -> http.BotApi:
    sleeps = sleeps if sleeps is not None else []
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    return http.BotApi(TOKEN, client=client, sleep=sleeps.append, min_interval=1.0)


def make_items(tmp_path, n: int) -> list[base.Item]:
    items = []
    for i in range(n):
        p = tmp_path / f"e{i:03d}.webp"
        Image.new("RGBA", (100, 100), (i % 255, 0, 0, 255)).save(p, lossless=True)
        items.append(base.Item(path=p, emoji=["⭐"]))
    return items


# ------------------------------------------------------------- http layer


def test_retries_after_429_using_retry_after():
    fake = FakeTelegram(throttle={"getMe": 2})
    sleeps = []
    assert make_api(fake, sleeps).call("getMe")["username"] == BOT
    assert sleeps.count(3) == 2
    assert [m for m, _ in fake.calls] == ["getMe"] * 3


def test_gives_up_after_max_retries():
    fake = FakeTelegram(throttle={"getMe": 99})
    with pytest.raises(http.TelegramError) as exc:
        make_api(fake).call("getMe")
    assert exc.value.code == 429
    assert len(fake.calls) == 1 + http.MAX_RETRIES


def test_token_never_appears_in_errors():
    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    api = http.BotApi(
        TOKEN, client=httpx.Client(transport=httpx.MockTransport(boom)), sleep=lambda s: None
    )
    with pytest.raises(http.TelegramError) as exc:
        api.call("getMe")
    text = f"{exc.value!s} {exc.value!r} {exc.value.__cause__!r} {exc.value.__context__!r}"
    assert "SECRET" not in text


def test_spaces_calls_by_min_interval():
    sleeps, now = [], [0.0]
    fake = FakeTelegram()
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    api = http.BotApi(TOKEN, client=client, sleep=sleeps.append, clock=lambda: now[0])
    api.call("getMe")
    api.call("getMe")
    assert sleeps == [pytest.approx(1.0)]


# ------------------------------------------------------------- pack names


def test_pack_name_gets_bot_suffix():
    assert botapi.full_pack_name("cats", BOT) == "cats_by_kit_bot"
    assert botapi.full_pack_name("cats_by_kit_bot", BOT) == "cats_by_kit_bot"


@pytest.mark.parametrize("bad", ["", "1cats", "ca ts", "cats__x", "猫", "x" * 60])
def test_pack_name_rejects_invalid(bad):
    with pytest.raises(ValueError):
        botapi.full_pack_name(bad, BOT)


# ------------------------------------------------------------- uploading


def test_new_pack_created_with_first_50_then_appended(tmp_path):
    fake = FakeTelegram()
    up = botapi.BotApiUploader(make_api(fake), owner_id=42)
    summary = base.upload_pack(up, "cats", "Cats", make_items(tmp_path, 60))
    name = "cats_by_kit_bot"
    assert summary == base.Summary(name=name, created=True, before=0, after=60)
    create = next(f for m, f in fake.calls if m == "createNewStickerSet")
    assert create["user_id"] == "42"
    assert create["sticker_type"] == "custom_emoji"
    assert len(json.loads(create["stickers"])) == 50
    assert sum(m == "addStickerToSet" for m, _ in fake.calls) == 10
    first = json.loads(create["stickers"])[0]
    assert first["format"] == "static" and first["emoji_list"] == ["⭐"]
    assert first["sticker"].startswith("attach://")


def test_existing_pack_is_appended_to(tmp_path):
    fake = FakeTelegram(existing={"cats_by_kit_bot": 5})
    up = botapi.BotApiUploader(make_api(fake), owner_id=42)
    summary = base.upload_pack(up, "cats", "Cats", make_items(tmp_path, 3))
    assert summary == base.Summary(name="cats_by_kit_bot", created=False, before=5, after=8)
    assert not any(m == "createNewStickerSet" for m, _ in fake.calls)


def test_refuses_to_go_past_200(tmp_path):
    fake = FakeTelegram(existing={"cats_by_kit_bot": 199})
    up = botapi.BotApiUploader(make_api(fake), owner_id=42)
    with pytest.raises(base.PackFull):
        base.upload_pack(up, "cats", "Cats", make_items(tmp_path, 2))
    assert not any(m == "addStickerToSet" for m, _ in fake.calls)


def test_adaptive_colour_and_formats(tmp_path):
    fake = FakeTelegram()
    up = botapi.BotApiUploader(make_api(fake), owner_id=42)
    (tmp_path / "a.webm").write_bytes(b"x")
    (tmp_path / "b.tgs").write_bytes(b"x")
    items = [base.Item(tmp_path / "a.webm", ["🔥"]), base.Item(tmp_path / "b.tgs", ["😀", "🎉"])]
    base.upload_pack(up, "mix", "Mix", items, adaptive=True)
    create = next(f for m, f in fake.calls if m == "createNewStickerSet")
    stickers = json.loads(create["stickers"])
    assert [s["format"] for s in stickers] == ["video", "animated"]
    assert stickers[1]["emoji_list"] == ["😀", "🎉"]
    assert create["needs_repainting"] == "true"


def test_notify_sends_preview_and_link(tmp_path):
    fake = FakeTelegram()
    up = botapi.BotApiUploader(make_api(fake), owner_id=42)
    preview = tmp_path / "preview.png"
    Image.new("RGB", (10, 10)).save(preview)
    up.notify(base.Summary("cats_by_kit_bot", True, 0, 3), preview)
    assert fake.photos[0]["chat_id"] == "42"
    assert "https://t.me/addemoji/cats_by_kit_bot" in fake.photos[0]["caption"]


# ------------------------------------------------------------- emoji map


def test_emoji_map_defaults_and_overrides(tmp_path):
    (tmp_path / "emoji.json").write_text(json.dumps({"cat": "😺", "dog.webm": ["🐶", "🦴"]}))
    m = emojis.load(tmp_path / "emoji.json")
    assert emojis.pick(m, "cat.webp") == ["😺"]
    assert emojis.pick(m, "dog.webm") == ["🐶", "🦴"]
    assert emojis.pick(m, "other.tgs") == ["⭐"]
    assert emojis.pick({}, "x.webp") == ["⭐"]


def test_emoji_map_rejects_too_many(tmp_path):
    (tmp_path / "emoji.json").write_text(json.dumps({"cat": ["😺"] * 21}))
    with pytest.raises(ValueError):
        emojis.load(tmp_path / "emoji.json")


# ------------------------------------------------------------- cli


def test_cli_uploads_only_valid_files(tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    out.mkdir()
    for name in ("a.webp", "b.webp"):
        Image.new("RGBA", (100, 100), (0, 0, 0, 255)).save(out / name, lossless=True)
    Image.new("RGB", (10, 10)).save(out / "preview.png")
    report = {
        "total": 3,
        "ok": 2,
        "files": [
            {"source": "a.png", "output": "a.webp", "ok": True},
            {"source": "b.png", "output": "b.webp", "ok": True},
            {"source": "c.png", "output": None, "ok": False},
        ],
    }
    (out / "report.json").write_text(json.dumps(report))
    fake = FakeTelegram()
    monkeypatch.setenv("TG_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TG_OWNER_ID", "42")
    monkeypatch.setattr(
        cli, "_bot_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler))
    )
    monkeypatch.setattr(http, "_default_sleep", lambda s: None)
    code = cli.main(["upload", str(out), "--pack-name", "cats", "--title", "Cats"])
    assert code == 0
    assert len(fake.sets["cats_by_kit_bot"]) == 2
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "SECRET" not in text and "cats" not in text  # public log shows counts only
    assert "2" in text
    assert fake.photos


def test_cli_upload_needs_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv("TG_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TG_OWNER_ID", raising=False)
    (tmp_path / "report.json").write_text(json.dumps({"files": []}))
    assert cli.main(["upload", str(tmp_path), "--pack-name", "x", "--title", "X"]) == 2


# ------------------------------------------------------------- determinism


@requires_ffmpeg
def test_video_encoding_is_byte_identical(tmp_path):
    frames = []
    for i in range(20):
        im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((i, 10, i + 40, 60), fill=(200, 50, i * 10, 255))
        frames.append(im)
    a = video.encode(frames, 30, tmp_path / "a.webm")
    b = video.encode(frames, 30, tmp_path / "b.webm")
    assert hashlib.sha256(a.read_bytes()).digest() == hashlib.sha256(b.read_bytes()).digest()
