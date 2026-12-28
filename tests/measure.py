"""誤遮率與漏遮率。詞庫：opencc 的繁體詞組；姓名：由詞表外的字隨機合成。"""
import random
import sys
from collections import Counter
from importlib.resources import files
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import data_tw as tw  # noqa: E402
from shaping import shape  # noqa: E402

words = set()
for line in (files("opencc") / "dictionary" / "STPhrases.txt").read_text("utf8").splitlines():
    words |= {w for w in line.split("\t")[1].split(" ") if 2 <= len(w) <= 6}
words = sorted(words)
for label, wrap in (("獨立詞", "{}"), ("句中", "這裡的{}已經處理"), ("句首", "{}是什麼")):
    hits = [w for w in words if "█" in shape(wrap.format(w))]
    print(f"{label}：{len(hits)}/{len(words)} = {len(hits) / len(words):.2%}", *random.Random(1).sample(hits, min(60, len(hits))))
    if "-v" in sys.argv:
        print(Counter(w[0] for w in hits).most_common(40))

rng = random.Random(42)
common = sorted(tw.GIVEN_PAIRS)
given = sorted(set(tw.GIVEN))
rare = [bytes([h, l]).decode("big5", "ignore") for h in range(0xC9, 0xF9) for l in [*range(0x40, 0x7F), *range(0xA1, 0xFF)]]
rare = [c for c in rare if len(c) == 1 and c not in tw.GIVEN]  # Big5 次常用字
sets = {
    "高頻名字": lambda: rng.choice(tw.COMMON_SURNAMES) + rng.choice(common),
    "名用字隨機組合": lambda: rng.choice(tw.COMMON_SURNAMES) + "".join(rng.sample(given, 2)),
    "含次常用字": lambda: rng.choice(tw.COMMON_SURNAMES) + rng.choice(given) + rng.choice(rare),
}
two = sorted({p[1] for p in tw.GIVEN_PAIRS})
sets |= {
    "複姓": lambda: rng.choice(tw.COMPOUND_SURNAMES) + "".join(rng.sample(given, 2)),
    "兩字姓名": lambda: rng.choice(tw.COMMON_SURNAMES) + rng.choice(two),
}
contexts = {"標籤：": "姓名：{}", "稱謂": "請{}小姐過來", "名單": "{}、", "我是": "我是{}，", "純句中": "昨天{}去台北開會"}
for sname, gen in sets.items():
    row = []
    for cname, ctx in contexts.items():
        names = [gen() for _ in range(600)]
        ok = sum(("█" if len(n) == 2 else "██") in shape(ctx.format(n)) for n in names)
        row.append(f"{cname} {ok / 6:.0f}%")
    print(sname, " | ".join(row))
