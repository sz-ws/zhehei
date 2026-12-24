"""可變版：規則、樣式軸與圖形比例。"""
import sys
from functools import lru_cache
from pathlib import Path

import pytest
import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from shaping import runs  # noqa: E402
from test_rules import MASKED, UNTOUCHED  # noqa: E402

VF = ROOT / ".cache" / "named-VF.ttf"
STATIC = ROOT / ".cache" / "named-Regular-Full.ttf"
pytestmark = pytest.mark.skipif(not VF.exists(), reason="需先建置可變版")
STYLE_TAGS = {0: None, 1: "ss03", 2: "ss04", 3: "ss01", 4: "ss02"}


@lru_cache
def load(path):
    face = hb.Face(hb.Blob.from_file_path(str(path)))
    return face, TTFont(path, lazy=True).getGlyphOrder()


def shape(path, text, axes=None, feats=None):
    face, order = load(path)
    font = hb.Font(face)
    if axes:
        font.set_variations(axes)
    out = []
    for script, chunk in runs(text):
        buf = hb.Buffer()
        buf.add_str(chunk)
        buf.direction, buf.script, buf.language = "ltr", script, "zh-TW"
        hb.shape(font, buf, feats or {})
        out += [(order[i.codepoint], p.x_advance) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]
    return out


def names(result):
    return [n for n, _ in result]


@pytest.mark.parametrize("mask", STYLE_TAGS)
@pytest.mark.parametrize("weight", [200, 400, 900])
def test_mask_axis_matches_static_styles(mask, weight):
    feats = {STYLE_TAGS[mask]: True} if STYLE_TAGS[mask] else {}
    for text in [t for t, _ in MASKED] + UNTOUCHED:
        assert names(shape(VF, text, {"MASK": mask, "wght": weight})) == names(shape(STATIC, text, None, feats)), text


def extents(axes, glyph):
    face, order = load(VF)
    font = hb.Font(face)
    font.set_variations(axes)
    e = font.get_glyph_extents(order.index(glyph))
    return e.x_bearing, e.y_bearing + e.height, e.x_bearing + e.width, e.y_bearing


@pytest.mark.parametrize("wght", [200, 330, 400, 620, 900])
@pytest.mark.parametrize("wdth", [75, 88, 100, 125])
def test_shapes_follow_the_font_across_axes(wght, wdth):
    """任一字重、字寬下，墨條仍貼齊大寫字高，字塊仍等於「國」的外框。"""
    axes = {"wght": wght, "wdth": wdth}
    cmap = TTFont(VF, lazy=True).getBestCmap()
    assert extents(axes, "bar.d.isol")[3] == pytest.approx(extents(axes, cmap[ord("H")])[3], abs=6)
    assert extents(axes, "tile.h") == pytest.approx(extents(axes, cmap[ord("國")]), abs=8)
    ring = extents(axes, "sty.circle")
    assert ring[2] - ring[0] <= extents(axes, cmap[ord("國")])[2] - extents(axes, cmap[ord("國")])[0] + 6


def test_every_masked_digit_has_the_same_width():
    for wght in (200, 400, 900):
        widths = {a for d in "0123456789" for n, a in shape(VF, f"帳號：{d}{d}{d}", {"wght": wght}) if n.startswith("bar.d")}
        assert len(widths) == 1


def test_spacing_axis_widens_mask_like_text():
    plain = dict(shape(VF, "國", {"IDSP": 200}))
    bars = [a for n, a in shape(VF, "姓名：陳怡君", {"IDSP": 200}) if n.startswith("bar.h")]
    assert bars and all(a == pytest.approx(next(iter(plain.values())), abs=1) for a in bars)
