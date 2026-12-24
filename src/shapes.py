"""遮蔽圖形。尺寸全部量自底字，靜態版量一次，可變版在每個主版各量一次。"""
from __future__ import annotations

import math

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from rules import BARS, BLOCKS, HAN_BLOCKS

OVERLAP = 14          # 相連處重疊，避免接縫
CORNER = 28           # 宙黑體筆畫為平切端點，僅略收尖角
SLIM_HEIGHT = 0.3     # 細條高度佔大寫字高的比例


def rounded(x0: int, y0: int, x1: int, y1: int, left: int, right: int):
    """圓角矩形；left、right 為左右兩側的圓角半徑，0 表示直角。"""
    pen = TTGlyphPen(None)
    pen.moveTo((x0 + left, y1))
    pen.lineTo((x1 - right, y1))
    if right:
        pen.qCurveTo((x1, y1), (x1, y1 - right))
        pen.lineTo((x1, y0 + right))
        pen.qCurveTo((x1, y0), (x1 - right, y0))
    else:
        pen.lineTo((x1, y0))
    pen.lineTo((x0 + left, y0))
    if left:
        pen.qCurveTo((x0, y0), (x0, y0 + left))
        pen.lineTo((x0, y1 - left))
        pen.qCurveTo((x0, y1), (x0 + left, y1))
    else:
        pen.lineTo((x0, y1))
    pen.closePath()
    return pen.glyph()


class MaskShapes:
    def __init__(self, cmap: dict[int, str], glyph_set):
        self.cmap, self.glyph_set = cmap, glyph_set
        cap, frame, zero, stroke = (self._bounds(c) for c in "H國0一")
        self.cap = round(cap[3])
        self.stroke = round(stroke[3] - stroke[1])
        han = round(glyph_set[cmap[ord("國")]].width)
        self.frame = (round(frame[0]), round(frame[1]), round(han - frame[2]), round(frame[3]))
        # 數字不等寬，遮蔽取平均寬，避免以寬度推得內容
        self.half = round(sum(glyph_set[cmap[ord(d)]].width for d in "0123456789") / 10)
        self.widths = {"h": han, "d": self.half}
        self.bearing = {"h": min(self.frame[0], self.frame[2]), "d": round(zero[0])}

    def _bounds(self, ch: str):
        pen = BoundsPen(self.glyph_set)
        self.glyph_set[self.cmap[ord(ch)]].draw(pen)
        return pen.bounds

    def bar(self, name: str):
        kind, size, form = name.split(".")
        width, side = self.widths[size], self.bearing[size]
        height = self.cap if kind == "bar" else round(self.cap * SLIM_HEIGHT)
        y0 = (self.cap - height) // 2
        starts, ends = form in ("isol", "init"), form in ("isol", "fina")
        return rounded(side if starts else -OVERLAP, y0, width - side if ends else width + OVERLAP, y0 + height,
                       CORNER if starts else 0, CORNER if ends else 0), width

    def tile(self, size: str):
        width = self.widths[size]
        if size == "h":
            left, y0, right, y1 = self.frame
        else:
            left = right = self.bearing["d"]
            y0, y1 = 0, self.cap
        return rounded(left, y0, width - right, y1, CORNER, CORNER), width

    def ring(self):
        """圈號：直徑同漢字外框，線條同「一」的筆畫粗細。"""
        x0, y0, right, y1 = self.frame
        width = self.widths["h"]
        cx, cy = (x0 + width - right) / 2, (y0 + y1) / 2
        outer = min(width - right - x0, y1 - y0) / 2
        pen = TTGlyphPen(None)
        for radius, turn in ((outer, -1), (outer - self.stroke, 1)):
            step = turn * math.pi / 8          # 八段二次曲線；控制點在半角處
            ctrl = radius / math.cos(math.pi / 8)
            pen.moveTo((round(cx + radius), round(cy)))
            for k in range(8):
                a, b = (2 * k + 1) * step, (2 * k + 2) * step
                pen.qCurveTo((round(cx + ctrl * math.cos(a)), round(cy + ctrl * math.sin(a))),
                             (round(cx + radius * math.cos(b)), round(cy + radius * math.sin(b))))
            pen.closePath()
        return pen.glyph(dropImpliedOnCurves=False), width

    def star(self):
        x0, y0, x1, y1 = self._bounds("*")
        pen = TTGlyphPen(None)
        shift = (1, 0, 0, 1, round((self.half - x0 - x1) / 2), round((self.cap - y0 - y1) / 2))
        self.glyph_set[self.cmap[ord("*")]].draw(TransformPen(pen, shift))
        return pen.glyph(dropImpliedOnCurves=False), self.half

    def all(self) -> dict[str, tuple[object, int]]:
        """字符名 → (外形, 字寬)。blk.* 只在流程中途出現，正常不會顯示。"""
        out = {}
        for b in BLOCKS:
            width = self.widths["h" if b in HAN_BLOCKS else "d"]
            out[b] = (rounded(0, 0, width, self.cap, 0, 0), width)
        out |= {name: self.bar(name) for name in BARS}
        out |= {f"tile.{size}": self.tile(size) for size in "hd"}
        out["sty.circle"], out["sty.star"] = self.ring(), self.star()
        return out
