"""把台灣個資規則編成 OpenType feature 語法。

每條規則都是 GSUB 上下文替換。暫存字符（tmp.*）是狀態機的狀態，
不輸出外形，流程結束前一律還原；遮蔽字符（blk.*）才是最終輸出。
"""
from __future__ import annotations

from itertools import product

import data_tw as tw

DIGITS = "0123456789"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ID_LETTER_VALUE = dict(zip("ABCDEFGHJKLMNPQRSTUVXYWZIO", range(10, 36)))
ID_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 1, 1)
PARITY = "AB"

BLOCKS = (
    ["blk.d", "blk.l", "blk.a"]                       # 數字：一般／標籤後／門牌
    + [f"blk.e{i}" for i in range(4)]                 # 電子郵件帳號
    + ["blk.n1", "blk.n2", "blk.n3", "blk.q"]         # 名字第 1–3 字／族名
    + ["blk.r1", "blk.r2", "blk.r3", "blk.r4", "blk.r5", "blk.z"]  # 路名、中文數字
)
DIGIT_BLOCKS = ["blk.d", "blk.l", "blk.a"]
LATIN_BLOCKS = [f"blk.e{i}" for i in range(4)]
HAN_BLOCKS = [b for b in BLOCKS if b not in DIGIT_BLOCKS + LATIN_BLOCKS]


FORMS = ("isol", "init", "medi", "fina")
BARS = [f"{kind}.{size}.{form}" for kind in ("bar", "slim") for size in "hd" for form in FORMS]
TILES = ["tile.h", "tile.d"]


