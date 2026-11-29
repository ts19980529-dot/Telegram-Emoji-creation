"""Command line: ``emojikit build INPUT_DIR OUTPUT_DIR`` and ``emojikit upload OUTPUT_DIR``."""

from __future__ import annotations

import argparse
import json
import logging
import os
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
    b.add_argument("--quiet", action="store_true", help="print only the final count")
    u = sub.add_parser("upload", help="upload the valid files in OUTPUT_DIR with a bot")
    u.add_argument("output_dir", type=Path)
    u.add_argument("--pack-name", required=True, help="short name; _by_<bot> is added")
    u.add_argument("--title", required=True)
    u.add_argument("--adaptive-color", action="store_true", help="recolour to match the theme")
    u.add_argument("--emoji-map", type=Path, help="emoji.json (default: OUTPUT_DIR/emoji.json)")
    u.add_argument("--no-notify", action="store_true", help="do not message the owner")
    return p


def _bot_client():  # replaced in tests
    import httpx

    return httpx.Client(timeout=60)


def upload(args) -> int:
    """Secrets come only from the environment. Output shows counts, never names or tokens."""
    from emojikit.upload import base, botapi, emojis, http

    logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines include the token
    token, owner = os.environ.get("TG_BOT_TOKEN"), os.environ.get("TG_OWNER_ID")
    if not token or not owner or not owner.isdigit():
        print("set TG_BOT_TOKEN and TG_OWNER_ID (numeric user id)", file=sys.stderr)
        return 2
    report = json.loads((args.output_dir / "report.json").read_text())
    mapping = emojis.load(args.emoji_map or args.output_dir / "emoji.json")
    items = [
        base.Item(args.output_dir / f["output"], emojis.pick(mapping, f["output"]))
        for f in report["files"]
        if f.get("ok") and f.get("output")
    ]
    if not items:
        print("no valid files to upload", file=sys.stderr)
        return 2
    up = botapi.BotApiUploader(http.BotApi(token, client=_bot_client()), owner_id=int(owner))
    try:
        summary = base.upload_pack(up, args.pack_name, args.title, items, args.adaptive_color)
        if not args.no_notify:
            preview = args.output_dir / "preview.png"
            up.notify(summary, preview if preview.exists() else None)
    except (http.TelegramError, base.PackFull, ValueError) as exc:
        print(f"upload failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"uploaded {len(items)} files; pack now holds {summary.after} emoji "
        f"({summary.after - summary.before} new)"
    )
    return 0


def main(argv: list[str] | None = None, remover: matting.Remover | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "upload":
        return upload(args)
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
        if not args.quiet:
            print(f"[{status}] {src.name} -> {res.output or '-'} {detail}".rstrip())
        results.append(res)
    report = {
        "total": len(results),
        "ok": sum(r.ok for r in results),
        "files": [r.to_json() for r in results],
    }
    (args.output_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    preview.contact_sheet(results, args.output_dir / "preview.png")
    print(f"{report['ok']}/{report['total']} files ready")
    return 0 if report["ok"] == report["total"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
