"""把台灣個資規則編成 OpenType feature 語法。

每條規則都是 GSUB 上下文替換。暫存字符（tmp.*）是狀態機的狀態，
不輸出外形，流程結束前一律還原；遮蔽字符（blk.*）才是最終輸出。
"""
from __future__ import annotations

from itertools import product

import data_keys as keys
import data_names as model
import data_tw as tw
from manual import HIDDEN, ManualMarks

DIGITS = "0123456789"
UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ID_LETTER_VALUE = dict(zip("ABCDEFGHJKLMNPQRSTUVXYWZIO", range(10, 36)))
ID_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 1, 1)
PARITY = "AB"

BLOCKS = (
    ["blk.d", "blk.l", "blk.a", "blk.c"]              # 數字：一般／標籤後／門牌／信用卡資料
    + [f"blk.e{i}" for i in range(4)]                 # 電子郵件帳號
    + ["blk.k"]                                       # API key
    + ["blk.n1", "blk.n2", "blk.n3", "blk.q"]         # 名字第 1–3 字／族名
    + ["blk.r1", "blk.r2", "blk.r3", "blk.r4", "blk.r5", "blk.z"]  # 路名、中文數字
)
DIGIT_BLOCKS = ["blk.d", "blk.l", "blk.a", "blk.c"]
LATIN_BLOCKS = [*(f"blk.e{i}" for i in range(4)), "blk.k"]
HAN_BLOCKS = [b for b in BLOCKS if b not in DIGIT_BLOCKS + LATIN_BLOCKS]


FORMS = ("isol", "init", "medi", "fina")
BARS = [f"{kind}.{size}.{form}" for kind in ("bar", "slim") for size in "hd" for form in FORMS]
TILES = ["tile.h", "tile.d"]


