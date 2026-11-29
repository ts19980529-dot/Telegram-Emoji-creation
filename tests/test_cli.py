import gzip
import json
import subprocess

from PIL import Image, ImageDraw

from conftest import lottie_doc, requires_ffmpeg
from emojikit import cli


def fake_remover(img):
    """Keep a centred disc, like a matting model would keep the subject."""
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    mask = Image.new("L", img.size, 0)
    w, h = img.size
    ImageDraw.Draw(mask).ellipse((w * 0.25, h * 0.25, w * 0.75, h * 0.75), fill=255)
    out.paste(img.convert("RGBA"), (0, 0), mask)
    return out


@requires_ffmpeg
def test_build_mixed_batch(tmp_path):
    src, out = tmp_path / "in", tmp_path / "out"
    src.mkdir()
    Image.new("RGB", (640, 480), (30, 120, 200)).save(src / "photo.jpg")
    frames = [Image.new("RGB", (200, 200), (i * 20, 50, 50)) for i in range(12)]
    frames[0].save(src / "anim.gif", save_all=True, append_images=frames[1:], duration=80, loop=0)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=60:duration=5",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=5",
            "-shortest",
            str(src / "clip.mp4"),
        ],
        check=True,
    )
    (src / "wave.json").write_text(json.dumps(lottie_doc()))
    (src / "notes.txt").write_text("not media")

    code = cli.main(["build", str(src), str(out)], remover=fake_remover)

    report = json.loads((out / "report.json").read_text())
    by_name = {f["source"]: f for f in report["files"]}
    assert by_name["photo.jpg"]["ok"] and by_name["photo.jpg"]["output"] == "photo.webp"
    assert by_name["anim.gif"]["ok"] and by_name["anim.gif"]["output"] == "anim.webm"
    assert by_name["clip.mp4"]["ok"] and by_name["clip.mp4"]["output"] == "clip.webm"
    assert by_name["wave.json"]["ok"] and by_name["wave.json"]["output"] == "wave.tgs"
    assert not by_name["notes.txt"]["ok"] and "UnsupportedInput" in by_name["notes.txt"]["error"]
    assert report["ok"] == 4 and code == 1
    assert json.loads(gzip.decompress((out / "wave.tgs").read_bytes()))["tgs"] == 1
    with Image.open(out / "preview.png") as sheet:
        assert sheet.width > 0


def test_build_empty_dir(tmp_path):
    (tmp_path / "in").mkdir()
    assert (
        cli.main(["build", str(tmp_path / "in"), str(tmp_path / "out")], remover=fake_remover) == 2
    )
