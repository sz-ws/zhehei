"""把墨條換成自訂圖形：一個 SVG，或字型內的一個字。直接改現成的字型，不需底字，也不必重新建置。

python cover.py covers/paw.svg
python cover.py 喵 --name Meow
"""
from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen, RecordingPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import SVGPath
from fontTools.ttLib import TTFont

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from rules import RuleBuilder  # noqa: E402
from shapes import MaskShapes  # noqa: E402
from variable import set_deltas, shape_masters  # noqa: E402

VF = ROOT / "dist" / "ZheheiSansTW-VF.ttf"
SVG_SIZE = 1000       # SVG 先放大到與字身相同的尺度，再轉成二次曲線
Drawing = Callable[[MaskShapes, str], tuple[RecordingPen, tuple[float, ...]]]


def mask_glyphs(font: TTFont) -> dict[str, str]:
    """遮蔽圖形的規則名 → 字符名。正式檔不含字符名稱，依建置時的順序由尾端回推。"""
    shapes = list(MaskShapes(font.getBestCmap(), font.getGlyphSet()).all())
    temps = RuleBuilder(font.getBestCmap()).build()[3]
    order = font.getGlyphOrder()
    start = len(order) - len(temps) - len(shapes)
    return {name: order[start + i] for i, name in enumerate(shapes)} if start > 0 else {}


def cover_glyphs(font: TTFont) -> dict[str, str]:
    """只取墨條；其餘樣式不動。字塊從不修改，外形不符即表示字型與規則不是同一版。"""
    glyf, found = font["glyf"], mask_glyphs(font)
    tile = MaskShapes(font.getBestCmap(), font.getGlyphSet()).tile("h")[0]
    if not found or glyf[found["tile.h"]].getCoordinates(glyf)[0] != tile.getCoordinates(glyf)[0]:
        raise SystemExit("這不是目前版本的遮黑體。請改用 dist/ 內的字型。")
    return {name: glyph for name, glyph in found.items() if name.startswith("bar.")}


def from_svg(path: Path) -> Drawing:
    """SVG 等比縮放，置於字的外框中央。"""
    if not path.is_file():
        raise SystemExit(f"找不到 {path}。請給 SVG 檔，或單一個字。")
    raw = RecordingPen()
    try:
        SVGPath(str(path)).draw(raw)
    except (SyntaxError, ValueError, IndexError, NotImplementedError) as err:   # XML 解析錯誤屬 SyntaxError
        raise SystemExit(f"無法讀取 {path.name}：{err}") from err
    bounds = _bounds(raw)
    if not bounds or bounds[0] == bounds[2] or bounds[1] == bounds[3]:
        raise SystemExit(f"{path.name} 沒有外框圖形。請先將線條與文字轉為外框。")
    x0, y0, x1, y1 = bounds
    unit = SVG_SIZE / max(x1 - x0, y1 - y0)
    pen = RecordingPen()
    # 先取整數，頭尾相接的點才會完全重合，各主版的節點數才一致
    raw.replay(TransformPen(Cu2QuPen(RoundingPen(pen), 1.0), (unit, 0, 0, -unit, -(x0 + x1) / 2 * unit, (y0 + y1) / 2 * unit)))
    w, h = (x1 - x0) * unit, (y1 - y0) * unit

    def draw(shape: MaskShapes, size: str):
        if size == "h":
            left, bottom, right, top = shape.frame
        else:
            left = right = shape.bearing["d"]
            bottom, top = 0, shape.cap
        width = shape.widths[size]
        scale = min((width - left - right) / w, (top - bottom) / h)
        return pen, (scale, 0, 0, scale, (left + width - right) / 2, (bottom + top) / 2)

    return draw


def from_character(ch: str) -> Drawing:
    """字型內的字：漢字格照原樣顯示，數字格等比縮小。"""
    def draw(shape: MaskShapes, size: str):
        name = shape.cmap.get(ord(ch))
        if name is None:
            raise SystemExit(f"字型內沒有「{ch}」。")
        pen = DecomposingRecordingPen(shape.glyph_set)
        shape.glyph_set[name].draw(pen)
        if not pen.value:
            raise SystemExit(f"「{ch}」沒有外框圖形。")
        width, advance = shape.widths[size], shape.glyph_set[name].width
        scale = min(1, width / advance)
        return pen, (scale, 0, 0, scale, (width - advance * scale) / 2, (1 - scale) * shape.cap / 2)

    return draw


def _bounds(recording: RecordingPen) -> tuple[float, ...] | None:
    pen = BoundsPen(None)
    recording.replay(pen)
    return pen.bounds


def replace_covers(font: TTFont, draw: Drawing) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    targets = cover_glyphs(font)
    locations, model = shape_masters() if "gvar" in font else ([{}], None)
    masters = [MaskShapes(font.getBestCmap(), font.getGlyphSet(location=loc, normalized=True)) for loc in locations]
    drawn = {size: [_glyph(*draw(m, size)) for m in masters] for size in "hd"}
    for rule_name, name in targets.items():
        size = rule_name.split(".")[1]
        glyph = drawn[size][0]
        glyph.recalcBounds(glyf)
        glyf[name] = glyph
        hmtx[name] = (hmtx[name][0], glyph.xMin)
        if model:
            set_deltas(font, name, model, [(g, m.widths[size]) for g, m in zip(drawn[size], masters)])


def _glyph(recording: RecordingPen, transform: tuple[float, ...]):
    pen = TTGlyphPen(None)
    recording.replay(TransformPen(pen, transform))
    return pen.glyph(dropImpliedOnCurves=False)


def rename(font: TTFont, suffix: str) -> None:
    """另立家族名，可與原版同時安裝。"""
    name = font["name"]
    for lang in (0x409, 0x404):
        old = str(name.getName(1, 3, 1, lang))
        for rec in [r for r in name.names if r.langID == lang and r.nameID in (1, 3, 4, 6, 25)]:
            text = rec.toUnicode().replace(old, f"{old} {suffix}")
            rec.string = text.replace(old.replace(" ", "") + "-", f"{old.replace(' ', '')}{suffix}-") \
                if rec.nameID in (3, 6) else text
            if rec.nameID == 25:
                rec.string = old.replace(" ", "") + suffix


def make(source: Path, cover: str, suffix: str, out_dir: Path, ttf: bool = False) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9]{1,20}", suffix):
        raise SystemExit("--name 只能用英文字母與數字，最多 20 個。")
    draw = from_character(cover) if len(cover) == 1 else from_svg(Path(cover))
    font = TTFont(source)
    replace_covers(font, draw)
    rename(font, suffix)
    if ttf:
        font.flavor = None
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{source.stem}-{suffix}{'.ttf' if ttf else source.suffix}"
    font.save(out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="把墨條換成自訂圖形")
    ap.add_argument("cover", help="SVG 檔，或字型內的一個字")
    ap.add_argument("--name", help="接在字型名稱後面，英文字母與數字；預設取 SVG 檔名")
    ap.add_argument("--font", type=Path, default=VF, help="要修改的字型，預設為可變字型")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "custom")
    args = ap.parse_args()
    default = "Custom" if len(args.cover) == 1 else re.sub(r"[^A-Za-z0-9]", "", Path(args.cover).stem).capitalize()
    made = make(args.font, args.cover, args.name or default or "Custom", args.out)
    print(f"{made}（{made.stat().st_size / 1e6:.1f} MB）")
