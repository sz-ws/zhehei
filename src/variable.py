"""可變版：遮蔽圖形隨字重、字寬、字距變化，另加 MASK 軸切換樣式。"""
from __future__ import annotations

from itertools import product

from fontTools.otlLib.builder import buildStatTable
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._f_v_a_r import Axis, NamedInstance
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.hvar import add_HVAR, add_VVAR
from fontTools.varLib.models import VariationModel

from shapes import MaskShapes

# MASK 軸的值 → (風格組, 英文, 中文)
MASKS = [(None, "Bar", "墨條"), ("ss03", "Tile", "字塊"), ("ss04", "Slim", "細條"),
         ("ss01", "Circle", "圈號"), ("ss02", "Alias", "化名")]
WEIGHT_NAMES = {200: ("ExtraLight", "特細"), 300: ("Light", "細"), 400: ("Regular", "標準"), 500: ("Medium", "中"),
                600: ("SemiBold", "中粗"), 700: ("Bold", "粗"), 900: ("Heavy", "特粗")}


def _names(font: TTFont, en: str, zh: str) -> int:
    name = font["name"]
    name_id = name._findUnusedNameID()
    name.setName(en, name_id, 3, 1, 0x409)
    name.setName(zh, name_id, 3, 1, 0x404)
    return name_id


def shape_masters() -> tuple[list[dict[str, float]], VariationModel]:
    """圖形的主版：字重 × 字寬的九個端點，加上最寬字距。"""
    locations = [{t: v for t, v in (("wght", w), ("wdth", d)) if v} for w, d in product((0, -1, 1), (0, -1, 1))]
    locations.append({"IDSP": 1})
    return locations, VariationModel(locations, axisOrder=["wght", "wdth", "IDSP"])


def set_deltas(font: TTFont, name: str, model: VariationModel, masters: list[tuple[object, int]]) -> None:
    """把各主版（外形, 字寬）的差值寫進 gvar。"""
    coords = []
    for glyph, width in masters:
        points = [tuple(p) for p in glyph.getCoordinates(font["glyf"])[0]]
        coords.append(GlyphCoordinates([*points, (0, 0), (width, 0), (0, 0), (0, 0)]))
    if len({len(c) for c in coords}) != 1:
        raise ValueError(f"{name}：各主版節點數不同")
    deltas = model.getDeltas(coords)
    font["gvar"].variations[name] = [
        TupleVariation(support, [tuple(map(round, p)) for p in delta])
        for support, delta in zip(model.supports[1:], deltas[1:])
        if any(any(map(round, p)) for p in delta)
    ]


def vary_shapes(font: TTFont) -> None:
    """在各主版重量一次尺寸，把差值寫進 gvar。"""
    cmap = font.getBestCmap()
    locations, model = shape_masters()
    masters = [MaskShapes(cmap, font.getGlyphSet(location=loc, normalized=True)).all() for loc in locations]
    for name in masters[0]:
        set_deltas(font, name, model, [m[name] for m in masters])


def add_mask_axis(font: TTFont) -> None:
    fvar = font["fvar"]
    axis = Axis()
    axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue = "MASK", 0, 0, len(MASKS) - 1
    axis.axisNameID = _names(font, "Mask", "遮蔽樣式")
    fvar.axes.append(axis)
    font["avar"].segments["MASK"] = {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0}
    for tag in ("GDEF", "BASE"):   # 變化資料的軸數須與 fvar 一致
        store = getattr(font[tag].table, "VarStore", None) if tag in font else None
        if store:
            regions = store.VarRegionList
            regions.RegionAxisCount = len(fvar.axes)
            for region in regions.Region:
                extra = ot.VarRegionAxis()
                extra.StartCoord = extra.PeakCoord = extra.EndCoord = 0
                region.VarRegionAxis.append(extra)
    for tag, rebuild in (("HVAR", add_HVAR), ("VVAR", add_VVAR)):
        if tag in font:
            del font[tag]
            rebuild(font)


