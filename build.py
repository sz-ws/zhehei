"""宙黑體 Zev Hei TC → 遮黑體。用法：python build.py <ZevHeiTC-N-VF.ttf>"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from io import StringIO
from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeatures
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot
from fontTools.varLib import instancer

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
import data_names  # noqa: E402
import data_tw  # noqa: E402
from rules import RuleBuilder  # noqa: E402
from shapes import MaskShapes  # noqa: E402
from variable import add_mask_axis, name_axes, switch_rules_by_axis, vary_shapes  # noqa: E402

FAMILY_EN, FAMILY_ZH, VERSION = "Zhehei Sans TW", "遮黑體", "1.200"
# 風格組 → (英文名, 中文名)；桌面版另各出一個字型家族，供沒有風格組選單的軟體使用
STYLES = {"ss01": ("Circle", "圈號"), "ss02": ("Alias", "化名"), "ss03": ("Tile", "字塊"), "ss04": ("Slim", "細條")}
WEIGHTS = {"Regular": 400, "Bold": 700}
VF = "VF"

FEATURES = ["ccmp", "liga", "calt", "kern", "mark", "mkmk", "vert", "vrt2", "vkrn"]
COPYRIGHT = ("Copyright 2026 Tamcy (https://github.com/chiron-fonts/zev-hei-tc). "
             "Copyright 2014-2025 Adobe (http://www.adobe.com/), with Reserved Font Name 'Source'. "
             "Copyright 2022 The Mona Sans Project Authors (https://github.com/github/mona-sans), "
             "with Reserved Font Name 'Mona'.")


def full_charset() -> set[int]:
    """Big5 全部與 Unicode 基本漢字全區：缺字會換成備用字型，使跨字規則中斷。"""
    return lite_charset() | set(range(0x4E00, 0xA000)) | set(range(0x2500, 0x2600)) | set(range(0xFF00, 0xFFF0))


def lite_charset() -> set[int]:
    """Big5 常用字 5,401 字 + 詞表用字 + 拉丁、標點、注音。"""
    chars: set[int] = set()
    for hi in range(0xA1, 0xC7):
        for lo in [*range(0x40, 0x7F), *range(0xA1, 0xFF)]:
            if hi == 0xC6 and lo > 0x7E:
                continue
            try:
                chars.add(ord(bytes([hi, lo]).decode("big5")))
            except (UnicodeDecodeError, TypeError):
                continue
    words = (data_tw.SURNAMES + data_tw.GIVEN + data_tw.GIVEN_NAMES + data_tw.STOP
             + "".join(data_tw.TITLES + data_tw.NAME_LABELS + data_tw.DIGIT_LABELS + data_tw.COMPOUND_SURNAMES)
             + "".join(data_tw.CARD_LABELS + data_tw.CARD_LABELS_COLON + data_tw.EXPIRY_LABELS + data_tw.CVV_LABELS)
             + "".join(chars for level in data_names.THREE_LEVELS[1:] for k, chars in level.items() if k > 1)
             + "堃喆昇峯犇淼焱鑫麤槿煊燊珺玥瑨暐瑒祤翃頵")
    chars |= {ord(c) for c in words if not c.isspace()}
    chars |= set(range(0x20, 0x17F)) | set(range(0x2010, 0x2028)) | set(range(0x3000, 0x3130)) | {0xA0, 0x25CB}
    return chars


def subset(font: TTFont, unicodes: set[int]) -> None:
    opts = Options()
    opts.layout_features = FEATURES
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.glyph_names = True
    opts.notdef_outline = True
    s = Subsetter(opts)
    s.populate(unicodes=unicodes)
    s.subset(font)


def add_glyphs(font: TTFont, temps: list[str]) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    empty = TTGlyphPen(None).glyph()
    new = MaskShapes(font.getBestCmap(), font.getGlyphSet()).all() | {t: (empty, 0) for t in temps}
    font.setGlyphOrder(font.getGlyphOrder() + list(new))
    for name, (glyph, width) in new.items():
        if glyph.numberOfContours:
            glyph.recalcBounds(glyf)
        glyf.glyphs[name] = glyph
        hmtx[name] = (width, getattr(glyph, "xMin", 0) or 0)
        if "vmtx" in font:
            font["vmtx"][name] = (1000, 0)
        if "gvar" in font:
            font["gvar"].variations[name] = []
    glyf.glyphOrder = font.getGlyphOrder()
    glyf._reverseGlyphOrder = {}


def shift_lookups(gsub: ot.GSUB, offset: int) -> None:
    def walk(obj):
        if isinstance(obj, list):
            for o in obj:
                walk(o)
        elif isinstance(obj, ot.SubstLookupRecord):
            obj.LookupListIndex += offset
        elif hasattr(obj, "__dict__"):
            for v in list(vars(obj).values()):
                if isinstance(v, (list, ot.BaseTable)) or hasattr(v, "__dict__"):
                    walk(v)

    for lookup in gsub.LookupList.Lookup:
        for st in lookup.SubTable:
            st.ensureDecompiled(recurse=True) if hasattr(st, "ensureDecompiled") else None
            walk(st)
    for rec in gsub.FeatureList.FeatureRecord:
        rec.Feature.LookupListIndex = [i + offset for i in rec.Feature.LookupListIndex]


def merge_gsub(font: TTFont, fea: str) -> int:
    """先跑遮蔽規則，再跑 底字原有規則（vert、locl、ccmp…）。"""
    original = font["GSUB"].table
    original.ensureDecompiled(recurse=True) if hasattr(original, "ensureDecompiled") else None
    addOpenTypeFeatures(font, StringIO(fea), tables=["GSUB"])
    ours = font["GSUB"].table
    offset = len(ours.LookupList.Lookup)
    shift_lookups(original, offset)
    original.LookupList.Lookup = ours.LookupList.Lookup + original.LookupList.Lookup
    original.LookupList.LookupCount = len(original.LookupList.Lookup)

    records = original.FeatureList.FeatureRecord
    first_new = len(records)
    records.extend(ours.FeatureList.FeatureRecord)
    added = list(range(first_new, len(records)))
    order = sorted(range(len(records)), key=lambda i: (records[i].FeatureTag, i))
    remap = {old: new for new, old in enumerate(order)}
    original.FeatureList.FeatureRecord = [records[i] for i in order]
    original.FeatureList.FeatureCount = len(order)
    for script in original.ScriptList.ScriptRecord:
        systems = [script.Script.DefaultLangSys, *(r.LangSys for r in script.Script.LangSysRecord)]
        for ls in filter(None, systems):
            ls.FeatureIndex = sorted(remap[i] for i in [*ls.FeatureIndex, *added])
            ls.FeatureCount = len(ls.FeatureIndex)
    font["GSUB"].table = original
    return offset


def name_stylistic_sets(font: TTFont) -> None:
    """讓 Figma、Adobe 等軟體的風格組選單顯示樣式名稱。"""
    name = font["name"]
    for offset, (tag, (en, zh)) in enumerate(STYLES.items()):
        name_id = 256 + offset
        name.setName(en, name_id, 3, 1, 0x409)
        name.setName(zh, name_id, 3, 1, 0x404)
        for rec in font["GSUB"].table.FeatureList.FeatureRecord:
            if rec.FeatureTag == tag:
                params = ot.FeatureParamsStylisticSet()
                params.Version, params.UINameID = 0, name_id
                rec.Feature.FeatureParams = params


def make_variant(main: Path, style: str, tag: str) -> Path:
    """由完整版產生單一樣式的家族：把該樣式的規則併入預設執行的 rlig。"""
    font = TTFont(main)
    features = font["GSUB"].table.FeatureList.FeatureRecord
    chosen = next(r.Feature.LookupListIndex for r in features if r.FeatureTag == tag)
    for rec in features:
        if rec.FeatureTag == "rlig":
            rec.Feature.LookupListIndex = sorted({*rec.Feature.LookupListIndex, *chosen})
            rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)
        elif rec.FeatureTag in STYLES:   # 樣式已固定，風格組不再作用
            rec.Feature.FeatureParams = None
            rec.Feature.LookupListIndex, rec.Feature.LookupCount = [], 0
    rename(font, style, lite=False, variant=STYLES[tag])
    out = ROOT / "dist" / "desktop" / f"ZheheiSansTW{STYLES[tag][0]}-{style}.ttf"
    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(out)
    return out


def rename(font: TTFont, style: str, lite: bool, variant: tuple[str, str] | None = None) -> None:
    family_en = f"{FAMILY_EN} {variant[0]}" if variant else FAMILY_EN
    family_zh = f"{FAMILY_ZH} {variant[1]}" if variant else FAMILY_ZH
    name = font["name"]
    keep = {13, 14}
    name.names = [n for n in name.names if n.nameID in keep]
    ps = f"{family_en.replace(' ', '')}-{style}"
    zh_style = {"Regular": "標準", "Bold": "粗體"}[style]
    fields = {0: COPYRIGHT, 1: family_en, 2: style, 3: f"{VERSION};{ps};{'lite' if lite else 'full'}",
              4: f"{family_en} {style}", 5: f"Version {VERSION}", 6: ps,
              10: "Visual PII redaction for Taiwan. Based on Zev Hei TC. Text data is not altered."}
    for nid, value in fields.items():
        name.setName(value, nid, 3, 1, 0x409)
    for nid, value in {1: family_zh, 2: zh_style, 4: f"{family_zh} {zh_style}"}.items():
        name.setName(value, nid, 3, 1, 0x404)
    os2, head = font["OS/2"], font["head"]
    bold = style == "Bold"
    head.fontRevision = float(VERSION)
    os2.usWeightClass = WEIGHTS[style]
    os2.fsSelection = (os2.fsSelection & ~0b1100001) | (0b100000 if bold else 0b1000000)
    head.macStyle = 1 if bold else 0
    if "STAT" in font:
        del font["STAT"]


def bake_taiwan_forms(font: TTFont) -> int:
    """宙黑體預設為香港字形；把 locl/ZHT 的對應寫進 cmap，不需 lang 屬性即為台灣字形。"""
    gsub = font["GSUB"].table
    mapping: dict[str, str] = {}
    for script in gsub.ScriptList.ScriptRecord:
        if script.ScriptTag != "hani":
            continue
        for rec in script.Script.LangSysRecord:
            if rec.LangSysTag != "ZHT ":
                continue
            for index in rec.LangSys.FeatureIndex:
                feature = gsub.FeatureList.FeatureRecord[index]
                if feature.FeatureTag != "locl":
                    continue
                for li in feature.Feature.LookupListIndex:
                    for st in gsub.LookupList.Lookup[li].SubTable:
                        mapping.update(getattr(getattr(st, "ExtSubTable", st), "mapping", {}))
    changed = 0
    for table in font["cmap"].tables:
        if table.format == 14:
            continue
        for code, name in list(table.cmap.items()):
            if name in mapping:
                table.cmap[code] = mapping[name]
                changed += 1
    return changed


def base_font(source: Path, style: str, lite: bool) -> TTFont:
    """子集化與字重實體化較慢，結果快取在 .cache/。"""
    charset = lite_charset() if lite else full_charset()
    key = hashlib.sha256(repr((source.stat().st_size, sorted(charset))).encode()).hexdigest()[:10]
    cached = ROOT / ".cache" / f"base-{style}-{'lite' if lite else 'full'}-{key}.ttf"
    if not cached.exists():
        cached.parent.mkdir(exist_ok=True)
        font = TTFont(source)
        bake_taiwan_forms(font)
        subset(font, charset)
        if style == VF:      # 保留所有軸，只把預設字重由 200 移到 400
            pinned = {"wght": (200, 400, 900)}
        else:
            pinned = {"wght": WEIGHTS[style], "wdth": 100, "IDSP": 0}
        instancer.instantiateVariableFont(font, pinned).save(cached)
    return TTFont(cached)


def save(font: TTFont, path: Path, named: str) -> Path:
    """正式檔不含字符名稱；另存一份含名稱的供測試。"""
    path.parent.mkdir(exist_ok=True)
    font["post"].formatType = 2.0
    font["post"].extraNames, font["post"].mapping = [], {}
    font.save(ROOT / ".cache" / f"{named}.ttf")
    font["post"].formatType = 3.0
    font.save(path)
    return path


def save_woff2(ttf: Path) -> float:
    web = TTFont(ttf)
    web.flavor = "woff2"
    web.save(ttf.with_suffix(".woff2"))
    return ttf.with_suffix(".woff2").stat().st_size / 1e6


def build_variable(source: Path) -> str:
    font = base_font(source, VF, lite=False)
    fea, _, _, temps = RuleBuilder(font.getBestCmap()).build()
    add_glyphs(font, temps)
    merge_gsub(font, fea)
    rename(font, "Regular", lite=False, variant=(VF, VF))
    name_stylistic_sets(font)
    vary_shapes(font)
    add_mask_axis(font)
    switch_rules_by_axis(font)
    name_axes(font)
    ttf = save(font, ROOT / "dist" / "ZheheiSansTW-VF.ttf", "named-VF")
    return f"{ttf.name}: {ttf.stat().st_size / 1e6:.1f} MB"   # 壓成 woff2 仍近 20 MB，不供網頁使用


def build(source: Path, style: str, lite: bool) -> str:
    font = base_font(source, style, lite)
    fea, _, _, temps = RuleBuilder(font.getBestCmap()).build()
    add_glyphs(font, temps)
    count = merge_gsub(font, fea)
    rename(font, style, lite)
    name_stylistic_sets(font)
    out = ROOT / "dist" / f"ZheheiSansTW{'' if lite else 'Full'}-{style}"
    ttf = save(font, out.with_suffix(".ttf"), f"named-{style}{'' if lite else '-Full'}")
    gsub_kb = TTFont(ttf).reader.tables["GSUB"].length / 1024
    line = f"{ttf.name}: {count} lookups, {ttf.stat().st_size / 1e6:.2f} MB, GSUB {gsub_kb:.0f} KB"
    line += f", woff2 {save_woff2(ttf):.2f} MB"
    if not lite:
        made = [make_variant(ttf, style, tag).name for tag in STYLES]
        shutil.copy(ttf, ROOT / "dist" / "desktop" / f"ZheheiSansTW-{style}.ttf")   # 墨條，與其他樣式放在一起供安裝
        shutil.copy(ROOT / "dist" / "OFL.txt", ROOT / "dist" / "desktop" / "OFL.txt")
        line += f"\n  桌面樣式：{', '.join(made)}"
    return line


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--only", choices=["variable", "static"], help="只建其中一種；預設兩種都建")
    args = ap.parse_args()
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = [] if args.only == "static" else [pool.submit(build_variable, args.source)]
        if args.only != "variable":
            jobs += [pool.submit(build, args.source, st, lite) for st in WEIGHTS for lite in (True, False)]
        for job in jobs:
            print(job.result(), flush=True)
