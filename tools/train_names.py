"""訓練「句中人名」計分表，輸出 src/data_names.py。

用法：python tools/train_names.py <資料夾>      另需 scikit-learn、opencc、jieba
  articles.json  [[標題, 內文], …]，一般文章（目前用中文維基百科 2023-11 的隨機條目）
  spoken.json    同上，日常語句（目前用 Mozilla Common Voice 的台灣中文語料，CC0）
  chat.json      同上，只用來量誤遮率，不參與訓練（目前用 yentinglin/TaiwanChat，非商業授權）
  titles.json    [人名, …]，一半只拿來統計名字常用哪些字，另一半計分；兩者都不寫進字型或專案
  dict.txt.big   jieba 的繁體詞典（MIT）

每個字依「多像名字」換成整數分數，姓、名一、名二與前後文的分數相加，達到門檻就是人名。
字型不會加法，但分數是整數，所有「剛好達標」的組合可以事先列完，各寫成一條比對規則。
姓氏夠明確時，名字的字再少見也能達標；沒看過的字給中間分數，不會直接出局。
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from importlib.resources import files
from itertools import product
from pathlib import Path

import numpy as np
import opencc
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
import data_tw as tw  # noqa: E402

SUR = set(tw.SURNAMES)
STOP = set(tw.STOP) - set(tw.GIVEN)
EDGE = "·"                      # 非漢字或句子邊界
UNSEEN = 0.5                    # 沒看過的字
STEP = 1.0                      # 分數單位；越小越準，規則越多
CLEAR = 2                       # 名二達到此級就算明顯是名字
FLOOR = -4                      # 名二低於此級（去、給、要），多半是兩字姓名後面接動詞
CUT = {3: -3.4, 2: 1.0}         # 三字與兩字姓名的門檻（對數勝算）
BUDGET, PACK = 1900, 12         # 排除詞中單獨成條的字數、其餘幾個字併一條；整套字型約以七千條為限
SYNTHETIC = 60000
HELD_OUT = {"articles": 0.4, "spoken": 0.4, "chat": 1.0}      # 各語料留下多少比例只供計分
Row = tuple[str, str, str]      # 前一字, 姓名, 後一字


def is_han(c: str) -> bool:
    return "\u4e00" <= c <= "\u9fff"


BIG5 = [c for hi in range(0xA4, 0xC7) for lo in [*range(0x40, 0x7F), *range(0xA1, 0xFF)]
        for c in [bytes([hi, lo]).decode("big5", "ignore")] if len(c) == 1 and is_han(c)]


# ---- 資料 ---------------------------------------------------------------
def segment(job: tuple[str, list[str]]) -> list[list[tuple[str, str]]]:
    import jieba
    import jieba.posseg as pos
    jieba.setLogLevel(60)
    jieba.set_dictionary(job[0])
    return [[tuple(x) for x in pos.lcut(t)] for t in job[1]]


def fresh(cache: Path, *sources: Path) -> bool:
    """快取比材料新才沿用。"""
    return cache.exists() and all(cache.stat().st_mtime >= p.stat().st_mtime for p in sources)


def load_segments(folder: Path) -> dict[str, list]:
    """斷詞並標出人名，約需一分鐘，結果快取。"""
    to_tw, out = opencc.OpenCC("s2twp").convert, {}
    for name in HELD_OUT:
        cache = folder / f"seg-{name}.json"
        if not fresh(cache, folder / f"{name}.json", folder / "dict.txt.big"):
            texts = [to_tw(t)[:1200] for _, t in json.loads((folder / f"{name}.json").read_text("utf8"))]
            jobs = [(str(folder / "dict.txt.big"), texts[i:i + 60]) for i in range(0, len(texts), 60)]
            with ProcessPoolExecutor(6) as pool:
                docs = [doc for part in pool.map(segment, jobs) for doc in part]
            cache.write_text(json.dumps(docs, ensure_ascii=False), "utf8")
        out[name] = json.loads(cache.read_text("utf8"))
    return out


def dictionary(folder: Path) -> list[tuple[str, int, str]]:
    """jieba 詞典：(詞, 頻率, 詞性)。繁體條目不齊，簡體條目轉成台灣用字補上，結果快取。"""
    cache = folder / "dict-tw.json"
    if not fresh(cache, folder / "dict.txt.big"):
        rows = [p for line in (folder / "dict.txt.big").read_text("utf8").splitlines() if len(p := line.split()) == 3]
        turned = opencc.OpenCC("s2twp").convert("\n".join(w for w, _, _ in rows)).split("\n")
        best: dict[str, tuple[int, str]] = {}
        for (w, n, flag), t in zip(rows, turned):
            for word in {w, t}:
                if int(n) > best.get(word, (0, ""))[0]:
                    best[word] = (int(n), flag)
        cache.write_text(json.dumps([(w, *v) for w, v in best.items()], ensure_ascii=False), "utf8")
    return [tuple(x) for x in json.loads(cache.read_text("utf8"))]


class Words:
    """詞典。姓名若橫跨常用詞（林｜文化），就不是姓名。"""

    def __init__(self, folder: Path, docs: list):
        ours = {*tw.TITLES, *tw.EVERYDAY}
        known = set(ours)
        for name in ("STPhrases", "TWPhrasesIT", "TWPhrasesName", "TWPhrasesOther", "TWPhrases"):
            source = files("opencc") / "dictionary" / f"{name}.txt"
            if source.is_file():
                known |= {w for line in source.read_text("utf8").splitlines() for w in line.split("\t")[1].split(" ")}
        # jieba 把「小姐」這類稱呼也標成人名，另一本詞典有收錄的就當成一般詞
        freq = {w: n for w, n, flag in dictionary(folder) if not flag.startswith("nr") or w in known}
        seen = Counter(w for doc in docs for w, f in doc if not f.startswith("nr"))
        two = {w for w, n in seen.items() if len(w) == 2 and (w in freq or w in known or n >= 3)}
        two |= {w for w, n in freq.items() if len(w) == 2 and n >= 100}
        two |= {w for w in known if len(w) == 2 and (freq.get(w, 0) >= 5 or w in ours)}
        self.pairs = {w for w in two if all(map(is_han, w))} - tw.GIVEN_PAIRS
        every = {w for w in freq.keys() | known if all(map(is_han, w))}
        self.long = sorted(w for w in every if len(w) >= 3 and (freq.get(w, 0) >= 3 or w in seen or w in known))
        # 兩字姓名沒有第三個字可以佐證，凡是詞典有的詞一律排除
        self.heads = {w for w in every if len(w) == 2 and w[0] in SUR}


def candidates(doc, size: int):
    """姓氏開頭的 size 個漢字，連同前後各一字，以及斷詞工具是否認為是人名。"""
    text, marks = "", {}
    for w, flag in doc:
        if flag.startswith("nr") and w[0] in SUR:
            marks[len(text)] = len(w)
        text += w
    for i in range(len(text) - size + 1):
        if text[i] in SUR and all(map(is_han, text[i + 1:i + size])):
            before = text[i - 1] if i and is_han(text[i - 1]) and text[max(0, i - 2):i] not in tw.INTRO else EDGE
            after = text[i + size] if i + size < len(text) and is_han(text[i + size]) else EDGE
            yield (before, text[i:i + size], after), marks.get(i, 0) == size


def synthesize(rng: random.Random, titles: list[str], words: Words) -> list[str]:
    """人工合成姓名：依手寫字表與公開條目的用字頻率逐字獨立抽取，另有一成多任意取自常用字。"""
    hand, half = sorted(set(tw.GIVEN)), SYNTHETIC // 2

    def draw(i: int) -> list[str]:
        mine, theirs = Counter(p[i] for p in tw.GIVEN_PAIRS), Counter(n[i + 1] for n in titles)
        chars = (rng.choices(sorted(theirs), [theirs[c] for c in sorted(theirs)], k=half)
                 + rng.choices(hand, [mine[c] + 0.35 for c in hand], k=half))
        return [rng.choice(BIG5) if rng.random() < 0.12 else c for c in chars]

    surnames = rng.choices(tw.SURNAMES, [1 / (3 + i) for i in range(len(tw.SURNAMES))], k=SYNTHETIC)
    return [s + a + b for s, a, b in zip(surnames, draw(0), draw(1)) if a + b not in words.pairs]


def log_odds(names, others, k: float, keys: set[str]) -> dict[str, float]:
    a, b = Counter(names), Counter(others)
    na, nb = sum(a.values()) + k * len(keys), sum(b.values()) + k * len(keys)
    return {c: math.log((a[c] + k) / na / ((b[c] + k) / nb)) for c in keys}


# ---- 模型 ---------------------------------------------------------------
class Model:
    def __init__(self, size: int, rows: list[tuple[Row, bool]], names: list[str], words: Words, rng: random.Random):
        self.size, self.words = size, words
        real, others = [r for r, name in rows if name], [r for r, name in rows if not name]
        self.fit(real, others, names, rng)
        for cut in (1.5, 1.0, 1.0):     # 斷詞工具漏掉的人名混在反例裡，逐輪挑出來
            score = self.score(others)
            real += [r for r, s in zip(others, score) if s > cut]
            others = [r for r, s in zip(others, score) if s <= cut]
            self.fit(real, others, names, rng)

    def vetoed(self, row: Row) -> bool:
        before, name, after = row
        joined = before + name + after
        if any(joined[i:i + 2] in self.words.pairs for i in range(len(joined) - 1)):
            return True
        return bool(set(name[1:]) & STOP) or (self.size == 2 and name in self.words.heads)

    def fit(self, real, others, names, rng) -> None:
        keys = set(BIG5) | {c for r in others for c in r[1]}
        self.chars = [log_odds([r[1][0] for r in real], [r[1][0] for r in others], 2, SUR)]
        self.chars += [log_odds([n[i] for n in names], [r[1][i] for r in others], 0.5, keys)
                       for i in range(1, self.size)]
        real, others = [r for r in real if not self.vetoed(r)], [r for r in others if not self.vetoed(r)]
        self.around = [self.context([r[i] for r in real], [r[i] for r in others]) for i in (0, 2)]
        places = rng.choices(real, k=len(names))
        made = [r for r in ((p[0], n, p[2]) for p, n in zip(places, names)) if not self.vetoed(r)]
        x, y = np.vstack([self.encode(made), self.encode(others)]), np.r_[np.ones(len(made)), np.zeros(len(others))]
        fitted = LogisticRegression(class_weight="balanced", max_iter=500).fit(x, y)
        self.weight, self.bias = fitted.coef_[0], fitted.intercept_[0]

    @staticmethod
    def context(near, far) -> dict[str, int]:
        """前後一字分三級：1 常在人名旁（含句子邊界）、-1 幾乎不在人名旁、其餘 0。"""
        count, odds = Counter(near) + Counter(far), log_odds(near, far, 2, set(near) | set(far))
        level = {c: 1 if v > 0.5 and count[c] >= 10 else -1 if v < -0.8 and count[c] >= 8 else 0
                 for c, v in odds.items()}
        return {c: v for c, v in level.items() if v and c != EDGE} | {EDGE: 1}

    def encode(self, rows: list[Row]) -> np.ndarray:
        out = []
        for before, name, after in rows:
            x = [max(-4.0, min(3.0, t.get(c, UNSEEN))) for t, c in zip(self.chars, name)]
            for t, c in zip(self.around, (before, after)):
                x += [t.get(c, 0) == -1, t.get(c, 0) == 1]
            out.append(x)
        return np.array(out, float)

    def score(self, rows: list[Row]) -> np.ndarray:
        x = self.encode(rows) @ self.weight + self.bias
        return np.where([self.vetoed(r) for r in rows], -99, x)


class Table:
    """整數化的模型：每個位置一張「字 → 級數」表，級數相加達到 need 即為人名。"""

    def __init__(self, model: Model):
        self.model, self.size = model, model.size
        w = model.weight

        def level(i: int, v: float) -> int:
            return round(w[i] * max(-4.0, min(3.0, v)) / STEP)

        self.default = [level(i, UNSEEN) for i in range(self.size)]
        self.chars = [{c: level(i, v) for c, v in t.items()} for i, t in enumerate(model.chars)]
        self.context = [{-1: round(w[self.size + j] / STEP), 0: 0, 1: round(w[self.size + j + 1] / STEP)} for j in (0, 2)]
        self.need = math.ceil((CUT[self.size] - model.bias) / STEP)

    def level(self, i: int, c: str) -> int:
        return self.chars[i].get(c, self.default[i])

    def best(self, *skip: int) -> int:
        """其餘位置都取最高分時的總和，用來判斷某個組合有沒有可能達標。"""
        return (sum(max(t.values()) for i, t in enumerate(self.chars) if i not in skip)
                + sum(max(c.values()) for c in self.context))

    def predict(self, rows: list[Row]) -> np.ndarray:
        m = self.model
        return np.array([not m.vetoed((b, n, a)) and self.level(self.size - 1, n[-1]) >= FLOOR and self.need <= sum(self.level(i, c) for i, c in enumerate(n))
                         + self.context[0][m.around[0].get(b, 0)] + self.context[1][m.around[1].get(a, 0)]
                         for b, n, a in rows])

    def rules(self) -> list[tuple[int, ...]]:
        """(前文下限, 後文下限, 姓, 名一[, 名二])，各為級數下限；已被其他規則涵蓋的省略。"""
        steps = [sorted(set(t.values()) | {d}) for t, d in zip(self.chars, self.default)]
        found = []
        for b, a, *front in product((-1, 0, 1), (-1, 0, 1), *steps[:-1]):
            left = self.need - self.context[0][b] - self.context[1][a] - sum(front)
            last = next((v for v in steps[-1] if v >= max(left, FLOOR)), None)
            if last is not None:
                found.append((b, a, *front, last))
        return [r for r in found if not any(q != r and all(x <= y for x, y in zip(q, r)) for q in found)]


# ---- 輸出 ---------------------------------------------------------------
def long_words(tables: list[Table], words: Words) -> set[str]:
    """三字以上的詞若被當成姓名（高爾夫、萬紫千紅），把其中不像名字的那兩個字列為排除詞。"""
    three = tables[0]
    rows = [(w[i - 1] if i else EDGE, w[i:i + 3], w[i + 3] if i + 3 < len(w) else EDGE)
            for w in words.long for i in range(len(w) - 2) if w[i] in SUR]
    return {before + name[0] if before != EDGE else name[1:]
            for (before, name, _), hit in zip(rows, three.predict(rows)) if hit} - tw.GIVEN_PAIRS


class Risk:
    """某個常用詞若不排除，預期會造成多少誤遮。字型的規則總數有上限，只能留下最有用的。"""

    def __init__(self, table: Table, others: list[Row], folder: Path, docs: list):
        t, rows = table, rng_sample(others, 40000)
        ctx = [Counter(t.context[j][t.model.around[j].get(r[k], 0)] for r in rows) for j, k in ((0, 0), (1, 2))]
        sur = Counter(t.level(0, r[1][0]) for r in rows)
        head = Counter(t.level(0, r[1][0]) + t.level(1, r[1][1]) for r in rows if r[1][1] not in STOP)
        self.table, self.total = t, len(rows)
        self.given = self.tail_sum(self.mix(self.mix(ctx[0], ctx[1]), sur))
        self.tail = self.tail_sum(self.mix(ctx[0], head))       # 後文未必在人名旁，不加分
        self.freq = Counter({w: n for w, n, _ in dictionary(folder) if len(w) == 2})
        seen = Counter(w for doc in docs for w, _ in doc if len(w) == 2)
        scale = sum(self.freq.values()) / sum(seen.values())
        for w, n in seen.items():       # 台灣用語在詞典裡的頻率偏低，與語料取平均
            self.freq[w] = (self.freq[w] + n * scale) / 2

    @staticmethod
    def mix(a: Counter, b: Counter) -> Counter:
        out: Counter = Counter()
        for (x, n), (y, m) in product(a.items(), b.items()):
            out[x + y] += n * m
        return out

    @staticmethod
    def tail_sum(a: Counter) -> dict[int, float]:
        """分數至少為 v 的比例。"""
        total = sum(a.values())
        return {v: sum(n for x, n in a.items() if x >= v) / total for v in range(-40, 41)}

    def of(self, kind: str, pair: str) -> float:
        t = self.table
        got = t.level(2, pair[0]) if kind == "tail" else t.level(1, pair[0]) + t.level(2, pair[1])
        return (self.freq[pair] + 1) * getattr(self, kind)[max(-40, min(40, t.need - got))]


def rng_sample(items: list, n: int) -> list:
    return random.Random(1).sample(items, min(n, len(items)))


def grouped(items: list[str], key: int) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in items:
        out[p[key]] = out.get(p[key], "") + p[1 - key]
    return out


def pack(tables: dict[str, dict[str, str]], risk: Risk) -> dict[str, dict[str, str]]:
    """最常造成誤遮的字各自一條；其餘每 PACK 個字併成一條，共用後接字，代價是多排除一點。"""
    cost = {(kind, c): sum(risk.of(kind, c + n) for n in nxt) for kind, t in tables.items() for c, nxt in t.items()}
    alone = set(sorted(cost, key=cost.get, reverse=True)[:BUDGET])
    out = {}
    for kind, table in tables.items():
        rest = sorted((c for c in table if (kind, c) not in alone), key=lambda c: (len(table[c]), c))
        out[kind] = {c: nxt for c, nxt in table.items() if (kind, c) in alone}
        for i in range(0, len(rest), PACK):
            some = rest[i:i + PACK]
            out[kind]["".join(some)] = "".join(sorted({n for c in some for n in table[c]}))
    return out


def vetoes(tables: list[Table], words: Words, risk: Risk) -> dict[str, dict[str, str]]:
    """只留下真的可能達標的組合，其餘不必寫進字型。"""
    three, two = tables
    pairs, usable = sorted(words.pairs), lambda c: c not in STOP

    def can(t: Table, *at: tuple[int, str]) -> bool:
        return sum(t.level(i, c) for i, c in at) + t.best(*(i for i, _ in at)) >= t.need

    sur = [p for p in pairs if p[0] in SUR and usable(p[1])]
    given = [p for p in pairs if usable(p[0])]
    keep = {"given": [p for p in given if usable(p[1]) and can(three, (1, p[0]), (2, p[1])) or can(two, (1, p[0]))],
            # 名二本身很像名字時（湯家驊｜因）不套用，否則最後一字會露出來
            "tail": [p for p in given if can(three, (2, p[0])) and three.level(2, p[0]) < CLEAR]}
    packed = pack({k: grouped(v, 0) for k, v in keep.items()}, risk)
    return {
        "VETO_BEFORE": grouped([p for p in pairs if p[1] in SUR and (can(three, (0, p[1])) or can(two, (0, p[1])))], 1),
        "VETO_HEAD": grouped([p for p in sur if can(three, (0, p[0]), (1, p[1])) or can(two, (0, p[0]), (1, p[1]))], 0),
        "VETO_GIVEN": packed["given"],
        "VETO_TAIL": packed["tail"],
        "VETO_SHORT": grouped([w for w in sorted(words.heads) if w not in words.pairs and usable(w[1])
                               and can(two, (0, w[0]), (1, w[1]))], 0),
    }


def export(tables: list[Table], words: Words, risk: Risk, path: Path) -> None:
    lines = ['"""由 tools/train_names.py 產生，請勿手改。只有單字分數與常用詞對，不含任何姓名。"""']

    def by_level(table: dict[str, int], skip: int) -> str:
        groups: dict[int, str] = {}
        for c in sorted(table):
            if table[c] != skip:
                groups[table[c]] = groups.get(table[c], "") + c
        return "{" + ", ".join(f'{k}: "{groups[k]}"' for k in sorted(groups)) + "}"

    for tag, t in zip(("THREE", "TWO"), tables):
        around = [{c: v for c, v in a.items() if c != EDGE} for a in t.model.around]
        lines += ["", f"# {'三' if t.size == 3 else '兩'}字姓名。RULES 每條為 (前文, 後文, 姓, 名…) 的級數下限；LEVELS 依序為姓、名的字，",
                  "# 未列出的字屬於 DEFAULT 那一級；AROUND 為前後文，1 常在人名旁、-1 幾乎不在人名旁",
                  f"{tag}_RULES = [", *(f"    {r}," for r in t.rules()), "]",
                  f"{tag}_DEFAULT = {t.default}",
                  f"{tag}_LEVELS = [", *(f"    {by_level(c, d)}," for c, d in zip(t.chars, t.default)), "]",
                  f"{tag}_AROUND = [", *(f"    {by_level(a, 0)}," for a in around), "]"]
    lines += ["", "# 橫跨常用詞就不是姓名"]
    total = 0
    for name, table in vetoes(tables, words, risk).items():
        total += len(table)
        print(f"  {name} {len(table)} 條")
        lines += [f"{name} = {{", *(f'    "{k}": "{v}",' for k, v in table.items()), "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    print(f"規則 {[len(t.rules()) for t in tables]}，排除詞 {total} 條 → {path.name}")


def report(table: Table, held: dict[str, list], exam: list[str], chars: dict[str, int], rng: random.Random) -> None:
    places = [r for rows in held.values() for r, name in rows if name and (r[0], r[2]) != (EDGE, EDGE)]
    inside = [(p[0], n, p[2]) for n in exam for p in rng.sample(places, 3)]
    alone = [(EDGE, n, EDGE) for n in exam]
    print(f"{table.size} 字：沒看過的人名，句中命中 {table.predict(inside).mean():.0%}、單獨出現 {table.predict(alone).mean():.0%}")
    for source, rows in held.items():
        others = [r for r, name in rows if not name]
        hits = [r for r, hit in zip(others, table.predict(others)) if hit]
        print(f"  {source} 每萬字另打碼 {len(hits) / chars[source] * 1e4:.1f} 處，請抽樣目視：",
              " ".join(f"{b}[{n}]{a}" for b, n, a in rng.sample(hits, min(60, len(hits)))))


def main(folder: Path) -> None:
    docs, rng = load_segments(folder), random.Random(3)
    cut = {k: int(len(d) * (1 - HELD_OUT[k])) for k, d in docs.items()}
    words = Words(folder, [doc for k, d in docs.items() for doc in d[:cut[k]]])
    titles = sorted({n for n in json.loads((folder / "titles.json").read_text("utf8"))
                     if len(n) == 3 and all(map(is_han, n)) and n[0] in SUR})
    rng.shuffle(titles)
    exam = [n for n in titles[1::2] if n[1:] not in tw.GIVEN_PAIRS]
    names = synthesize(rng, titles[::2], words)
    pool = {3: names, 2: [n[0] + rng.choice(n[1:]) for n in names]}
    tables = []
    for size in (3, 2):
        rows = [r for k, d in docs.items() for doc in d[:cut[k]] for r in candidates(doc, size)]
        tables.append(Table(Model(size, rows, pool[size], words, rng)))
    for _ in range(2):
        words.pairs |= long_words(tables, words)
    train = [doc for k, d in docs.items() for doc in d[:cut[k]]]
    others = [r for doc in train for r, name in candidates(doc, 3) if not name]
    export(tables, words, Risk(tables[0], others, folder, train), ROOT / "src" / "data_names.py")
    chars = {k: sum(len(w) for doc in d[cut[k]:] for w, _ in doc) for k, d in docs.items()}
    for t in tables:
        held = {k: [r for doc in d[cut[k]:] for r in candidates(doc, t.size)] for k, d in docs.items()}
        report(t, held, exam if t.size == 3 else [n[0] + n[2] for n in exam if n[0] + n[2] not in words.heads], chars, rng)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
