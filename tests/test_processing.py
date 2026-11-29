import gzip
import json
import subprocess

import numpy as np
import pytest
from PIL import Image, ImageDraw

from conftest import lottie_doc, make_png, requires_ffmpeg
from emojikit import compose, detect, matting, validate
from emojikit.encode import static, tgs, video

# ---- detect ----


def test_detect_static(tmp_path):
    assert detect.detect(make_png(tmp_path / "a.png")) is detect.Kind.STATIC


def test_detect_jpeg_static(tmp_path):
    p = tmp_path / "a.jpg"
    Image.new("RGB", (50, 50)).save(p)
    assert detect.detect(p) is detect.Kind.STATIC


def _gif(path, n=4):
    frames = [Image.new("RGB", (60, 60), (i * 60, 0, 0)) for i in range(n)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    return path


def test_detect_animated_gif(tmp_path):
    assert detect.detect(_gif(tmp_path / "a.gif")) is detect.Kind.ANIMATED


def test_detect_single_frame_gif_is_static(tmp_path):
    assert detect.detect(_gif(tmp_path / "a.gif", n=1)) is detect.Kind.STATIC


def test_detect_lottie_and_tgs(tmp_path):
    j = tmp_path / "a.json"
    j.write_text(json.dumps(lottie_doc()))
    t = tmp_path / "b.tgs"
    t.write_bytes(gzip.compress(j.read_bytes()))
    assert detect.detect(j) is detect.Kind.LOTTIE
    assert detect.detect(t) is detect.Kind.LOTTIE


def test_detect_unknown(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("hi")
    with pytest.raises(detect.UnsupportedInput):
        detect.detect(p)


# ---- matting ----


def test_has_transparency():
    opaque = Image.new("RGBA", (50, 50), (255, 0, 0, 255))
    clear = make_alpha_disc()
    assert not matting.has_transparency(opaque)
    assert matting.has_transparency(clear)


def make_alpha_disc(size=200, box=(50, 50, 150, 150)):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse(box, fill=(0, 0, 255, 255))
    return img


def test_ensure_alpha_skips_remover_when_already_transparent():
    calls = []

    def remover(img):
        calls.append(1)
        return img

    matting.ensure_alpha([make_alpha_disc()], remover)
    assert calls == []


def test_ensure_alpha_calls_remover_for_opaque():
    calls = []

    def remover(img):
        calls.append(1)
        return make_alpha_disc(img.width, (10, 10, 40, 40))

    out = matting.ensure_alpha([Image.new("RGB", (50, 50), "white")], remover)
    assert calls == [1] and out[0].mode == "RGBA"


# ---- compose ----


def test_compose_size_and_centered():
    frames = compose.compose([make_alpha_disc(400, (0, 0, 100, 100))], outline_px=0)
    assert frames[0].size == (100, 100)
    a = np.array(frames[0])[:, :, 3]
    ys, xs = np.nonzero(a > 128)
    assert abs((xs.min() + xs.max()) / 2 - 49.5) <= 1.5
    assert abs((ys.min() + ys.max()) / 2 - 49.5) <= 1.5


def test_compose_keeps_margin():
    frames = compose.compose([make_alpha_disc()], outline_px=3, margin_px=4)
    a = np.array(frames[0])[:, :, 3]
    assert a[:3, :].max() == 0 and a[-3:, :].max() == 0
    assert a[:, :3].max() == 0 and a[:, -3:].max() == 0


def test_compose_outline_adds_white_ring():
    frames = compose.compose([make_alpha_disc()], outline_px=3, outline_color=(255, 255, 255))
    px = np.array(frames[0])
    a = px[:, :, 3]
    ys, xs = np.nonzero(a > 200)
    edge = px[ys.min() + 1, 50]
    assert tuple(edge[:3]) == pytest.approx((255, 255, 255), abs=40)
    center = px[50, 50]
    assert tuple(center[:3]) == pytest.approx((0, 0, 255), abs=10)


def test_compose_uses_union_bbox_so_frames_do_not_jitter():
    a = make_alpha_disc(200, (0, 0, 50, 50))
    b = make_alpha_disc(200, (150, 150, 200, 200))
    fa, fb = compose.compose([a, b], outline_px=0)
    ca = np.argwhere(np.array(fa)[:, :, 3] > 128).mean(axis=0)
    cb = np.argwhere(np.array(fb)[:, :, 3] > 128).mean(axis=0)
    assert ca[0] < 50 and cb[0] > 50


def test_compose_rejects_empty_frame():
    with pytest.raises(compose.EmptyImage):
        compose.compose([Image.new("RGBA", (50, 50), (0, 0, 0, 0))])


# ---- encoders ----


def test_static_encoder_output_is_valid(tmp_path):
    out = tmp_path / "a.webp"
    static.encode(compose.compose([make_alpha_disc()])[0], out)
    assert validate.validate_static(out) == []
    with Image.open(out) as img:
        assert img.mode == "RGBA"


def test_resample_timeline_caps_fps_and_duration():
    frames = [Image.new("RGBA", (10, 10)) for _ in range(300)]
    out, fps = video.resample(frames, [1 / 60] * 300, max_fps=30, max_seconds=3.0)
    assert fps == 30 and len(out) == 90


def test_resample_keeps_low_fps():
    frames = [Image.new("RGBA", (10, 10)) for _ in range(10)]
    out, fps = video.resample(frames, [0.1] * 10, max_fps=30, max_seconds=3.0)
    assert fps == 10 and len(out) == 10


def test_load_gif_frames(tmp_path):
    frames, durations = video.load_frames(_gif(tmp_path / "a.gif"))
    assert len(frames) == 4 and durations == pytest.approx([0.1] * 4)


@requires_ffmpeg
def test_load_video_frames(tmp_path):
    p = tmp_path / "a.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=64x48:rate=25:duration=1",
            str(p),
        ],
        check=True,
    )
    frames, durations = video.load_frames(p)
    assert 24 <= len(frames) <= 26 and durations[0] == pytest.approx(0.04, abs=1e-3)


