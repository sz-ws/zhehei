import random
import sys
from pathlib import Path

import pytest
import uharfbuzz as hb

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import data_tw as tw  # noqa: E402
from rules import ID_LETTER_VALUE, ID_WEIGHTS  # noqa: E402
from shaping import runs, shape  # noqa: E402

MASKED = [
    # 身分證、新式居留證
    ("A123456789", "A█████████"),
    ("身分證字號：A123456789", "身分證字號：A█████████"),
    ("a123456789", "a█████████"),
    # 手機、市話
    ("0912-345-678", "0912-███-███"),
    ("0912345678", "0912██████"),
    ("0912 345 678", "0912 ███ ███"),
    ("0912-345678", "0912-██████"),
    ("手機：0912-345-678，請來電", "手機：0912-███-███，請來電"),
    ("+886 912 345 678", "+886 912 ███ ███"),
    ("+886912345678", "+886912██████"),
    ("(02)2345-6789", "(02)████-████"),
    ("（02）2345-6789", "（02）████-████"),
    ("02-2345-6789", "02-████-████"),
    ("02-23456789", "02-████████"),
    ("(04) 2345-6789", "(04) ████-████"),
    ("07-345-6789", "07-███-████"),
    ("049-2345678", "049-███████"),
    ("02-2345-6789#123", "02-████-████#███"),
    ("02-2345-6789 分機 123", "02-████-████ 分機 ███"),
    # 信用卡（公開測試卡號）
    ("4111 1111 1111 1111", "████ ████ ████ 1111"),
    ("4111-1111-1111-1111", "████-████-████-1111"),
    ("5555555555554444", "████████████4444"),
    # 標籤後的號碼、生日
    ("生日：79/05/20", "生日：██/██/██"),
    ("出生日期：民國79年5月20日", "出生日期：民國██年█月██日"),
    ("出生年月日 1990-05-20", "出生年月日 ████-██-██"),
    ("帳號：012-345678901234", "帳號：███-████████████"),
    ("驗證碼：482910", "驗證碼：██████"),
    # 電子郵件
    ("ming@example.com", "████@example.com"),
    ("信箱：wang.hm+tw@example.com.tw", "信箱：██████████@example.com.tw"),
    ("信箱：0912345678@example.com", "信箱：██████████@example.com"),
    # 地址
    ("台北市大安區忠孝東路四段100號5樓之3", "台北市大安區███路█段███號█樓之█"),
    ("新北市板橋區中山路一段100巷5弄3號", "新北市板橋區██路█段███巷█弄█號"),
    ("我住在中山路100號", "我住在██路███號"),
    ("中山路 100 號 5 樓", "██路 ███ 號 █ 樓"),
    ("高雄市苓雅區四維三路2號", "高雄市苓雅區███路█號"),
    ("台中市西屯區台灣大道三段99號", "台中市西屯區███道█段██號"),
    ("台北市信義區市府路1號", "台北市信義區██路█號"),
    ("花蓮縣花蓮市中正路12-3號", "花蓮縣花蓮市██路██-█號"),
    # 姓名：標籤
    ("姓名：陳怡君", "姓名：陳██"),
    ("姓名:李四", "姓名:李█"),
    ("姓名：歐陽娜娜", "姓名：歐陽██"),
    ("姓名：張陳美玉", "姓名：張███"),
    ("姓名：瓦歷斯·諾幹", "姓名：███·██"),
    ("聯絡人：王小明先生", "聯絡人：王██先生"),
    ("聯絡人：李四先生", "聯絡人：李█先生"),
    ("收件人王小明", "收件人王██"),
    # 姓名：稱謂
    ("請陳怡君小姐到二號診間", "請陳██小姐到二號診間"),
    ("昨天李四先生來電", "昨天李█先生來電"),
    ("黃建築師與張大千老師", "黃建築師與張██老師"),
    # 姓名：句中、名單
    ("今天是林志明負責", "今天是林██負責"),
    ("陳怡君、林志明、王小明", "陳██、林██、王██"),
    ("我是蔡佩珊", "我是蔡██"),
]

