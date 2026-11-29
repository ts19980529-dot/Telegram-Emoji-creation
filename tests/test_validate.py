import gzip
import json

from conftest import lottie_doc, make_png, make_webm, requires_ffmpeg
from emojikit import validate


def codes(violations):
    return {v.code for v in violations}


# ---- static ----


def test_static_png_100_ok(tmp_path):
    assert validate.validate_static(make_png(tmp_path / "a.png")) == []


def test_static_wrong_size(tmp_path):
    assert "size" in codes(validate.validate_static(make_png(tmp_path / "a.png", size=(101, 100))))


def test_static_wrong_format(tmp_path):
    from PIL import Image

    p = tmp_path / "a.jpg"
    Image.new("RGB", (100, 100)).save(p)
    assert "format" in codes(validate.validate_static(p))


def test_static_webp_ok(tmp_path):
    from PIL import Image

    p = tmp_path / "a.webp"
    Image.new("RGBA", (100, 100)).save(p, "WEBP", lossless=True)
    assert validate.validate_static(p) == []


# ---- video ----


@requires_ffmpeg
def test_video_ok(tmp_path):
    assert validate.validate_video(make_webm(tmp_path / "a.webm")) == []


@requires_ffmpeg
def test_video_wrong_size(tmp_path):
    assert "size" in codes(validate.validate_video(make_webm(tmp_path / "a.webm", size=128)))


@requires_ffmpeg
def test_video_too_long(tmp_path):
    assert "duration" in codes(validate.validate_video(make_webm(tmp_path / "a.webm", seconds=3.5)))


@requires_ffmpeg
def test_video_fps_too_high(tmp_path):
    assert "fps" in codes(validate.validate_video(make_webm(tmp_path / "a.webm", fps=60)))


@requires_ffmpeg
def test_video_has_audio(tmp_path):
    assert "audio" in codes(validate.validate_video(make_webm(tmp_path / "a.webm", audio=True)))


@requires_ffmpeg
def test_video_wrong_codec(tmp_path):
    p = make_webm(tmp_path / "a.webm", codec="libvpx")
    assert "codec" in codes(validate.validate_video(p))


@requires_ffmpeg
def test_video_too_big(tmp_path, monkeypatch):
    p = make_webm(tmp_path / "a.webm")
    monkeypatch.setattr(validate, "VIDEO_MAX_BYTES", 100)
    assert "filesize" in codes(validate.validate_video(p))


# ---- tgs ----


def write_tgs(path, doc):
    path.write_bytes(gzip.compress(json.dumps(doc, separators=(",", ":")).encode()))
    return path


def test_tgs_ok(tmp_path):
    assert validate.validate_tgs(write_tgs(tmp_path / "a.tgs", lottie_doc())) == []


def test_tgs_canvas(tmp_path):
    assert "canvas" in codes(
        validate.validate_tgs(write_tgs(tmp_path / "a.tgs", lottie_doc(w=500)))
    )


def test_tgs_fps(tmp_path):
    assert "fps" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", lottie_doc(fr=30))))


def test_tgs_duration(tmp_path):
    doc = lottie_doc(op=181)
    assert "duration" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", doc)))


def test_tgs_not_gzip(tmp_path):
    p = tmp_path / "a.tgs"
    p.write_text(json.dumps(lottie_doc()))
    assert "format" in codes(validate.validate_tgs(p))


def test_tgs_too_big(tmp_path, monkeypatch):
    monkeypatch.setattr(validate, "TGS_MAX_BYTES", 10)
    assert "filesize" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", lottie_doc())))


def test_tgs_forbidden_image_layer(tmp_path):
    doc = lottie_doc()
    doc["layers"].append({"ty": 2, "ind": 2, "refId": "img"})
    assert "forbidden" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", doc)))


def test_tgs_forbidden_expression(tmp_path):
    doc = lottie_doc()
    doc["layers"][0]["ks"]["r"]["x"] = "time * 10"
    assert "forbidden" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", doc)))


def test_tgs_forbidden_mask(tmp_path):
    doc = lottie_doc()
    doc["layers"][0]["hasMask"] = True
    doc["layers"][0]["masksProperties"] = [{"mode": "a"}]
    assert "forbidden" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", doc)))


def test_tgs_forbidden_repeater(tmp_path):
    doc = lottie_doc()
    doc["layers"][0]["shapes"].append({"ty": "rp"})
    assert "forbidden" in codes(validate.validate_tgs(write_tgs(tmp_path / "a.tgs", doc)))