class RuleBuilder:
    def __init__(self, cmap: dict[int, str]):
        self.cmap = cmap
        self.temps: dict[str, str] = {}      # 暫存字符 → 還原後的字符
        self.out: list[str] = []
        self.order: list[str] = []
        self.han = [n for c, n in sorted(cmap.items())
                    if 0x4E00 <= c <= 0x9FFF or 0x3400 <= c <= 0x4DBF or 0x20000 <= c <= 0x3FFFF]
        self.han = list(dict.fromkeys(self.han))

    # ---- 基本工具 -------------------------------------------------------
    def g(self, ch: str) -> str:
        return self.cmap[ord(ch)]

    def has(self, ch: str) -> bool:
        return ord(ch) in self.cmap

    def gs(self, chars) -> list[str]:
        return list(dict.fromkeys(self.g(c) for c in chars if self.has(c)))

    @staticmethod
    def cls(names) -> str:
        return "[" + " ".join(names) + "]"

    def c(self, chars) -> str:
        return self.cls(self.gs(chars))

    def temp(self, prefix: str, ch: str) -> str:
        name = f"tmp.{prefix}.{ord(ch):04X}"
        self.temps[name] = self.g(ch)
        return name

    def define(self, name: str, names) -> None:
        self.out.append(f"@{name} = {self.cls(names)};")

    def lookup(self, name: str, rules: list[str], run: bool = True) -> None:
        body = "\n".join("  " + r for r in rules)
        self.out.append(f"lookup {name} {{\n{body}\n}} {name};")
        if run:
            self.order.append(name)

    def single(self, name: str, pairs, run: bool = False) -> None:
        self.lookup(name, [f"sub {a} by {b};" for a, b in pairs], run)

    def ok(self, word: str) -> bool:
        return all(self.has(c) for c in word)

    # ---- 類別 -----------------------------------------------------------
    def classes(self) -> None:
        self.define("D", self.gs(DIGITS))
        self.define("LAT", self.gs(UPPER + UPPER.lower()))
        self.define("SEP", self.gs("- \u00a0\u2010\u2011\u2013－"))
        self.define("COLON", self.gs(":：︰"))
        self.define("SP", self.gs(" \u00a0\u3000"))
        self.define("DOT", self.gs("·‧・•"))
        for block in ("d", "l", "a"):
            self.single(f"to_{block}", [("@D", f"blk.{block}")])

    # ---- 檢查碼狀態機 ---------------------------------------------------
    def states(self) -> None:
        for par, s, d in product(PARITY, range(10), DIGITS):
            self.temps[f"tmp.{par}{s}.{d}"] = self.g(d)
        for par in PARITY:
            for s in range(10):
                self.define(f"S{par}{s}", [f"tmp.{par}{s}.{d}" for d in DIGITS])
        everything = [f"tmp.{p}{s}.{d}" for p, s, d in product(PARITY, range(10), DIGITS)]
        self.define("S", everything)
        self.steps: set[str] = set()
        self.lookup("s_mask", ["sub @S by blk.d;"], run=False)
        self.single("s_keep", [(n, self.temps[n]) for n in everything])

    def step(self, par: str, fn: str, state: int) -> str:
        """數字 d 在狀態 state 下的轉移：寫出 (d, 新狀態)。fn 是權重或 'x2'。"""
        name = f"st_{par}_{fn}_{state}"
        if name in self.steps:
            return name
        self.steps.add(name)
        pairs = []
        for d in DIGITS:
            v = sum(divmod(2 * int(d), 10)) if fn == "x2" else int(fn) * int(d)
            pairs.append((self.g(d), f"tmp.{par}{(state + v) % 10}.{d}"))
        self.single(name, pairs)
        return name

    def national_id(self) -> None:
        """身分證字號與新式居留證：1 英文 + [1289] + 8 數字，檢查碼須正確。"""
        by_value: dict[int, list[str]] = {}
        to_state = []
        for letter, value in ID_LETTER_VALUE.items():
            start = (value // 10 + 9 * (value % 10)) % 10
            for ch in (letter, letter.lower()):
                t = self.temp("id", ch)
                to_state.append((self.g(ch), t))
                by_value.setdefault(start, []).append(t)
        self.single("id_letter", to_state)
        self.define("IDL", [t for v in by_value.values() for t in v])
        body = f"{self.c('1289')} " + " ".join(["@D"] * 8)
        self.lookup("id_start", [
            "ignore sub [@LAT @D] @LAT';",
            f"ignore sub @LAT' {body} [@D @LAT];",
            f"sub @LAT' lookup id_letter {body};",
        ])
        for pos, weight in enumerate(ID_WEIGHTS):
            par, prev = PARITY[pos % 2], PARITY[(pos + 1) % 2]
            rules = []
            for s in range(10):
                if pos == 0:
                    if s not in by_value:
                        continue
                    back = self.cls(by_value[s])
                else:
                    back = f"@S{prev}{s}"
                rules.append(f"sub {back} @D' lookup {self.step(par, str(weight), s)};")
            self.lookup(f"id_{pos + 1}", rules)
        self.lookup("id_accept", [
            "sub @IDL " + "@S' lookup s_mask " * 8 + "@SA0' lookup s_mask;",
        ])
        self.lookup("id_reject", [f"sub {n} by {self.temps[n]};" for n in self.temps if n[:5] in ("tmp.A", "tmp.B")])

    def credit_card(self) -> None:
        """16 碼信用卡，Luhn 正確才遮，保留末四碼。"""
        plain = " ".join(["@D"] * 15)
        group = "@D @D @D @SEP @D @D @D @D @SEP @D @D @D @D @SEP @D @D @D @D"
        first = self.c("23456")
        self.lookup("cc_start", [
            f"ignore sub [@D blk.d] {first}';",
            f"ignore sub @D @SEP {first}';",
            f"ignore sub {first}' {plain} @D;",
            f"ignore sub {first}' {group} @D;",
            f"sub {first}' lookup {self.step('A', 'x2', 0)} {plain};",
            f"sub {first}' lookup {self.step('A', 'x2', 0)} {group};",
        ])
        for pos in range(1, 16):
            par, prev = PARITY[pos % 2], PARITY[(pos + 1) % 2]
            fn = "x2" if pos % 2 == 0 else "1"
            rules = []
            for s in range(10):
                step = self.step(par, fn, s)
                rules.append(f"sub @S{prev}{s} @D' lookup {step};")
                if pos in (4, 8, 12):
                    rules.append(f"sub @S{prev}{s} @SEP @D' lookup {step};")
            self.lookup(f"cc_{pos + 1}", rules)
        m, k = "@S' lookup s_mask", "@S' lookup s_keep"
        last = f"{k} {k} {k} @SB0' lookup s_keep"
        four = " ".join([m] * 4)
        self.lookup("cc_accept", [
            f"sub {four} {four} {four} {last};",
            f"sub {four} @SEP' {four} @SEP' {four} @SEP' {last};",
        ])
        self.lookup("cc_reject", [f"sub {n} by {self.temps[n]};" for n in self.temps
                                  if n[:5] in ("tmp.A", "tmp.B")])

    # ---- 電話 -----------------------------------------------------------
    def _phone_rules(self, patterns: list[str]) -> list[str]:
        """圖樣語法：數字照字面、'#' 可見數字、'x' 要遮的數字、'-' 分隔、'~' 可有可無的分隔。"""
        expanded: list[str] = []
        for p in patterns:
            n = p.count("~")
            for combo in product(("-", ""), repeat=n):
                it = iter(combo)
                expanded.append("".join(next(it) if c == "~" else c for c in p))
        expanded = sorted(dict.fromkeys(expanded), key=lambda p: (-len(p), p))
        rules = []
        for p in expanded:
            marked, plain = [], []
            for c in p:
                glyph = {"#": "@D", "x": "@D", "-": "@SEP",
                         "(": self.c("(（"), ")": self.c(")）")}.get(c) or self.g(c)
                plain.append(glyph + "'")
                marked.append(glyph + "'" + (" lookup to_d" if c == "x" else ""))
            rules.append(f"ignore sub {' '.join(plain)} @D;")
            rules.append(f"sub {' '.join(marked)};")
        return rules

    def phones(self) -> None:
        zero, plus = self.g("0"), self.g("+")
        mobile = ["09##~xxx~xxx", "09##-xxxxxx", "+886~9##~xxx~xxx", "+886~09##~xxx~xxx",
                  "+886-(0)9##~xxx~xxx"]
        self.lookup("tel_mobile", [f"ignore sub [@D blk.d] [{zero} {plus}]';"] + self._phone_rules(mobile))
        land = []
        for area in ("02", "03", "04", "05", "06", "07", "08"):
            for local in ("xxxx~xxxx", "xxx~xxxx"):
                land += [f"({area})~{local}", f"{area}-{local}"]
        for area in ("037", "049", "089", "082"):
            for local in ("xxx~xxxx", "xxx~xxx"):
                land += [f"({area})~{local}", f"{area}-{local}"]
        land += [f"+886~{a}~xxxx~xxxx" for a in "2345678"] + [f"+886-{a}-xxx~xxxx" for a in "345678"]
        starts = f"[{zero} {plus} {' '.join(self.gs('(（'))}]"
        self.lookup("tel_land", [f"ignore sub [@D blk.d] {starts}';", f"ignore sub @D {self.g('-')} {starts}';"]
                    + self._phone_rules(land))
        ext = f"{self.g('分')} {self.g('機')}"
        self.lookup("tel_ext", [
            f"sub blk.d {self.g('#')} @D' lookup to_l;",
            f"sub blk.d @SP {self.g('#')} @D' lookup to_l;",
            f"sub blk.d {self.g('轉')} @D' lookup to_l;",
            f"sub blk.d {ext} @D' lookup to_l;",
            f"sub blk.d @SP {ext} @D' lookup to_l;",
            f"sub blk.d @SP {ext} @SP @D' lookup to_l;",
            "sub blk.l @D' lookup to_l;",
        ])

    # ---- 標籤後的號碼、生日 ---------------------------------------------
    def labelled_digits(self) -> None:
        seps = ["", "@COLON", "@COLON @SP", "@SP"]
        rules = []
        roc = f"{self.g('民')} {self.g('國')}"
        for label in tw.DIGIT_LABELS + tw.BIRTH_LABELS:
            tail = " ".join(self.g(c) for c in label)
            for sep in seps:
                back = f"{tail} {sep}".strip()
                rules.append(f"sub {back} @D' lookup to_l;")
                rules.append(f"sub {back} {self.c('(（')} @D' lookup to_l;")
                if label in tw.BIRTH_LABELS:
                    rules.append(f"sub {back} {roc} @D' lookup to_l;")
                    rules.append(f"sub {back} {roc} @SP @D' lookup to_l;")
        joiner = self.c("-/.年月－")
        rules += [
            "sub blk.l @D' lookup to_l;",
            f"sub blk.l {joiner} @D' lookup to_l;",
            f"sub blk.l {self.c(')）')} @D' lookup to_l;",
            f"sub blk.l {self.c(')）')} @SP @D' lookup to_l;",
            f"sub blk.l {self.c('年月')} @SP @D' lookup to_l;",
            f"sub blk.l @SP {self.c('年月')} @SP @D' lookup to_l;",
        ]
        self.lookup("label_digits", rules)

    # ---- 電子郵件 -------------------------------------------------------
    def email(self) -> None:
        local = [*self.gs(UPPER + UPPER.lower() + DIGITS + "._%+-"), "blk.d"]
        self.define("LOC", local)
        at, mark = self.g("@"), self.temp("at", "@")
        self.single("to_at", [(at, mark)])
        self.lookup("mail_at", [
            f"ignore sub @LOC {at}' [@SP @HAN {' '.join(self.gs('，。、,；;)）'))}];",
            f"sub @LOC {at}' lookup to_at;",
        ])
        rules = [f"rsub @LOC' {mark} by blk.e0;"]
        rules += [f"rsub @LOC' blk.e{i} by blk.e{(i + 1) % 4};" for i in range(4)]
        self.lookup("mail_local", rules)

    # ---- 地址 -----------------------------------------------------------
    def address(self) -> None:
        mark = {c: self.temp("ad", c) for c in "號路街道村里段巷弄鄰樓之- "}
        nums = self.gs("一二三四五六七八九十")
        bound = set(self.gs("區鄉鎮市縣在到於往從與和的住址里村鄰是家寄位"))
        road_han = [n for n in self.han if n not in bound and n not in mark.values()]
        shi = self.temp("ad", "市")
        self.define("ROADHAN", road_han + [shi])
        self.single("to_shi", [(self.g("市"), shi)])
        self.lookup("ad_shi", [
            f"sub {self.g('市')}' lookup to_shi {self.g('府')} {self.g('路')};",
            f"sub {self.g('市')}' lookup to_shi {self.g('民')} {self.g('大')} {self.g('道')};",
        ])
        self.single("to_ad", [(self.g(c), m) for c, m in mark.items()])
        anchor = self.c("路街道段巷弄鄰村里")
        sub_no = self.c("之-")
        rules = []
        for sp in ("", "@SP"):
            for n in range(1, 5):
                digits = " ".join(["@D"] * n)
                for tail in ("", *(f"{sub_no} " + " ".join(["@D"] * k) for k in range(1, 4))):
                    ctx = " ".join(x for x in (anchor, sp, digits, tail, sp) if x)
                    rules.append(f"sub {ctx} {self.g('號')}' lookup to_ad;")
        self.lookup("ad_no", rules)

        seg = [mark[c] for c in "段巷弄鄰"]
        road = [mark[c] for c in "路街道村里"]
        after = self.cls(["blk.a", "blk.z", mark[" "]])
        rules = [
            f"rsub @D' {self.cls([mark['號'], 'blk.a', mark[' '], mark['之'], mark['-'], *seg])} by blk.a;",
            f"rsub {self.cls(nums)}' {self.cls([mark['段'], 'blk.z'])} by blk.z;",
            f"rsub {self.g(' ')}' {self.cls(['blk.a', 'blk.z', mark['號'], *seg])} by {mark[' ']};",
        ]
        rules += [f"rsub {self.g(c)}' {after} by {mark[c]};" for c in "之-段巷弄鄰路街道村里"]
        rules += [f"rsub @ROADHAN' {self.cls(road)} by blk.r1;"]
        rules += [f"rsub @ROADHAN' blk.r{i} by blk.r{i + 1};" for i in range(1, 5)]
        self.lookup("ad_back", rules)

        no, lou = mark["號"], mark["樓"]
        self.single("to_z", [(n, "blk.z") for n in nums])
        room = self.c("樓室F")
        rules = [
            f"sub {no} @D' lookup to_a;",
            f"sub {no} {sub_no} @D' lookup to_a;",
            "sub blk.a @D' lookup to_a;",
            f"sub blk.a {self.g('樓')}' lookup to_ad;",
            f"sub blk.a @SP {self.g('樓')}' lookup to_ad;",
            f"sub blk.z {self.g('樓')}' lookup to_ad;",
            f"sub {lou} {sub_no} @D' lookup to_a;",
            f"sub {lou} @D' lookup to_a;",
            f"sub {no} {self.cls(nums)}' lookup to_z {self.g('樓')};",
            f"sub {no} {self.cls(nums)}' lookup to_z {self.cls(nums)}' lookup to_z {self.g('樓')};",
        ]
        gap = self.c(" ，,、")
        for d in ("@D' lookup to_a", "@D' lookup to_a @D' lookup to_a"):
            rules += [f"sub {no} {gap} {d} {room};", f"sub {no} {gap} {d} @SP {room};"]
        self.lookup("ad_forward", rules)

    # ---- 姓名 -----------------------------------------------------------
    def names(self) -> None:
        surnames = [c for c in dict.fromkeys(tw.SURNAMES) if self.has(c)]
        compounds = [w for w in tw.COMPOUND_SURNAMES if self.ok(w)]
        heads = list(dict.fromkeys(surnames + [w[-1] for w in compounds]))
        tag = {k: {c: self.temp(k, c) for c in heads} for k in ("lb", "no", "y1", "y2", "y3")}

        def any_form(ch: str) -> list[str]:
            """名字裡的字可能同時是姓氏，且已被標成「非姓氏」。"""
            return [self.g(ch)] + ([tag["no"][ch]] if ch in heads else [])

        def expand(chars) -> list[str]:
            return list(dict.fromkeys(n for c in chars if self.has(c) for n in any_form(c)))

        stop = set(self.gs(tw.STOP)) - set(self.gs(tw.GIVEN))
        self.define("SUR", self.gs(surnames))
        self.define("SURC", self.gs(tw.COMMON_SURNAMES))
        self.define("GIV", expand(dict.fromkeys(tw.GIVEN)))
        self.define("ANY", [n for n in self.han if n not in stop] + list(tag["no"].values()))
        self.define("HANT", ["@HAN", *(t for k in tag for t in tag[k].values())])
        self.define("LB", list(tag["lb"].values()))
        for k in tag:
            src = [(self.g(c), t) for c, t in tag[k].items()]
            if k.startswith("y") or k == "no":
                src += [(tag["lb"][c], tag[k][c]) for c in heads]
            self.single(f"to_{k}", src)
        for n in (1, 2, 3):
            self.lookup(f"to_n{n}", [f"sub @HANT by blk.n{n};"], run=False)
            self.define(f"Y{n}", list(tag[f"y{n}"].values()))
        titles = [" ".join(self.g(c) for c in t) for t in sorted(tw.TITLES, key=len, reverse=True)]
        labels = [" ".join(self.g(c) for c in t) for t in tw.NAME_LABELS]
        colons = ["@COLON", "@COLON @SP"]

        # 複姓的首字也可能是單姓（歐、張、范），一律交給複姓規則
        compound_first = [f"ignore sub {self.g(w[0])}' {self.g(w[1])};" for w in compounds if w[0] in surnames]

        # 1. 族名：標籤 + 含間隔號的名字，整個遮
        self.lookup("to_q", ["sub @HANT by blk.q;"], run=False)
        rules = []
        for label in labels:
            for sep in colons:
                for n in range(0, 6):
                    mid = " ".join(["@HAN"] * n)
                    rules.append(f"sub {label} {sep} @HAN' lookup to_q {mid} @DOT @HAN;")
        rules += ["sub blk.q @HAN' lookup to_q;", "sub blk.q @DOT @HAN' lookup to_q;"]
        self.lookup("nm_indigenous", rules)

        # 2. 標籤後的姓氏
        rules = list(compound_first)
        for label in labels:
            for sep in colons:
                for n, given in ((2, "@ANY @ANY"), (1, "@ANY")):
                    rules += [f"sub {label} {sep} {self.g(w[0])} {self.g(w[1])}' lookup to_y{n} {given};"
                              for w in compounds]
                rules.append(f"sub {label} {sep} @SUR' lookup to_lb;")
            for sep in ("", "@SP"):
                rules.append(f"sub {label} {sep} @SUR' lookup to_lb @GIV @GIV;")
        self.lookup("nm_label", rules)
        rules = [f"sub @LB' lookup to_no {t};" for t in titles]
        rules += [f"sub @LB' lookup to_y1 @ANY {t};" for t in titles]
        rules += ["sub @LB' lookup to_y3 @SURC @GIV @GIV;",
                  "sub @LB' lookup to_y2 @ANY @ANY;",
                  "sub @LB' lookup to_y1 @ANY;",
                  "sub @LB' lookup to_no;"]
        self.lookup("nm_label_len", rules)

        # 3. 常用詞抑制：高中、黃金、任何……
        rules = [f"sub {self.g(s)}' lookup to_no {self.c(nxt)};"
                 for s, nxt in tw.NOT_SURNAME.items() if s in heads]
        self.lookup("nm_inhibit", rules)

        # 4. 姓名 + 稱謂
        rules = compound_first + [f"ignore sub @SUR' {t};" for t in titles]
        rules += [f"ignore sub @HANT @SUR' @SUR {t};" for t in titles]
        for t in titles:
            rules += [f"sub {self.g(w[0])} {self.g(w[1])}' lookup to_y2 @ANY @ANY {t};" for w in compounds]
            rules += [f"sub {self.g(w[0])} {self.g(w[1])}' lookup to_y1 @ANY {t};" for w in compounds]
            rules.append(f"sub @SUR' lookup to_y2 @ANY @ANY {t};")
            rules.append(f"sub @SUR' lookup to_y1 @ANY {t};")
        self.lookup("nm_title", rules)

        # 5. 姓氏 + 高頻名字
        by_first: dict[str, list[str]] = {}
        for pair in sorted(tw.GIVEN_PAIRS):
            if self.ok(pair):
                by_first.setdefault(pair[0], []).append(pair[1])
        rules = [*compound_first, f"ignore sub {self.g('玉')} {self.g('葉')}';"]
        for first, seconds in by_first.items():
            ctx = f"{self.cls(any_form(first))} {self.cls(expand(seconds))}"
            rules.append(f"sub @SUR' lookup to_y2 {ctx};")
            rules += [f"sub {self.g(w[0])} {self.g(w[1])}' lookup to_y2 {ctx};" for w in compounds]
        self.lookup("nm_common", rules)

        # 6. 引導字（我是／請／找）＋姓＋名用字
        self.lookup("nm_trigger", [f"sub {self.c(tw.NAME_TRIGGERS)} @SUR' lookup to_y2 @GIV @GIV;"])

        # 7. 獨立出現的三到四字姓名（表格儲存格、名單）
        follow = set(self.gs(tw.NAME_FOLLOWERS))
        blocked = [n for n in self.han if n not in follow] + [t for t in tag["no"].values()]
        self.define("BLOCKED", blocked)
        rules = ["ignore sub @HANT @SUR';",
                 "ignore sub @SUR' @SURC @GIV @GIV @BLOCKED;",
                 "sub @SUR' lookup to_y3 @SURC @GIV @GIV;",
                 "ignore sub @SUR' @GIV @GIV @BLOCKED;",
                 "sub @SUR' lookup to_y2 @GIV @GIV;"]
        self.lookup("nm_isolated", rules)

        self.lookup("nm_mask", [
            "sub @Y3 @HANT' lookup to_n1 @HANT' lookup to_n2 @HANT' lookup to_n3;",
            "sub @Y2 @HANT' lookup to_n1 @HANT' lookup to_n2;",
            "sub @Y1 @HANT' lookup to_n1;",
        ])

    def restore(self) -> None:
        self.single("restore", self.temps.items(), run=True)

    # ---- 樣式 -----------------------------------------------------------
    def styles(self) -> dict[str, list[str]]:
        self.lookup("sty_circle", [f"sub {self.cls(HAN_BLOCKS)} by sty.circle;",
                                   f"sub {self.cls(DIGIT_BLOCKS + LATIN_BLOCKS)} by sty.star;"], run=False)
        fake = {"blk.d": "0", "blk.l": "0", "blk.a": "0", "blk.z": "一",
                "blk.e0": "o", "blk.e1": "m", "blk.e2": "e", "blk.e3": "d",
                "blk.n1": "小", "blk.n2": "明", "blk.n3": "明", "blk.q": "某",
                "blk.r1": "安", "blk.r2": "平", "blk.r3": "安", "blk.r4": "平", "blk.r5": "安"}
        self.single("sty_fake", [(b, self.g(c)) for b, c in fake.items()])
        han, half = self.cls(HAN_BLOCKS), self.cls(DIGIT_BLOCKS + LATIN_BLOCKS)
        self.lookup("sty_tile", [f"sub {han} by tile.h;", f"sub {half} by tile.d;"], run=False)
        # 相連的遮蔽字接成一條：先全部換成 isol，再依左右鄰居換成首、中、尾
        for kind in ("slim", "bar"):
            self.lookup(f"{kind}_base", [f"sub {han} by {kind}.h.isol;", f"sub {half} by {kind}.d.isol;"], run=False)
            self.define(kind.upper(), [b for b in BARS if b.startswith(kind + ".")])
            for form in FORMS[1:]:
                self.single(f"{kind}_{form}", [(f"{kind}.{z}.isol", f"{kind}.{z}.{form}") for z in "hd"])
            iso, every = f"[{kind}.h.isol {kind}.d.isol]", f"@{kind.upper()}"
            self.lookup(f"{kind}_join", [
                f"sub {every} {iso}' lookup {kind}_medi {every};",
                f"sub {every} {iso}' lookup {kind}_fina;",
                f"sub {iso}' lookup {kind}_init {every};",
            ], run=False)
        self.order += ["bar_base", "bar_join"]
        return {"ss01": ["sty_circle"], "ss02": ["sty_fake"], "ss03": ["sty_tile"],
                "ss04": ["slim_base", "slim_join"]}

    def build(self) -> tuple[str, list[str], dict[str, list[str]], list[str]]:
        self.classes()
        self.define("HAN", self.han)
        self.states()
        self.national_id()
        self.credit_card()
        self.phones()
        self.labelled_digits()
        self.email()
        self.address()
        self.names()
        self.restore()
        styles = self.styles()
        fea = ["languagesystem DFLT dflt;", *self.out, "feature rlig {",
               *(f"  lookup {n};" for n in self.order), "} rlig;"]
        for tag, lookups in styles.items():
            fea += [f"feature {tag} {{", *(f"  lookup {n};" for n in lookups), f"}} {tag};"]
        return "\n".join(fea), self.order, styles, list(self.temps)
