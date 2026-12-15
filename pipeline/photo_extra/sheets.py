"""Generate blinded contact sheets and enlarged zoom-in sheets inside _local/photo_extra/."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .common import LOCAL_OUT, PKG, THUMBS

BG = (36, 36, 36)
BORDER = (145, 145, 145)
VETO_BORDER = (220, 70, 70)
TEXT_COLOR = (240, 240, 240)
VETO_TEXT = (255, 130, 130)


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial.ttf",
    ):
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_grid(
    rows: list[tuple[str, str, bool]],
    out_path: Path,
    *,
    cols: int,
    rows_n: int,
    cell: int,
    pad: int = 12,
    label_h: int = 24,
    font_size: int = 16,
    quality: int = 92,
) -> None:
    """Render (label, sha1, is_veto) items preserving aspect ratio, zero crop, EXIF-transposed."""
    w = pad + cols * (cell + pad)
    h = pad + rows_n * (cell + label_h + pad)
    canvas = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(canvas)
    font = _font(font_size)

    for idx, (label, sha1, is_veto) in enumerate(rows):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell + pad)
        y0 = pad + r * (cell + label_h + pad)
        draw.rectangle(
            [x0 - 1, y0 - 1, x0 + cell, y0 + cell],
            outline=VETO_BORDER if is_veto else BORDER,
            width=2 if is_veto else 1,
        )
        with Image.open(THUMBS / f"{sha1}.img") as im:
            img = ImageOps.exif_transpose(im)
            if img.mode == "RGBA":
                bg_img = Image.new("RGB", img.size, (128, 128, 128))
                bg_img.paste(img, mask=img.split()[3])
                img = bg_img
            else:
                img = img.convert("RGB")
            img.thumbnail((cell, cell), Image.Resampling.LANCZOS)
            ox = x0 + (cell - img.width) // 2
            oy = y0 + (cell - img.height) // 2
            canvas.paste(img, (ox, oy))
        text = f"{label} [VETO]" if is_veto else label
        draw.text(
            (x0 + 2, y0 + cell + 3),
            text,
            fill=VETO_TEXT if is_veto else TEXT_COLOR,
            font=font,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "JPEG", quality=quality, subsampling=0)


def build_contact_sheets(
    cohort: str | None = None, per_sheet: int = 24, cols: int = 4, cell: int = 280
) -> list[Path]:
    q = pd.read_csv(PKG / "queue.csv")
    if cohort:
        q = q[q.cohort == cohort].copy()
    if q.empty:
        raise ValueError(f"No rows for cohort={cohort!r}")
    out_dir = LOCAL_OUT / "sheets"
    created: list[Path] = []
    for cname, g in q.groupby("cohort", sort=False):
        items = [
            (str(r.review_id), str(r.sha1), bool(r.has_prior_veto))
            for r in g.itertuples()
        ]
        n_sheets = math.ceil(len(items) / per_sheet)
        for i in range(n_sheets):
            chunk = items[i * per_sheet : (i + 1) * per_sheet]
            actual_rows = math.ceil(len(chunk) / cols)
            out_path = out_dir / f"{cname}_s{i + 1:02d}.jpg"
            render_grid(chunk, out_path, cols=cols, rows_n=actual_rows, cell=cell)
            created.append(out_path)
    print(f"Rendered {len(created)} contact sheets in {out_dir}")
    return created


def build_zoom_sheets(
    ids: list[str], tag: str, cols: int = 3, per_sheet: int = 6, cell: int = 480
) -> list[Path]:
    q = pd.read_csv(PKG / "queue.csv").set_index("review_id")
    missing = [i for i in ids if i not in q.index]
    if missing:
        raise KeyError(f"Unknown review_ids: {missing[:10]}")
    items = [(i, str(q.loc[i, "sha1"]), bool(q.loc[i, "has_prior_veto"])) for i in ids]
    out_dir = LOCAL_OUT / "zoom" / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    n_sheets = math.ceil(len(items) / per_sheet)
    for i in range(n_sheets):
        chunk = items[i * per_sheet : (i + 1) * per_sheet]
        actual_rows = math.ceil(len(chunk) / cols)
        out_path = out_dir / f"{tag}_z{i + 1:02d}.jpg"
        render_grid(
            chunk,
            out_path,
            cols=cols,
            rows_n=actual_rows,
            cell=cell,
            font_size=18,
            label_h=28,
            quality=95,
        )
        created.append(out_path)
    print(f"Rendered {len(created)} zoom sheets for {len(items)} images in {out_dir}")
    return created


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("contacts")
    c.add_argument("--cohort", default=None)
    z = sub.add_parser("zoom")
    z.add_argument("--tag", required=True)
    z.add_argument("--ids-file", required=True)
    z.add_argument("--cols", type=int, default=3)
    z.add_argument("--per-sheet", type=int, default=9)
    z.add_argument("--cell", type=int, default=450)
    args = p.parse_args()
    if args.cmd == "contacts":
        build_contact_sheets(args.cohort)
    else:
        ids = [
            line.strip()
            for line in Path(args.ids_file).read_text().splitlines()
            if line.strip()
        ]
        build_zoom_sheets(
            ids, args.tag, cols=args.cols, per_sheet=args.per_sheet, cell=args.cell
        )
