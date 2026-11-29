"""Command line: ``emojikit build INPUT_DIR OUTPUT_DIR``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from emojikit import matting, pipeline, preview


def _color(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    if len(value) != 6:
        raise argparse.ArgumentTypeError("use a hex colour such as ffffff")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="emojikit", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="convert every file in INPUT_DIR")
    b.add_argument("input_dir", type=Path)
    b.add_argument("output_dir", type=Path)
    b.add_argument("--outline", type=int, default=3, help="outline width in px at 100x100")
    b.add_argument("--outline-color", type=_color, default=(255, 255, 255))
    b.add_argument("--margin", type=int, default=4, help="empty border in px at 100x100")
    b.add_argument("--max-fps", type=int, default=30)
    b.add_argument("--model", default=matting.DEFAULT_MODEL, help="rembg model name")
    return p


def main(argv: list[str] | None = None, remover: matting.Remover | None = None) -> int:
    args = build_parser().parse_args(argv)
    sources = sorted(
        p for p in args.input_dir.rglob("*") if p.is_file() and not p.name.startswith(".")
    )
    if not sources:
        print(f"no input files in {args.input_dir}", file=sys.stderr)
        return 2
    args.output_dir.mkdir(parents=True, exist_ok=True)
    remover = remover or matting.RembgRemover(args.model)
    opts = pipeline.Options(
        outline_px=args.outline,
        outline_color=args.outline_color,
        margin_px=args.margin,
        max_fps=min(args.max_fps, 30),
    )
    results = []
    for src in sources:
        res = pipeline.process(src, args.output_dir, remover, opts)
        status = "ok" if res.ok else "FAIL"
        detail = res.error or "; ".join(res.violations)
        print(f"[{status}] {src.name} -> {res.output or '-'} {detail}".rstrip())
        results.append(res)
    report = {
        "total": len(results),
        "ok": sum(r.ok for r in results),
        "files": [r.to_json() for r in results],
    }
    (args.output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    preview.contact_sheet(results, args.output_dir / "preview.png")
    print(f"{report['ok']}/{report['total']} files ready in {args.output_dir}")
    return 0 if report["ok"] == report["total"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
