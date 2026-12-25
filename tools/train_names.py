"""訓練「句中人名」決策樹，輸出 src/data_names.py。

用法：python tools/train_names.py <articles.json> <titles.json>
  articles.json  [[標題, 內文], …]，一般文章（目前用中文維基百科 2023-11 的隨機條目，經 OpenCC 轉為台灣用字）
  titles.json    [人名, …]，一半只拿來統計名字常用哪些字，另一半計分；兩者都不寫進字型或專案

字型沒有乘法也沒有加法，只能比對「這個字屬於哪一類」。所以每個字先換算成分數，樹再依分數分岔；
樹限定為單調（分數越高越像人名），因此每片「是人名」的葉子都只有下限，剛好等於一條 GSUB 規則。
"""
from __future__ import annotations

import json
import math
import random
import re
import sys
from collections import Counter
from importlib.resources import files
from pathlib import Path

import numpy as np
import opencc
from sklearn.tree import DecisionTreeClassifier

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))
import data_tw as tw  # noqa: E402

SUR, SYNTHETIC, THRESHOLD = set(tw.SURNAMES), 60000, 0.7
EDGE = "·"      # 非漢字或句子邊界


def is_han(c: str) -> bool:
    return "\u4e00" <= c <= "\u9fff"


def ctx(c: str) -> str:
    return c if is_han(c) else EDGE


def candidates(text: str):
    """姓氏開頭的三個漢字，連同前後各一字。"""
    for i in range(len(text) - 2):
        if text[i] in SUR and is_han(text[i + 1]) and is_han(text[i + 2]):
            yield (text[i - 1] if i else EDGE, text[i:i + 3], text[i + 3] if i + 3 < len(text) else EDGE)


def dictionary_words() -> set[str]:
    phrases = (files("opencc") / "dictionary" / "STPhrases.txt").read_text("utf8").splitlines()
    return {w for line in phrases for w in line.split("\t")[1].split(" ")}


def common_pairs(texts: list[str]) -> set[str]:
    """常連在一起的兩個字。姓名若橫跨常用詞（林｜文化），就不是姓名。"""
    one, two = Counter(), Counter()
    for t in texts:
        one.update(c for c in t if is_han(c))
        two.update(a + b for a, b in zip(t, t[1:]) if is_han(a) and is_han(b))
    total = sum(one.values())
    known = {w for w in dictionary_words() if len(w) == 2}
    return {p for p, n in two.items() if n >= 60 or (p in known and n >= 2)
            or (n >= 6 and n * total / (one[p[0]] * one[p[1]] + 1) > 8)}


def idiom_pairs(model: Model) -> set[str]:
    """成語等四字以上的詞若被當成姓名（萬紫千紅），把其中不像名字的那兩個字列為常用詞。"""
    rows = [c for w in sorted(dictionary_words()) if len(w) >= 4 for c in candidates(w)]
    return {before + name[0] if before != EDGE else name[1:]
            for (before, name, _), hit in zip(rows, model.predict(rows)) if hit}


def log_odds(names, others, k: float = 1.0, prior: float = 0.3) -> dict[str, float]:
    a, b = Counter(names), Counter(others)
    keys = set(a) | set(b)
    na, nb = sum(a.values()) + k * prior * len(keys), sum(b.values()) + k * len(keys)
    return {c: math.log((a[c] + k * prior) / na / ((b[c] + k) / nb)) for c in keys}


def synthesize(rng: random.Random, titles: list[str]) -> list[str]:
    """人工合成姓名：一半依手寫字表，一半依公開條目的用字頻率，逐字獨立抽取。"""
    hand = sorted(set(tw.GIVEN))
    h1, h2 = Counter(p[0] for p in tw.GIVEN_PAIRS), Counter(p[1] for p in tw.GIVEN_PAIRS)
    t1, t2 = Counter(n[1] for n in titles), Counter(n[2] for n in titles)
    half = SYNTHETIC // 2

    def draw(hand_count, title_count):
        return (rng.choices(sorted(title_count), [title_count[c] for c in sorted(title_count)], k=half)
                + rng.choices(hand, [hand_count[c] + 0.35 for c in hand], k=half))

    surnames = rng.choices(tw.SURNAMES, [1 / (3 + i) for i in range(len(tw.SURNAMES))], k=SYNTHETIC)
    made = zip(surnames, draw(h1, t1), draw(h2, t2))
    return [s + a + b for s, a, b in made if a + b not in tw.GIVEN_PAIRS]