def switch_rules_by_axis(font: TTFont) -> None:
    """FeatureVariations：MASK 落在哪一格，rlig 就多跑哪一組樣式規則。"""
    gsub = font["GSUB"].table
    records = gsub.FeatureList.FeatureRecord
    base = {i: r.Feature for i, r in enumerate(records) if r.FeatureTag == "rlig"}
    by_tag = {r.FeatureTag: r.Feature.LookupListIndex for r in records}
    axis_index = [a.axisTag for a in font["fvar"].axes].index("MASK")
    top = len(MASKS) - 1
    out = ot.FeatureVariations()
    out.Version, out.FeatureVariationRecord = 0x00010000, []
    for value, (tag, *_rest) in enumerate(MASKS):
        if tag is None:
            continue
        cond = ot.ConditionTable()
        cond.Format, cond.AxisIndex = 1, axis_index
        cond.FilterRangeMinValue = (value - 0.5) / top
        cond.FilterRangeMaxValue = min(1.0, (value + 0.5) / top - 1 / 16384)
        rec = ot.FeatureVariationRecord()
        rec.ConditionSet = ot.ConditionSet()
        rec.ConditionSet.ConditionTable, rec.ConditionSet.ConditionCount = [cond], 1
        subst = ot.FeatureTableSubstitution()
        subst.Version, subst.SubstitutionRecord = 0x00010000, []
        for index, feature in base.items():
            alt = ot.Feature()
            alt.FeatureParams = None
            alt.LookupListIndex = sorted({*feature.LookupListIndex, *by_tag[tag]})
            alt.LookupCount = len(alt.LookupListIndex)
            sr = ot.FeatureTableSubstitutionRecord()
            sr.FeatureIndex, sr.Feature = index, alt
            subst.SubstitutionRecord.append(sr)
        subst.SubstitutionCount = len(subst.SubstitutionRecord)
        rec.FeatureTableSubstitution = subst
        out.FeatureVariationRecord.append(rec)
    out.FeatureVariationCount = len(out.FeatureVariationRecord)
    gsub.FeatureVariations, gsub.Version = out, 0x00010001


def name_family(font: TTFont) -> None:
    """具名樣式會接在全名與 PostScript 前綴之後，兩者不可含字重。"""
    name = font["name"]
    for lang in (0x409, 0x404):
        name.setName(str(name.getName(1, 3, 1, lang)), 4, 3, 1, lang)
    name.setName(str(name.getName(1, 3, 1, 0x409)).replace(" ", ""), 25, 3, 1, 0x409)


def name_axes(font: TTFont) -> None:
    """具名樣式（字型選單可直接挑）與 STAT。"""
    name_family(font)
    fvar = font["fvar"]
    for axis, (en, zh) in zip(fvar.axes, (("Weight", "字重"), ("Width", "字寬"), ("Spacing", "漢字字距"))):
        axis.axisNameID = _names(font, en, zh)
    fvar.instances = []
    for value, (_, en, zh) in enumerate(MASKS):
        for weight, (w_en, w_zh) in WEIGHT_NAMES.items():
            inst = NamedInstance()
            inst.coordinates = {"wght": weight, "wdth": 100, "IDSP": 0, "MASK": value}
            inst.subfamilyNameID = _names(font, f"{en} {w_en}" if value else w_en, f"{zh} {w_zh}" if value else w_zh)
            fvar.instances.append(inst)
    both = lambda en, zh: {"en": en, "zh-TW": zh}  # noqa: E731
    elide = {"flags": 0x2}
    buildStatTable(font, [
        {"tag": "MASK", "name": both("Mask", "遮蔽樣式"), "ordering": 0, "values": [
            {"value": v, "name": both(en, zh), **(elide if v == 0 else {})} for v, (_, en, zh) in enumerate(MASKS)]},
        {"tag": "wdth", "name": both("Width", "字寬"), "ordering": 1, "values": [
            {"value": 75, "name": both("Condensed", "窄")}, {"value": 100, "name": both("Normal", "標準寬"), **elide},
            {"value": 125, "name": both("Expanded", "寬")}]},
        {"tag": "IDSP", "name": both("Spacing", "漢字字距"), "ordering": 2, "values": [
            {"value": 0, "name": both("Default", "預設字距"), **elide}]},
        {"tag": "wght", "name": both("Weight", "字重"), "ordering": 3, "values": [
            {"value": w, "name": both(en, zh), **(elide if w == 400 else {})} for w, (en, zh) in WEIGHT_NAMES.items()]},
    ], elidedFallbackName=both("Regular", "標準"), macNames=False)
