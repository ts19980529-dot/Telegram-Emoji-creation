"""Turn one source file into one validated emoji file."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from PIL import Image

from emojikit import compose, detect, matting, validate
from emojikit.encode import static, tgs, video


@dataclass
class Options:
    outline_px: int = 3
    outline_color: tuple[int, int, int] = (255, 255, 255)
    margin_px: int = 4
    max_fps: int = validate.VIDEO_MAX_FPS


@dataclass
class Result:
    source: str
    kind: str | None = None
    output: str | None = None
    ok: bool = False
    violations: list[str] = field(default_factory=list)
    error: str | None = None
    preview: Image.Image | None = field(default=None, repr=False)

    def to_json(self) -> dict:
        data = asdict(self)
        data.pop("preview")
        return data


def process(src: Path, outdir: Path, remover: matting.Remover, opts: Options) -> Result:
    src, outdir = Path(src), Path(outdir)
    res = Result(source=src.name)
    try:
        kind = detect.detect(src)
        res.kind = kind.value
        if kind is detect.Kind.LOTTIE:
            out = tgs.encode(src, outdir / f"{src.stem}.tgs")
        elif kind is detect.Kind.STATIC:
            with Image.open(src) as img:
                frames = [img.convert("RGBA")]
            frames = _compose(matting.ensure_alpha(frames, remover), opts)
            res.preview = frames[0]
            out = static.encode(frames[0], outdir / f"{src.stem}.webp")
        else:
            raw, durations = video.load_frames(src)
            picked, fps = video.resample(raw, durations, max_fps=opts.max_fps)
            frames = _compose(matting.ensure_alpha(picked, remover), opts)
            res.preview = frames[len(frames) // 2]
            out = video.encode(frames, fps, outdir / f"{src.stem}.webm")
        res.output = out.name
        res.violations = [f"{v.code}: {v.message}" for v in validate.validate_file(out)]
        res.ok = not res.violations
    except Exception as exc:  # noqa: BLE001 - one bad file must not stop the batch
        res.error = f"{type(exc).__name__}: {exc}"
    return res


def _compose(frames, opts: Options):
    return compose.compose(
        frames,
        outline_px=opts.outline_px,
        outline_color=opts.outline_color,
        margin_px=opts.margin_px,
    )
