"""以 HarfBuzz 塑形，並模擬瀏覽器依文字系統切段的行為。"""
from __future__ import annotations

import os
import unicodedata
from functools import lru_cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont

ROOT = Path(__file__).parent.parent
NAMED = ROOT / ".cache" / f"named-{os.environ.get('ZH_FONT', 'Regular')}.ttf"


def script_of(ch: str) -> str | None:
    if "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf":
        return "Hani"
    if ch.isalpha() and "LATIN" in unicodedata.name(ch, ""):
        return "Latn"
    return None


def runs(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    current, buf = None, ""
    for ch in text:
        s = script_of(ch)
        if s and current and s != current:
            out.append((current, buf))
            buf = ""
        current = s or current
        buf += ch
    return out + [(current or "Zyyy", buf)]


@lru_cache(maxsize=1)
def _font():
    tt = TTFont(NAMED)
    names = tt.getGlyphOrder()
    rev = {}
    # 康熙部首與一般漢字共用字符，反查時以一般漢字優先
    for code, n in sorted(tt.getBestCmap().items(), key=lambda kv: (0x2E80 <= kv[0] <= 0x2FDF, kv[0])):
        rev.setdefault(n, chr(code))
    # 底字的連字（如 tt）以組成字母表示
    for lookup in tt["GSUB"].table.LookupList.Lookup:
        for st in lookup.SubTable:
            for first, ligs in getattr(getattr(st, "ExtSubTable", st), "ligatures", {}).items():
                for lig in ligs:
                    parts = [first, *lig.Component]
                    if all(p in rev for p in parts):
                        rev.setdefault(lig.LigGlyph, "".join(rev[p] for p in parts))
    face = hb.Face(hb.Blob.from_file_path(str(NAMED)))
    return hb.Font(face), names, rev


def shape(text: str, style: str | None = None, reveal: bool = False) -> str:
    """回傳畫面上看得到的內容；遮蔽字符以 █ 表示，未還原的暫存字符以 � 表示。"""
    font, names, rev = _font()
    feats: dict[str, bool] = {}
    if style:
        feats[style] = True
    if reveal:
        feats["rlig"] = False
    out = []
    for script, chunk in runs(text):
        buf = hb.Buffer()
        buf.add_str(chunk)
        buf.direction, buf.script, buf.language = "ltr", script, "zh-TW"
        hb.shape(font, buf, feats)
        for info in buf.glyph_infos:
            n = names[info.codepoint]
            if n.startswith(("bar.", "slim.", "tile.")):
                out.append("█")
            elif n.startswith("sty."):
                out.append("○" if n == "sty.circle" else "*")
            elif n.startswith("hide."):      # 手動標記的符號，不顯示
                continue
            elif n.startswith(("tmp.", "blk.")):
                out.append("�")
            elif n in rev:
                out.append(rev[n])
            else:
                out.append("?")
    return "".join(out)