@requires_ffmpeg
def test_video_encoder_output_is_valid_and_has_alpha(tmp_path):
    frames = compose.compose([make_alpha_disc(200, (20 + i, 20, 120 + i, 120)) for i in range(60)])
    out = tmp_path / "a.webm"
    video.encode(frames, 30, out)
    assert validate.validate_video(out) == []
    info = validate.probe(out)
    tags = {k.lower(): v for k, v in info["streams"][0].get("tags", {}).items()}
    assert tags.get("alpha_mode") == "1"


@requires_ffmpeg
def test_video_encoder_shrinks_to_fit(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    frames = [
        Image.fromarray(rng.integers(0, 255, (100, 100, 4), dtype=np.uint8), "RGBA")
        for _ in range(90)
    ]
    monkeypatch.setattr(validate, "VIDEO_MAX_BYTES", 120_000)
    out = tmp_path / "a.webm"
    video.encode(frames, 30, out)
    assert out.stat().st_size <= 120_000


def test_tgs_encoder_from_json(tmp_path):
    src = tmp_path / "a.json"
    src.write_text(json.dumps(lottie_doc(), indent=2))
    out = tmp_path / "a.tgs"
    tgs.encode(src, out)
    assert validate.validate_tgs(out) == []
    assert validate.load_tgs(out)["tgs"] == 1


def test_tgs_encoder_rejects_bad_lottie(tmp_path):
    src = tmp_path / "a.json"
    src.write_text(json.dumps(lottie_doc(w=300)))
    with pytest.raises(tgs.InvalidLottie) as err:
        tgs.encode(src, tmp_path / "a.tgs")
    assert "canvas" in str(err.value)
