"""Render blinded contact sheets and native-resolution zoom sheets into _local/album_local/."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .common import LOCAL_OUT, PKG, THUMBS, read_csv_no_na

BG = (36, 36, 36)
BORDER = (145, 145, 145)
TEXT_COLOR = (242, 242, 242)
SUB_COLOR = (180, 195, 210)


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


def _load_rgb(sha1: str) -> Image.Image:
    with Image.open(THUMBS / f"{sha1}.img") as im:
        img = ImageOps.exif_transpose(im)
        if img.mode in ("RGBA", "LA") or (
            img.mode == "P" and "transparency" in img.info
        ):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (128, 128, 128))
            bg.paste(rgba, mask=rgba.split()[3])
            return bg
        return img.convert("RGB")


def render_grid(
    items: list[tuple[str, str]],
    out_path: Path,
    *,
    cols: int,
    rows_n: int,
    cell: int,
    pad: int = 12,
    label_h: int = 26,
    font_size: int = 17,
    quality: int = 92,
    subsampling: int = 0,
    optimize: bool = False,
) -> int:
    """Render blinded (review_id, sha1) items preserving aspect ratio, zero crop, EXIF-transposed."""
    w = pad + cols * (cell + pad)
    h = pad + rows_n * (cell + label_h + pad)
    canvas = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(canvas)
    font = _font(font_size)

    for idx, (label, sha1) in enumerate(items):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell + pad)
        y0 = pad + r * (cell + label_h + pad)
        draw.rectangle([x0 - 1, y0 - 1, x0 + cell, y0 + cell], outline=BORDER, width=1)
        img = _load_rgb(sha1)
        img.thumbnail((cell, cell), Image.Resampling.LANCZOS)
        ox = x0 + (cell - img.width) // 2
        oy = y0 + (cell - img.height) // 2
        canvas.paste(img, (ox, oy))
        draw.text((x0 + 3, y0 + cell + 4), label, fill=TEXT_COLOR, font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(
        out_path, "JPEG", quality=quality, subsampling=subsampling, optimize=optimize
    )
    return int(out_path.stat().st_size)


def build_contact_sheets(
    prefix: str | None = None,
    cols: int = 5,
    per_sheet: int = 25,
    cell: int = 300,
    *,
    out_dir: Path | None = None,
    quality: int = 92,
    subsampling: int = 0,
    optimize: bool = False,
    pad: int = 12,
    label_h: int = 26,
    font_size: int = 17,
) -> list[Path]:
    q = read_csv_no_na(PKG / "queue.csv")
    if prefix:
        q = q[q.review_id.str.startswith(prefix)].copy()
    if q.empty:
        raise ValueError(f"No rows matching prefix={prefix!r}")
    target_dir = out_dir or (LOCAL_OUT / "sheets")
    created: list[Path] = []
    # Group by P vs C so numbering is continuous and clean (P_s01..P_s34, C_s01..C_s21)
    for grp in ("P", "C"):
        sub = q[q.review_id.str.startswith(grp)]
        if sub.empty:
            continue
        items = list(zip(sub.review_id.tolist(), sub.sha1.tolist()))
        n_sheets = math.ceil(len(items) / per_sheet)
        for i in range(n_sheets):
            chunk = items[i * per_sheet : (i + 1) * per_sheet]
            actual_rows = math.ceil(len(chunk) / cols)
            out_path = target_dir / f"{grp}_s{i + 1:02d}.jpg"
            render_grid(
                chunk,
                out_path,
                cols=cols,
                rows_n=actual_rows,
                cell=cell,
                pad=pad,
                label_h=label_h,
                font_size=font_size,
                quality=quality,
                subsampling=subsampling,
                optimize=optimize,
            )
            created.append(out_path)
    total_b = sum(p.stat().st_size for p in created)
    print(f"Rendered {len(created)} contact sheets ({total_b:,} bytes) in {target_dir}")
    return created


def build_zoom_sheets(
    ids: list[str],
    tag: str,
    cols: int = 3,
    per_sheet: int = 9,
    cell: int = 500,
    *,
    quality: int = 95,
    subsampling: int = 0,
    optimize: bool = False,
) -> list[Path]:
    q = read_csv_no_na(PKG / "queue.csv").set_index("review_id")
    missing = [i for i in ids if i not in q.index]
    if missing:
        raise KeyError(f"Unknown review_ids: {missing[:10]}")
    items = [(i, str(q.loc[i, "sha1"])) for i in ids]
    out_dir = LOCAL_OUT / "zoom" / tag
    out_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale files in this tag dir if regenerating
    for old in out_dir.glob(f"{tag}_z*.jpg"):
        old.unlink()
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
            pad=10,
            label_h=24,
            font_size=16,
            quality=quality,
            subsampling=subsampling,
            optimize=optimize,
        )
        created.append(out_path)
    total_b = sum(p.stat().st_size for p in created)
    print(
        f"Rendered {len(created)} zoom sheets for {len(items)} images ({total_b:,} bytes) in {out_dir}"
    )
    return created


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("contacts")
    c.add_argument("--prefix", default=None)
    c.add_argument("--cols", type=int, default=5)
    c.add_argument("--per-sheet", type=int, default=25)
    c.add_argument("--cell", type=int, default=300)
    c.add_argument("--quality", type=int, default=92)
    c.add_argument("--subsampling", type=int, default=0)
    c.add_argument("--optimize", action="store_true")
    c.add_argument("--out-dir", type=Path, default=None)
    z = sub.add_parser("zoom")
    z.add_argument("--tag", required=True)
    z.add_argument("--ids-file", required=True)
    z.add_argument("--cols", type=int, default=3)
    z.add_argument("--per-sheet", type=int, default=9)
    z.add_argument("--cell", type=int, default=500)
    z.add_argument("--quality", type=int, default=95)
    z.add_argument("--subsampling", type=int, default=0)
    z.add_argument("--optimize", action="store_true")
    args = ap.parse_args()
    if args.cmd == "contacts":
        build_contact_sheets(
            args.prefix,
            cols=args.cols,
            per_sheet=args.per_sheet,
            cell=args.cell,
            out_dir=args.out_dir,
            quality=args.quality,
            subsampling=args.subsampling,
            optimize=args.optimize,
        )
    else:
        ids = [
            line.strip()
            for line in Path(args.ids_file).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        build_zoom_sheets(
            ids,
            args.tag,
            cols=args.cols,
            per_sheet=args.per_sheet,
            cell=args.cell,
            quality=args.quality,
            subsampling=args.subsampling,
            optimize=args.optimize,
        )
