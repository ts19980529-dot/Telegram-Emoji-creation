import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)


def make_png(path: Path, size=(100, 100), mode="RGBA", color=(255, 0, 0, 255)) -> Path:
    img = Image.new(mode, size, (0, 0, 0, 0) if mode == "RGBA" else (255, 255, 255))
    d = ImageDraw.Draw(img)
    w, h = size
    d.ellipse((w * 0.2, h * 0.2, w * 0.8, h * 0.8), fill=color if mode == "RGBA" else color[:3])
    img.save(path)
    return path


def make_webm(path: Path, size=100, seconds=1.0, fps=30, audio=False, codec="libvpx-vp9") -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size={size}x{size}:rate={fps}:duration={seconds}",
    ]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=duration={seconds}"]
    cmd += ["-c:v", codec, "-b:v", "100k"]
    cmd += ["-c:a", "libopus"] if audio else ["-an"]
    cmd += [str(path)]
    subprocess.run(cmd, check=True)
    return path


def lottie_doc(**over) -> dict:
    doc = {
        "v": "5.5.2",
        "fr": 60,
        "ip": 0,
        "op": 120,
        "w": 512,
        "h": 512,
        "ddd": 0,
        "assets": [],
        "layers": [
            {
                "ddd": 0,
                "ind": 1,
                "ty": 4,
                "nm": "circle",
                "sr": 1,
                "ao": 0,
                "ip": 0,
                "op": 120,
                "st": 0,
                "ks": {
                    "o": {"a": 0, "k": 100},
                    "r": {"a": 0, "k": 0},
                    "p": {"a": 0, "k": [256, 256, 0]},
                    "a": {"a": 0, "k": [0, 0, 0]},
                    "s": {"a": 0, "k": [100, 100, 100]},
                },
                "shapes": [
                    {"ty": "el", "p": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [200, 200]}},
                    {"ty": "fl", "c": {"a": 0, "k": [1, 0, 0, 1]}, "o": {"a": 0, "k": 100}},
                ],
            }
        ],
    }
    doc.update(over)
    return doc
