"""手動標記：##文字## 強制打碼，#! 後面緊接的內容不打碼。符號須緊貼文字，全形半形皆可。"""
from __future__ import annotations

import unicodedata

HIDDEN = ["hide.mask", "hide.show", "hide.back"]      # 手動標記生效後不顯示，零寬
BACK_MIN = 6                             # !# 前面至少要有幾個英數字才算標記
LEAD_DIGITS = 4                          # ##3M## 開頭的數字最多幾碼
FORCE_RUN = 30                           # ##文字## 一次最多幾個字
DIGITS = "0123456789"


class ManualMarks:
    """RuleBuilder 的一部分；c、g、cls、lookup 等方法由 RuleBuilder 提供。"""

    def manual(self) -> None:
        self._force()
        self._unmask()

    def _force(self) -> None:
        """##文字## 強制打碼。"""
        sharp = self.c("#＃")
        edge = set(self.gs(" \u00a0\u3000#＃"))
        wide: dict[bool, list[str]] = {True: [], False: []}
        for code, n in sorted(self.cmap.items()):
            if code >= 0x20 and unicodedata.combining(chr(code)) == 0 and n not in self.gs("#＃"):
                wide[unicodedata.east_asian_width(chr(code)) in "WF"].append(n)
        wide[False] = [n for n in dict.fromkeys(wide[False]) if n not in set(wide[True])]
        self.define("INSIDE", dict.fromkeys(wide[True] + wide[False]))
        self.define("TIGHT", dict.fromkeys(n for n in wide[True] + wide[False] if n not in edge))
        self.lookup("to_force", [f"sub {self.cls(dict.fromkeys(wide[True]))} by blk.q;",
                                 f"sub {self.cls(wide[False])} by blk.k;"], run=False)
        for mark in HIDDEN:
            self.lookup(f"to_{mark.replace('.', '_')}", [f"sub {self.cls(self.gs('#＃!！'))} by {mark};"], run=False)
        hide = f"{sharp}' lookup to_hide_mask"
        rules = []
        for n in range(1, FORCE_RUN + 1):
            body = " ".join(f"@{'TIGHT' if i in (0, n - 1) else 'INSIDE'}' lookup to_force" for i in range(n))
            rules.append(f"sub {hide} {hide} {body} {hide} {hide};")
        self.lookup("manual_mask", rules)
        self._force_split(wide, edge)

    def _force_split(self, wide: dict[bool, list[str]], edge: set[str]) -> None:
        """一對 ## 被瀏覽器拆到兩段時的補救。"""
        sharp = self.c("#＃")
        hide = f"{sharp}' lookup to_hide_mask"
        # 瀏覽器在漢字與拉丁字母交界處切段：「請找##Kevin##」的前一組符號留在漢字段末，
        # 英文段只看得到後一組。英文段從頭到 ## 為止一律打碼，漢字段末的 ## 不顯示
        self.define("GLYPHS", ["@INSIDE", *self.gs("#＃"), "blk.q", "blk.k", *HIDDEN])
        self.define("HALF", wide[False])
        self.define("HALFTIGHT", [n for n in wide[False] if n not in edge])
        half = "@HALF' lookup to_force "
        letters = {self.cmap[c] for c in self.cmap if chr(c).isalpha()}
        self.define("LETTER", [n for n in wide[False] if n in letters])
        self.lookup("manual_latin", ["ignore sub @GLYPHS @LETTER';", f"ignore sub @LETTER' {sharp}' {sharp}' @SP;",
                                     f"sub @LETTER' lookup to_force {hide} {hide};"] + [
            f"sub @LETTER' lookup to_force {half * (n - 1)} @HALFTIGHT' lookup to_force {hide} {hide};"
            for n in range(1, FORCE_RUN)])
        # 數字跟著漢字段：「請找##3M##」在漢字段看到的是「請找##3」
        gap = self.c(" ，。、：；,:;（(「")
        for n in range(1, LEAD_DIGITS + 1):
            digits = " ".join(["@D' lookup to_force"] * n)
            self.lookup(f"manual_digit{n}", [f"ignore sub {sharp}' {sharp}' {' '.join(['@D' + chr(39)] * n)} @GLYPHS;",
                                             f"sub @HAN {hide} {hide} {digits};", f"sub @HAN {gap} {hide} {hide} {digits};"])
        # 反過來「OK ##小林##。」的前一組在英文段末，漢字段只看得到後一組。## 後面還有字，
        # 表示不是「請找##Kevin##」的前半，漢字段從頭到 ## 為止一律打碼
        self.define("WIDE", wide[True])
        wides = "@WIDE' lookup to_force "
        self.define("BEYOND", [n for n in dict.fromkeys(wide[True] + wide[False]) if n not in self.gs(DIGITS)])
        self.lookup("manual_han", ["ignore sub @GLYPHS @HAN';"] + [
            f"sub @HAN' lookup to_force {wides * n}"
            f"{hide} {hide} {'@D ' * d}@BEYOND;" for n in range(FORCE_RUN) for d in range(LEAD_DIGITS + 1)])
        self.lookup("manual_open", [f"ignore sub {sharp}' {sharp}' @GLYPHS;", f"sub @HAN {hide} {hide};",
                                    f"sub [@HAN @LAT] {gap} {hide} {hide};", f"sub hide.mask {hide} {hide};",
                                    f"sub hide.mask {gap} {hide} {hide};"])

    def _unmask(self) -> None:
        """#! 後面緊接的內容不打碼。"""
        sharp, bang = self.c("#＃"), self.c("!！")
        # 網址的 /#! 與程式碼的 #!/ 不是標記
        keep = [(self.g(c), self.temp("kp", c)) for c in map(chr, range(0x21, 0x7F)) if c not in "#!"]
        self.define("KEPT", [t for _, t in keep])
        self.define("PLAIN", [n for n, _ in keep])
        self.single("to_kp", keep)
        self.lookup("manual_show", [
            f"ignore sub {self.c('/')} {sharp}' {bang}';",
            f"sub {sharp}' lookup to_hide_show {bang}' lookup to_hide_show [@HAN @LAT @D {' '.join(self.gs('+(（'))}];",
        ])
        self.lookup("manual_keep", [f"sub [hide.show @KEPT] {self.cls(n for n, _ in keep)}' lookup to_kp;"])
        # 「身分證#!A123!#」：前一組留在漢字段末，英文段由 !# 往回標記。結尾用另一種寫法，
        # 否則「A123#!王小明」會誤把前面的號碼露出來
        self.lookup("manual_open_show", [
            f"ignore sub {sharp}' {bang}' @GLYPHS;",
            *(f"sub {before} {sharp}' lookup to_hide_show {bang}' lookup to_hide_show;"
              for before in ("@HAN", self.c("：:"), "@HAN @SP", f"{self.c('：:')} @SP"))])
        self.lookup("manual_back", [
            f"ignore sub {bang}' {sharp}' [@LAT @D];",
            f"sub {' '.join(['@PLAIN'] * BACK_MIN)} {bang}' lookup to_hide_back {sharp}' lookup to_hide_back;"])
        self.lookup("manual_keep_back", [f"rsub {self.cls(n for n, _ in keep)}' [hide.back @KEPT] by {self.cls(t for _, t in keep)};"])
        # 地址逐段往後標記：路 → 段 → 號 → 樓。遇標點，或「王明住中山路」的「住」這類字為止
        road = [(self.g(c), self.temp("kr", c)) for c in "路街道村里段巷弄鄰號樓"]
        self.single("to_kr", road)
        self.define("KEPTROAD", [t for _, t in road])
        stop = set(self.gs("住在於到至從往去來是的和與跟及給找約轉搬寄"))
        self.define("WALK", [*(n for n in self.han if n not in stop), "@D"])
        self.lookup("manual_road", [f"sub [hide.show @KEPTROAD] {'@WALK ' * n}{self.cls(n_ for n_, _ in road)}' lookup to_kr;"
                                    for n in range(10)])
        # 前後都加時，後一組也不顯示
        self.lookup("manual_close", [f"sub hide.show {'[@HAN @D @KEPT @KEPTROAD] ' * n}{bang}' lookup to_hide_mask {sharp}' lookup to_hide_mask;"
                                     for n in range(1, FORCE_RUN)])