UNTOUCHED = [
    "A123456788", "AB12345678", "XA1234567890", "B1234",
    "4111 1111 1111 1112", "1234567890123456",
    "統一編號 12345678", "訂單編號 20261224001", "2026/12/24", "2026-12-24", "NT$1,234,567",
    "0800-123-456", "撥打 1922", "撥打 110",
    "林先生您好", "陳小姐", "主任林先生",
    "3號出口", "第12號月台", "12月25號", "中山路二段", "10樓",
    "高雄市", "高中生", "黃金價格", "任何同學", "任何老師", "方便面交", "馬上回覆",
    "成功大學", "安全第一", "連絡資訊", "花蓮縣", "石門水庫", "金門縣", "白天溫度", "高級主任",
    "@username", "https://example.com/a", "版本 1.2.3",
    "遮黑體是一套字型，載入後自動遮蔽個人資料。",
]


@pytest.mark.parametrize("text,expected", MASKED)
def test_masks(text, expected):
    assert shape(text) == expected


@pytest.mark.parametrize("text", UNTOUCHED)
def test_leaves_alone(text):
    assert shape(text) == text


def id_check_digit(letter: str, digits: str) -> str:
    v = ID_LETTER_VALUE[letter]
    total = v // 10 + 9 * (v % 10) + sum(int(d) * w for d, w in zip(digits, ID_WEIGHTS[:8]))
    return str(-total % 10)


def test_id_checksum_agrees_with_reference():
    """隨機合成的字號：正確檢查碼必遮，其餘九種必不遮。"""
    rng = random.Random(886)
    for _ in range(400):
        letter = rng.choice(list(ID_LETTER_VALUE))
        body = rng.choice("1289") + "".join(rng.choices("0123456789", k=7))
        good = id_check_digit(letter, body)
        assert shape(letter + body + good) == letter + "█" * 9
        bad = rng.choice([d for d in "0123456789" if d != good])
        assert shape(letter + body + bad) == letter + body + bad


def luhn_ok(n: str) -> bool:
    return sum(sum(divmod(2 * int(d), 10)) if i % 2 == 0 else int(d) for i, d in enumerate(n)) % 10 == 0


def test_luhn_agrees_with_reference():
    rng = random.Random(16)
    for _ in range(400):
        n = rng.choice("3456") + "".join(rng.choices("0123456789", k=15))
        assert shape(n) == ("█" * 12 + n[-4:] if luhn_ok(n) else n)


def test_styles_are_built_from_masked_output():
    text = "姓名：陳怡君 0912-345-678"
    assert shape(text, "ss01") == "姓名：陳○○ 0912-***-***"
    assert shape(text, "ss02") == "姓名：陳小明 0912-000-000"
    assert shape(text, "ss03") == shape(text, "ss04") == shape(text)
    assert shape(text, reveal=True) == text


def test_no_state_glyph_ever_leaks():
    """隨機拼接字元，任何輸入都不得殘留隱形的暫存字符，未遮部分須與原文一致。"""
    rng = random.Random(7)
    pieces = (list("0123456789") * 3 + list("AaBZ") + list("-－ /.#()@：:，、")
              + list("陳林王高任歐陽小明怡君志市區路段巷弄號樓之府民大道一二三")
              + tw.TITLES + tw.NAME_LABELS + tw.DIGIT_LABELS)
    for _ in range(4000):
        text = "".join(rng.choices(pieces, k=rng.randint(4, 24)))
        got = shape(text)
        assert "�" not in got, text
        assert len(got) == len(text), text
        assert all(g == "█" or g == t for g, t in zip(got.replace("：", ":"), text.replace("：", ":"))), (text, got)


@pytest.mark.parametrize("weight", ["Regular", "Bold"])
@pytest.mark.parametrize("tag,name", [("ss01", "Circle"), ("ss02", "Alias"), ("ss03", "Tile"), ("ss04", "Slim")])
def test_desktop_family_matches_stylistic_set(weight, tag, name):
    """單一樣式的桌面字型，輸出須與主字型開啟對應風格組完全相同。"""
    def glyphs(path, text, feats):
        font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        out = []
        for script, chunk in runs(text):
            buf = hb.Buffer()
            buf.add_str(chunk)
            buf.direction, buf.script, buf.language = "ltr", script, "zh-TW"
            hb.shape(font, buf, feats)
            out += [g.codepoint for g in buf.glyph_infos]
        return out

    main = ROOT / "dist" / f"ZheheiSansTWFull-{weight}.ttf"
    single = ROOT / "dist" / "desktop" / f"ZheheiSansTW{name}-{weight}.ttf"
    if not single.exists():
        pytest.skip("需以 --full 建置")
    for text, _ in MASKED:
        assert glyphs(single, text, {}) == glyphs(main, text, {tag: True}), text
    for text in UNTOUCHED:
        assert glyphs(single, text, {}) == glyphs(main, text, {}), text
