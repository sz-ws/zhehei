"""自訂打碼圖形：只換外形，規則與字寬不變。"""
import sys
from pathlib import Path

import pytest
import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from cover import cover_glyphs, make, mask_glyphs  # noqa: E402

STATIC = ROOT / "dist" / "ZheheiSansTW-Regular.woff2"
VF = ROOT / "dist" / "ZheheiSansTW-VF.ttf"
PAW = ROOT / "covers" / "paw.svg"
SAMPLES = ["姓名：陳怡君", "姓名：王明", "手機：0912-345-678", "A123456789", "請高雄市政府回覆", "A123456788"]


def shape(path, text, axes=None):
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
    if axes:
        font.set_variations(axes)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.direction, buf.script, buf.language = "ltr", "Hani", "zh-TW"
    hb.shape(font, buf, {})
    return font, [(i.codepoint, p.x_advance) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    out = tmp_path_factory.mktemp("plain") / "plain.ttf"
    font = TTFont(STATIC)
    font.flavor = None
    font.save(out)
    return out


@pytest.fixture(scope="module")
def paw(tmp_path_factory):
    return make(STATIC, str(PAW), "Paw", tmp_path_factory.mktemp("paw"), ttf=True)


@pytest.fixture(scope="module")
def meow(tmp_path_factory):
    return make(VF, "喵", "Meow", tmp_path_factory.mktemp("meow"))


@pytest.mark.parametrize("text", SAMPLES)
def test_rules_and_widths_stay_the_same(plain, paw, text):
    assert shape(plain, text)[1] == shape(paw, text)[1]


def test_covers_are_the_eight_bar_glyphs(plain):
    assert set(cover_glyphs(TTFont(plain))) == {f"bar.{s}.{f}" for s in "hd" for f in ("isol", "init", "medi", "fina")}


def test_only_the_cover_glyphs_change(plain, paw):
    a, b = TTFont(plain), TTFont(paw)
    covers = set(cover_glyphs(a).values())
    order = a.getGlyphOrder()
    for index, name in enumerate(order):
        same = a["glyf"][name] == b["glyf"][b.getGlyphOrder()[index]]
        assert same != (name in covers), name


def test_svg_stays_inside_its_character_cell(paw):
    for text in ("姓名：陳怡君", "手機：0912-345-678"):
        font, glyphs = shape(paw, text)
        covers = {TTFont(paw).getGlyphID(n) for n in cover_glyphs(TTFont(paw)).values()}
        used = [(g, w) for g, w in glyphs if g in covers]
        assert used
        for gid, width in used:
            e = font.get_glyph_extents(gid)
            assert e.x_bearing >= 0 and e.x_bearing + e.width <= width
            assert e.width > 0 and e.height < 0


@pytest.mark.parametrize("wdth", [75, 125])
def test_character_cover_follows_the_axes(meow, wdth):
    """「喵」蓋住的字，外框與正常輸入的「喵」相同，並隨字重、字寬變化。"""
    for wght in (200, 900):
        axes = {"wght": wght, "wdth": wdth}
        font, masked = shape(meow, "姓名：陳怡君", axes)
        _, typed = shape(meow, "喵", axes)
        a, b = (font.get_glyph_extents(g) for g in (masked[-1][0], typed[0][0]))
        assert masked[-1][0] != typed[0][0]
        assert (a.width, a.height) == pytest.approx((b.width, b.height), abs=8)


@pytest.mark.parametrize("svg", ["paw", "scribble"])
def test_svg_cover_works_in_the_variable_font(tmp_path, svg):
    out = make(VF, str(ROOT / "covers" / f"{svg}.svg"), "Svg", tmp_path)
    for axes in ({}, {"wght": 900, "wdth": 75}, {"wght": 200, "wdth": 125}, {"IDSP": 300}):
        for text in ("姓名：陳怡君", "手機：0912-345-678"):
            font, glyphs = shape(out, text, axes)
            gid, width = glyphs[-1]
            e = font.get_glyph_extents(gid)
            assert e.width > 0 and e.x_bearing >= 0 and e.x_bearing + e.width <= width


def test_custom_family_can_be_installed_next_to_the_original(meow):
    name = TTFont(meow, lazy=True)["name"]
    assert name.getDebugName(1).endswith("Meow") and name.getDebugName(6).isascii()
    assert "Meow" in name.getDebugName(4)


def test_unusable_covers_are_refused(tmp_path):
    stroke = tmp_path / "line.svg"
    stroke.write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    with pytest.raises(SystemExit, match="外框"):
        make(STATIC, str(stroke), "X", tmp_path)
    with pytest.raises(SystemExit, match="找不到"):
        make(STATIC, "missing.svg", "X", tmp_path)
    with pytest.raises(SystemExit, match="沒有"):
        make(STATIC, "😀", "X", tmp_path)
    broken = tmp_path / "broken.svg"
    broken.write_text("<svg")
    with pytest.raises(SystemExit, match="無法讀取"):
        make(STATIC, str(broken), "X", tmp_path)


def test_a_font_from_another_build_is_refused(plain, tmp_path):
    font = TTFont(plain)
    font["glyf"][mask_glyphs(font)["tile.h"]] = font["glyf"][font.getBestCmap()[ord("一")]]
    font.save(tmp_path / "other.ttf")
    with pytest.raises(SystemExit, match="不是"):
        make(tmp_path / "other.ttf", str(PAW), "X", tmp_path)