class Model:
    def __init__(self, texts: list[str], titles: list[str], rng: random.Random):
        self.pairs = common_pairs(texts)
        others = [c for t in texts for c in candidates(t)]
        names = synthesize(rng, titles)
        self.fit_scores(names, others, [])
        # 一般文章裡本來就有人名。先訓一棵粗的樹，把很像人名的從反例拿掉，順便學人名的前後文
        rough = self.fit_tree([(EDGE, n, EDGE) for n in names], others, {0: 6, 1: 1})
        score = rough.predict_proba(self.encode(others)[0])[:, 1]
        likely = [c for c, p in zip(others, score) if p >= 0.8 and not self.crosses_word(*c)]
        keep = set(likely)
        others = [c for c in others if c not in keep]
        self.fit_scores(names, others, likely)
        places = rng.choices(likely, k=len(names))
        self.tree = self.fit_tree([(p[0], n, p[2]) for n, p in zip(names, places)], others, {0: 6, 1: 1})

    def fit_scores(self, names, others, likely) -> None:
        self.score = [log_odds([n[i] for n in names], [n[i] for _, n, _ in others]) for i in range(3)]
        self.before, self.after = (self.context(likely, others, i) for i in (0, 2))

    @staticmethod
    def context(likely, others, i: int) -> dict[str, int]:
        """前後一字分三級：1 常在人名旁、-1 幾乎不在人名旁、其餘 0。"""
        if not likely:
            return {}
        a, b = [ctx(c[i]) for c in likely], [ctx(c[i]) for c in others]
        count, odds = Counter(a + b), log_odds(a, b, 3)
        level = {c: 1 if v > 0.4 and count[c] >= 12 else -1 if v < -1.1 and count[c] >= 6 else 0
                 for c, v in odds.items() if c != EDGE}
        return {c: v for c, v in level.items() if v}

    def crosses_word(self, before: str, name: str, after: str) -> bool:
        return any(p in self.pairs for p in (name[1:], name[:2], name[2] + after, before + name[0]))

    def encode(self, rows) -> tuple[np.ndarray, np.ndarray]:
        x = [[*(s.get(c, -9) for s, c in zip(self.score, n)), self.before.get(p, 0), self.after.get(q, 0)]
             for p, n, q in rows]
        return np.array(x, float), np.array([self.crosses_word(*r) for r in rows])

    def fit_tree(self, names, others, weight) -> DecisionTreeClassifier:
        (xn, vn), (xo, vo) = self.encode(names), self.encode(others)
        x = np.vstack([xn[~vn], xo[~vo]])
        y = np.r_[np.ones((~vn).sum()), np.zeros((~vo).sum())]
        return DecisionTreeClassifier(max_depth=4, min_samples_leaf=60, class_weight=weight, random_state=0,
                                      monotonic_cst=[1] * 5).fit(x, y)

    def predict(self, rows) -> np.ndarray:
        x, veto = self.encode(rows)
        return (self.tree.predict_proba(x)[:, 1] >= THRESHOLD) & ~veto

    def leaves(self) -> list[tuple[float, ...]]:
        """「是人名」的葉子，各以五個下限表示；被其他葉子涵蓋的省略。"""
        t, found = self.tree.tree_, []

        def walk(node: int, low: tuple[float, ...]) -> None:
            if t.children_left[node] < 0:
                value = t.value[node][0]
                if value[1] / value.sum() >= THRESHOLD:
                    found.append(low)
                return
            f, cut = t.feature[node], t.threshold[node]
            walk(t.children_left[node], low)
            walk(t.children_right[node], low[:f] + (max(low[f], cut),) + low[f + 1:])

        walk(0, (-8.0, -8.0, -8.0, -1.0, -1.0))
        return [a for a in found if not any(b != a and all(y <= x for x, y in zip(a, b)) for b in found)]


