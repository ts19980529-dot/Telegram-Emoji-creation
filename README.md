# emojikit

Turn images, GIFs, videos and Lottie files into files that meet Telegram's
[custom emoji requirements](https://core.telegram.org/stickers).

| Source | Output |
| --- | --- |
| PNG, JPEG, WEBP, single-frame GIF | 100×100 WEBP with transparency |
| animated GIF / WEBP, MP4, MOV, WEBM | 100×100 VP9 WEBM with transparency, ≤ 3 s, ≤ 30 FPS, ≤ 256 KB, no audio |
| Lottie JSON, TGS | TGS (512×512, 60 FPS, ≤ 3 s, ≤ 64 KB) after checking forbidden features |

Every image and video goes through background removal (skipped when the source
is already transparent), cropping to the subject, an outline, and scaling.
Each output is checked against the requirements before it is reported as ready.
Pixel sources can not become TGS: TGS is a vector format and may not embed images.

## Local use

```sh
pip install ".[matting]"     # needs ffmpeg on PATH
emojikit build input/ out/   # writes the emoji, report.json and preview.png
```

Options: `--model` (default `isnet-general-use`), `--outline` (px, default 3),
`--outline-color` (hex, default `ffffff`), `--margin` (px, default 4), `--max-fps`.

## GitHub Actions

Run the **build emoji** workflow from the Actions tab with a direct download
link to a `.zip` of source files. Results are uploaded as the `emoji` artifact
and kept for one day. This repository is public, so anyone signed in to GitHub
can download that artifact while it exists; do not use private material.

## Development

```sh
pip install -e ".[dev]"
ruff check . && pytest
```