class RuleBuilder(ManualMarks):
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
        for block in ("d", "l", "a", "c"):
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
        """信用卡，Luhn 正確才遮，保留末四碼。"""
        self._card("cc", self.c("23456"), "", (4, 4, 4, 4))
        self._card("ax", self.g("3"), self.c("47"), (4, 6, 5))      # 美國運通
        self._card("dc", self.g("3"), self.c("0689"), (4, 6, 4))    # 大來

    def _card(self, name: str, first: str, second: str, groups: tuple[int, ...]) -> None:
        """一種卡號長度一組狀態機；second 限定第二碼，groups 是分段寫法。"""
        length = sum(groups)
        breaks = [sum(groups[:i]) for i in range(1, len(groups))]
        digits = [second or "@D", *["@D"] * (length - 2)]           # 第 2 碼起
        plain = " ".join(digits)
        group = " ".join(f"@SEP {d}" if pos in breaks else d for pos, d in enumerate(digits, 1))
        fns = ["x2" if (length - pos) % 2 == 0 else "1" for pos in range(length)]
        self.lookup(f"{name}_start", [
            f"ignore sub [@D blk.d] {first}';",
            f"ignore sub @D @SEP {first}';",
            f"ignore sub {first}' {plain} @D;",
            f"ignore sub {first}' {group} @D;",
            f"sub {first}' lookup {self.step('A', fns[0], 0)} {plain};",
            f"sub {first}' lookup {self.step('A', fns[0], 0)} {group};",
        ])
        for pos in range(1, length):
            par, prev = PARITY[pos % 2], PARITY[(pos + 1) % 2]
            rules = []
            for s in range(10):
                step = self.step(par, fns[pos], s)
                rules.append(f"sub @S{prev}{s} @D' lookup {step};")
                if pos in breaks:
                    rules.append(f"sub @S{prev}{s} @SEP @D' lookup {step};")
            self.lookup(f"{name}_{pos + 1}", rules)
        m, k = "@S' lookup s_mask", "@S' lookup s_keep"
        marks = [m] * (length - 4) + [k] * 3 + [f"@S{PARITY[(length - 1) % 2]}0' lookup s_keep"]
        self.lookup(f"{name}_accept", [
            f"sub {' '.join(marks)};",
            "sub " + " ".join(f"@SEP' {x}" if pos in breaks else x for pos, x in enumerate(marks)) + ";",
        ])
        self.lookup(f"{name}_reject", [f"sub {n} by {self.temps[n]};" for n in self.temps
                                       if n[:5] in ("tmp.A", "tmp.B")])

    def latin(self, words: str) -> str:
        """不分大小寫的英文字。"""
        return " ".join(self.c(ch.lower() + ch.upper()) if ch.isalpha() else self.g(ch) for ch in words)

    def card_details(self) -> None:
        """標籤後的卡號（不驗算）、有效期限、安全碼，以及緊接在卡號後面的期限與安全碼。"""
        han = lambda words: [" ".join(self.g(c) for c in w) for w in words]  # noqa: E731
        eng = lambda words: [self.latin(w) for w in sorted(words, key=len, reverse=True)]  # noqa: E731
        colon, any_sep = ["@COLON", "@COLON @SP"], ["", "@SP", "@COLON", "@COLON @SP"]

        def after(labels: list[str], seps: list[str]) -> list[str]:
            return [f"{label} {sep}".strip() for label in labels for sep in seps]

        def before_latin(labels: list[str]) -> list[str]:
            return [f"ignore sub @LAT {back}" for back in labels]

        # 卡號：第一段至少四碼，之後每段至少三碼才接續
        en_card = after(eng(tw.CARD_LABELS_EN), colon)
        heads = after(han(tw.CARD_LABELS), any_sep) + after(han(tw.CARD_LABELS_COLON), colon) + en_card
        rules = [f"{ig} @D';" for ig in before_latin(en_card)]
        rules += [f"sub {back} @D' lookup to_c @D @D @D;" for back in heads]
        rules += ["sub blk.c @D' lookup to_c;", "sub blk.c @SEP @D' lookup to_c @D @D;"]
        self.lookup("card_label", rules)

        # 有效期限只認「月/年」；「2026/12/31」這種完整日期多半是優惠或證件，不遮
        slash = self.c("/-／")
        en_exp = after(eng(tw.EXPIRY_LABELS_EN), any_sep[1:])
        # 後兩項是剛遮過的卡號，末四碼可見
        exp_heads = after(han(tw.EXPIRY_LABELS), any_sep) + en_exp + [f"blk.d {n} @SP" for n in (
            "@D @D @D @D", "@SEP @D @D @D @D")]
        month = f"{self.c('01')}' lookup to_c @D' lookup to_c"
        rules = [f"{ig} {self.c('01')}';" for ig in before_latin(en_exp)]
        for back in exp_heads:
            for gap in ("", "@SP'"):
                for years in (4, 2):
                    year = " ".join(["@D' lookup to_c"] * years)
                    bare = " ".join(["@D'"] * years)
                    lead = f"{self.c('01')}' @D' {gap} {slash}' {gap} {bare}"
                    rules.append(f"ignore sub {back} {lead} [@D {slash[1:-1]}];")
                    rules.append(f"sub {back} {month} {gap} {slash}' {gap} {year};")
        self.lookup("card_expiry", rules)

        # 安全碼：恰好三或四碼
        en_cvv = after(eng(tw.CVV_LABELS_EN), any_sep[1:])
        cvv_heads = after(han(tw.CVV_LABELS), any_sep) + en_cvv
        cvv_heads += [f"{slash} blk.c blk.c @SP", "blk.c blk.c blk.c blk.c @SP"]
        rules = [f"{ig} @D';" for ig in before_latin(en_cvv)]
        for back in cvv_heads:
            rules.append(f"ignore sub {back} @D' @D' @D' @D' @D;")
            for n in (4, 3):
                rules.append(f"sub {back} " + " ".join(["@D' lookup to_c"] * n) + ";")
        self.lookup("card_cvv", rules)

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

    # ---- API key --------------------------------------------------------
    def api_keys(self) -> None:
        """認前綴，把後面連續的金鑰字元遮掉；前綴保留，看得出是哪一家的。"""
        alnum = UPPER + UPPER.lower() + DIGITS
        sets = {"AN": alnum, "B64U": alnum + "_-", "UPPER": UPPER + DIGITS, "HEX": DIGITS + "abcdefABCDEF",
                "URL": alnum + "_-/"}
        for name, chars in sets.items():
            self.define(f"K_{name}", self.gs(chars))
        self.lookup("to_k", ["sub [@K_URL " + " ".join(self.gs("+=.~")) + "] by blk.k;"], run=False)

        def spell(prefix: str) -> str:
            return " ".join(self.g(c) for c in prefix)

        rules = []
        flat = [(p, f) for f in keys.KEY_FORMATS for p in f.prefixes]
        for prefix, f in sorted(flat, key=lambda x: -len(x[0])):
            back, cls = spell(prefix), f"@K_{f.charset}"
            rules.append(f"ignore sub @K_AN {back} {cls}';")          # task-…、FAQ.…
            if "." not in prefix:
                rules.append(f"ignore sub {self.g('_')} {back} {cls}';")
            rules.append(f"sub {back} {cls}' lookup to_k " + " ".join([cls] * (f.run - 1)) + ";")
        more = [f"sub blk.k {self.g('.')}' lookup to_k @K_B64U @K_B64U @K_B64U @K_B64U @K_B64U @K_B64U;",
                "sub blk.k @K_B64U' lookup to_k;"]
        self.lookup("key_prefix", [*rules, *more])
        # webhook 網址分段：斜線後面還是金鑰
        self.lookup("key_url", [f"sub blk.k {self.g('/')} @K_B64U' lookup to_k;", "sub blk.k @K_B64U' lookup to_k;"])

        # Telegram：機器人編號:AA…
        tail = " ".join(["@K_B64U"] * 30)
        num = " ".join(["@D"] * 8)
        self.lookup("key_telegram", [f"sub {num} {self.g(':')} {self.g('A')}' lookup to_k {self.g('A')} {tail};",
                                     "sub blk.k @K_B64U' lookup to_k;"])

        # 名稱 = 值
        quotes = self.c("\"'")
        eq = self.c("=:")
        rules = []
        run = " ".join(["@K_B64U"] * (keys.KEY_LABEL_RUN - 1))
        for label in sorted(keys.KEY_LABELS, key=len, reverse=True):
            name = self.latin(label)
            for end in ("", quotes):                                   # JSON 的 "api_key": "…"
                for sep in (eq, f"{eq} @SP", f"@SP {eq} @SP"):
                    for q in ("", quotes):
                        back = " ".join(x for x in (name, end, sep, q) if x)
                        rules.append(f"ignore sub @LAT {back} @K_B64U';")
                        rules.append(f"sub {back} @K_B64U' lookup to_k {run};")
        for word in ("bearer", "bot"):
            back = f"{self.latin(word)} @SP"
            rules.append(f"ignore sub @LAT {back} @K_B64U';")
            rules.append(f"sub {back} @K_B64U' lookup to_k " + " ".join(["@K_B64U"] * (keys.BEARER_RUN - 1)) + ";")
        joint = self.c("/+.~=")
        rules += [f"sub blk.k {joint}' lookup to_k [@K_B64U {joint[1:-1]}];",
                  f"sub blk.k {self.g('=')}' lookup to_k;",
                  "sub blk.k @K_B64U' lookup to_k;"]
        self.lookup("key_label", rules)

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
        tag = {k: {c: self.temp(k, c) for c in heads} for k in ("lb", "no", "cp", "t2", "y1", "y2", "y3")}

        def any_form(ch: str) -> list[str]:
            """名字裡的字可能同時是姓氏，且已被標成「非姓氏」。"""
            return [self.g(ch)] + ([tag["no"][ch], tag["t2"][ch]] if ch in heads else [])

        def expand(chars) -> list[str]:
            return list(dict.fromkeys(n for c in chars if self.has(c) for n in any_form(c)))

        stop = set(self.gs(tw.STOP)) - set(self.gs(tw.GIVEN))
        self.define("SUR", self.gs(surnames))
        self.define("SURC", self.gs(tw.COMMON_SURNAMES))
        self.define("GIV", expand(dict.fromkeys(tw.GIVEN)))
        self.define("ANY", [n for n in self.han if n not in stop]
                    + [t for k in ("no", "t2") for c, t in tag[k].items() if c not in tw.STOP])
        self.define("HANT", ["@HAN", *(t for k in tag for t in tag[k].values())])
        self.define("LB", list(tag["lb"].values()))
        for k in tag:
            src = [(self.g(c), t) for c, t in tag[k].items()]
            if k in ("no", "t2", "y1", "y2", "y3"):
                src += [(tag[old][c], tag[k][c]) for old in ("lb", "cp", "t2") if old != k for c in heads]
            self.single(f"to_{k}", src)
        for n in (1, 2, 3):
            self.lookup(f"to_n{n}", [f"sub @HANT by blk.n{n};"], run=False)
            self.define(f"Y{n}", list(tag[f"y{n}"].values()))
        # 複姓：首字不再當成單姓（歐、張、范），第二字做記號後與單姓共用規則
        second: dict[str, str] = {}
        for w in compounds:
            second[w[1]] = second.get(w[1], "") + w[0]
        self.define("CP", list(tag["cp"].values()))
        self.define("HEAD", [*self.gs(surnames), "@CP"])
        # 手動取消：#! 之後三個字內的姓氏都不算姓氏
        self.lookup("nm_show", [f"sub hide.show {' '.join(['@HANT'] * n)} @HEAD' lookup to_no;" for n in range(3)])
        titles = [" ".join(self.g(c) for c in t) for t in sorted(tw.TITLES, key=len, reverse=True)]
        # 標籤先在最後一字做記號，後面的規則只比對記號，不必每個標籤各寫一份。
        # 規則總數有上限（約七千條），超過時 GSUB 的 16 位元位移不敷使用，無法存檔
        label_end = {w[-1]: self.temp("nl", w[-1]) for w in tw.NAME_LABELS}
        self.single("to_nl", [(self.g(c), t) for c, t in label_end.items()])
        self.define("LABEL", list(label_end.values()))
        self.lookup("nm_label_on", [f"sub {' '.join(self.g(c) for c in w[:-1])} {self.g(w[-1])}' lookup to_nl;"
                                    for w in tw.NAME_LABELS])
        colons = ["@COLON", "@COLON @SP"]

        # 1. 族名：標籤 + 含間隔號的名字，整個遮
        self.lookup("to_q", ["sub @HANT by blk.q;"], run=False)
        rules = []
        for sep in colons:
            for n in range(0, 6):
                mid = " ".join(["@HAN"] * n)
                rules.append(f"sub @LABEL {sep} @HAN' lookup to_q {mid} @DOT @HAN;")
        rules += ["sub blk.q @HAN' lookup to_q;", "sub blk.q @DOT @HAN' lookup to_q;"]
        self.lookup("nm_indigenous", rules)

        # 2. 標籤後的姓氏
        rules = [f"ignore sub {self.g(w[0])}' {self.g(w[1])};" for w in compounds if w[0] in surnames]
        for sep in colons:
            for n, given in ((2, "[@ANY @LABEL] [@ANY @LABEL]"), (1, "[@ANY @LABEL]")):
                rules += [f"sub @LABEL {sep} {self.g(w[0])} {self.g(w[1])}' lookup to_y{n} {given};"
                          for w in compounds]
            rules.append(f"sub @LABEL {sep} @SUR' lookup to_lb;")
        for sep in ("", "@SP"):
            rules.append(f"sub @LABEL {sep} @SUR' lookup to_lb @GIV @GIV;")
        self.lookup("nm_label", rules)
        self.single("nm_label_off", [(t, self.g(c)) for c, t in label_end.items()], run=True)
        rules = [f"sub @LB' lookup to_no {t};" for t in titles]
        rules += [f"sub @LB' lookup to_y1 @ANY {t};" for t in titles]
        rules += ["sub @LB' lookup to_y3 @SURC @GIV @GIV;",
                  "sub @LB' lookup to_y2 @ANY @ANY;",
                  "sub @LB' lookup to_y1 @ANY;",
                  "sub @LB' lookup to_no;"]
        self.lookup("nm_label_len", rules)

        self.lookup("nm_compound_on", [f"sub {self.cls(self.gs(first))} {self.g(c)}' lookup to_cp;" for c, first in second.items()])
        self.lookup("nm_compound_off", [f"sub {self.cls(self.gs(first))}' lookup to_no [{tag['cp'][c]} "
                                        f"{tag['y1'][c]} {tag['y2'][c]}];" for c, first in second.items()])

        # 3. 常用詞抑制：高中、黃金、任何……
        rules = [f"sub [{self.g(s)} {tag['cp'][s]}]' lookup to_no {self.c(nxt)};"
                 for s, nxt in tw.NOT_SURNAME.items() if s in heads]
        self.lookup("nm_inhibit", rules)

        # 4. 姓名 + 稱謂
        rules = [f"ignore sub @SUR' {t};" for t in titles]
        rules += [f"ignore sub @HANT @SUR' @SUR {t};" for t in titles]
        for t in titles:
            rules.append(f"sub @HEAD' lookup to_y2 @ANY @ANY {t};")
            rules.append(f"sub @HEAD' lookup to_y1 @ANY {t};")
        self.lookup("nm_title", rules)

        # 5. 姓氏 + 高頻名字
        by_first: dict[str, list[str]] = {}
        for pair in sorted(tw.GIVEN_PAIRS):
            if self.ok(pair):
                by_first.setdefault(pair[0], []).append(pair[1])
        rules = [f"ignore sub {self.g('玉')} {self.g('葉')}';"]
        for first, seconds in by_first.items():
            ctx = f"{self.cls(any_form(first))} {self.cls(expand(seconds))}"
            rules.append(f"sub @HEAD' lookup to_y2 {ctx};")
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

        # 8. 其他姓名：逐字計分（tools/train_names.py）
        self._name_scores(tag, expand)

        self.lookup("nm_mask", [
            "sub @Y3 @HANT' lookup to_n1 @HANT' lookup to_n2 @HANT' lookup to_n3;",
            "sub @Y2 @HANT' lookup to_n1 @HANT' lookup to_n2;",
            "sub @Y1 @HANT' lookup to_n1;",
        ])

    def _name_scores(self, tag, expand) -> None:
        """先排除橫跨常用詞的組合，再列出姓、名、前後文的級數相加達到門檻的組合。"""
        self.define("TAGGED", [n for k in ("lb", "y1", "y2", "y3") for n in tag[k].values()])
        self.define("SHORT", ["@HEAD", *tag["t2"].values()])
        stop = {c for c in tw.STOP if c not in tw.GIVEN}
        open_class = {chr(c) for c in self.cmap if 0x4E00 <= c <= 0x9FFF} - stop      # 沒有列分數的字也可能是名字

        def heads(chars) -> list[str]:
            return [n for c in chars if c in tag["cp"] for n in (self.g(c), tag["cp"][c], tag["t2"][c])]

        def veto(name: str, table: dict[str, str], line) -> None:
            pairs = [(k, expand(v)) for k, v in table.items()]
            self.lookup(name, [line(k, self.cls(v)) for k, v in pairs if v and expand(k)])

        # 自我介紹等引導詞後面視同句首：把引導詞的最後一字換成記號，不算漢字
        intro = {w[-1]: self.temp("in", w[-1]) for w in tw.INTRO}
        self.single("to_in", [(self.g(c), t) for c, t in intro.items()])
        self.lookup("nm_intro", [f"sub {self.g(w[0])} {self.g(w[1])}' lookup to_in @HEAD;" for w in tw.INTRO])

        veto("nm_word_before", {k: v for k, v in model.VETO_BEFORE.items()},
             lambda k, v: f"sub {v} {self.g(k)}' lookup to_no;")
        veto("nm_word_head", model.VETO_HEAD, lambda k, v: f"sub {self.cls(heads(k)[:2])}' lookup to_no {v};")
        veto("nm_word_given", model.VETO_GIVEN,
             lambda k, v: f"sub @HEAD' lookup to_no {self.cls(expand(k))} {v};")
        # 名二與後文成詞（林芳｜表示）：三字不成立，但仍可能是兩字姓名
        veto("nm_word_tail", model.VETO_TAIL,
             lambda k, v: f"sub @HEAD' lookup to_t2 @HANT {self.cls(expand(k))} {v};")
        self._name_rules("nm_three", "@HEAD", 2, model.THREE_RULES, model.THREE_LEVELS, model.THREE_DEFAULT,
                         model.THREE_AROUND, tag, expand, open_class)
        veto("nm_word_short", model.VETO_SHORT, lambda k, v: f"sub {self.cls(heads(k))}' lookup to_no {v};")
        self.lookup("nm_placeholder", [f"ignore sub {self.c('一二三四五六七八九十兩幾數每這那')} @SHORT';"]
                    + [f"sub [{self.g(w[0])} {tag['t2'][w[0]]}]' lookup to_y1 {self.g(w[1])};" for w in tw.PLACEHOLDERS])
        self._name_rules("nm_two", "@SHORT", 1, model.TWO_RULES, model.TWO_LEVELS, model.TWO_DEFAULT,
                         model.TWO_AROUND, tag, expand, open_class)

    def _name_rules(self, name, head, given, table, levels, default, around, tag, expand, open_class) -> None:
        surnames = [c for c in tag["cp"] if self.has(c)]

        def at_least(i: int, low: int) -> list[str]:
            of = {c: k for k, chars in levels[i].items() for c in chars}
            if i:
                return expand(sorted(c for c in open_class if of.get(c, default[i]) >= low))
            plain = [self.g(c) for c in surnames if c in tw.SURNAMES and of.get(c, default[0]) >= low]
            marks = [tag["t2"][c] for c in surnames if of.get(c, 99) >= low] if head == "@SHORT" else []
            return plain + marks + list(tag["cp"].values())      # 複姓一望即知，視為最高分

        def outside(side: int, low: int) -> str:
            """不符合前後文下限的漢字；標點與句子邊界不是漢字，一律符合。"""
            if low == 0:
                return self.cls(expand(around[side].get(-1, "")))
            return f"@{name}_FAR{side}"

        for side in (0, 1):
            good = set(expand(around[side].get(1, "")))
            self.define(f"{name}_FAR{side}", [n for n in self.han if n not in good]
                        + [t for k in tag for t in tag[k].values() if t not in good])

        classes: dict[tuple[int, int], str] = {}

        def match(low: tuple[int, ...], who: str = "") -> str:
            for i, v in enumerate(low):
                if (i, v) not in classes:
                    classes[i, v] = f"{name}_{i}_{len(classes)}"
                    self.define(classes[i, v], at_least(i, v))
            names = " ".join(f"@{classes[i, v]}" for i, v in enumerate(low) if i)
            return f"sub {who or '@' + classes[0, low[0]]}' lookup to_y{given} {names};"

        # 複姓前面固定是自己的首字，不看前文
        slots = " ".join(["@HANT"] * given)
        self.lookup(f"{name}_compound", [match(r[2:], "@CP") for r in table if r[1] <= 0])
        for n, (before, after) in enumerate(sorted({r[:2] for r in table}), 1):
            rules = ["ignore sub @TAGGED @SHORT';", "ignore sub @TAGGED @HANT @SHORT';"]
            if before > -1:
                rules.append(f"ignore sub {outside(0, before)} @SHORT';")
            if after > -1:
                rules.append(f"ignore sub @SHORT' {slots} {outside(1, after)};")
            rules += [match(r[2:]) for r in table if r[:2] == (before, after)]
            self.lookup(f"{name}{n}", rules)

    def restore(self) -> None:
        self.single("restore", self.temps.items(), run=True)

    # ---- 樣式 -----------------------------------------------------------
    def styles(self) -> dict[str, list[str]]:
        self.lookup("sty_circle", [f"sub {self.cls(HAN_BLOCKS)} by sty.circle;",
                                   f"sub {self.cls(DIGIT_BLOCKS + LATIN_BLOCKS)} by sty.star;"], run=False)
        fake = {"blk.d": "0", "blk.l": "0", "blk.a": "0", "blk.c": "0", "blk.z": "一",
                "blk.k": "x", "blk.e0": "o", "blk.e1": "m", "blk.e2": "e", "blk.e3": "d",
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
        self.manual()
        self.states()
        self.api_keys()
        self.national_id()
        self.credit_card()
        self.card_details()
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
        return "\n".join(fea), self.order, styles, list(self.temps) + HIDDEN