def export(model: Model, path: Path) -> None:
    leaves = model.leaves()
    level = lambda v: -1 if v <= -1 else 0 if v < 0 else 1  # noqa: E731
    rules, need = [], [set(), set(), set()]
    for leaf in leaves:
        sets = ["".join(sorted(c for c, v in s.items() if v > low)) for s, low in zip(model.score, leaf)]
        sets[0] = "".join(c for c in sets[0] if c in SUR)
        for n, chars in zip(need, sets):
            n.update(chars)
        rules.append((*sets, level(leaf[3]), level(leaf[4])))
    s, a, b = need
    pairs = model.pairs
    veto = {"VETO_GIVEN": [p for p in pairs if p[0] in a and p[1] in b],
            "VETO_HEAD": [p for p in pairs if p[0] in s and p[1] in a],
            "VETO_TAIL": [p for p in pairs if p[0] in b],
            "VETO_BEFORE": [p for p in pairs if p[1] in s]}

    def grouped(items: list[str], key: int) -> dict[str, str]:
        out: dict[str, str] = {}
        for p in sorted(items):
            out[p[key]] = out.get(p[key], "") + p[1 - key]
        return out

    lines = ['"""由 tools/train_names.py 產生，請勿手改。只有單字分類與常用詞對，不含任何姓名。"""', "",
             "# 每條規則一片葉子：(姓, 名一, 名二, 前文下限, 後文下限)；下限 -1 不限、0 排除、1 必須是常見前後文",
             "RULES = [", *(f"    {r!r}," for r in rules), "]", ""]
    for name, table in (("BEFORE", model.before), ("AFTER", model.after)):
        for tag, v in (("GOOD", 1), ("BAD", -1)):
            lines.append(f'{name}_{tag} = "{"".join(sorted(c for c, x in table.items() if x == v))}"')
    lines += ["", "# 橫跨常用詞就不是姓名"]
    for name, items in veto.items():
        table = grouped(items, 1 if name == "VETO_BEFORE" else 0)
        lines += [f"{name} = {{", *(f'    "{k}": "{v}",' for k, v in table.items()), "}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    print(f"規則 {len(rules)} 條，常用詞對 {sum(map(len, veto.values()))} 組 → {path.name}")


def main(articles: str, names: str) -> None:
    to_tw = opencc.OpenCC("s2twp").convert
    rng = random.Random(3)
    texts = [to_tw(body) for _, body in json.loads(Path(articles).read_text("utf8"))]
    titles = sorted({n for n in map(to_tw, json.loads(Path(names).read_text("utf8")))
                     if len(n) == 3 and all(map(is_han, n)) and n[0] in SUR})
    rng.shuffle(texts)
    rng.shuffle(titles)
    cut = int(len(texts) * 0.6)
    model = Model(texts[:cut], titles[::2], rng)
    model.pairs |= idiom_pairs(model)
    export(model, ROOT / "src" / "data_names.py")

    held = [c for t in texts[cut:] for c in candidates(t) if c[1][1:] not in tw.GIVEN_PAIRS]
    hits = [c for c, ok in zip(held, model.predict(held)) if ok]
    exam = [(p[0], n, p[2]) for n in titles[1::2] if n[1:] not in tw.GIVEN_PAIRS for p in rng.sample(hits, 3)]
    chars = sum(map(len, texts[cut:]))
    print(f"沒看過的人名命中 {model.predict(exam).mean():.1%}；沒看過的文章每萬字命中 {len(hits) / chars * 1e4:.1f} 處，"
          "多數是文章裡真的人名，請抽樣目視：")
    print("、".join(sorted({c[1] for c in rng.sample(hits, 60)})))


if __name__ == "__main__":
    main(*sys.argv[1:3])
