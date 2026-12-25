import random
import sys
from pathlib import Path

import pytest
import uharfbuzz as hb

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
import data_keys as keys  # noqa: E402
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
    ("378282246310005", "███████████0005"),
    ("3782 822463 10005", "████ ██████ █0005"),
    ("3714-496353-98431", "████-██████-█8431"),
    ("30569309025904", "██████████5904"),
    ("3852 000002 3237", "████ ██████ 3237"),
    # 標籤後的卡號：打錯或檢查碼不符也整組遮
    ("卡號：4111 1111 1111 1112", "卡號：████ ████ ████ ████"),
    ("信用卡號 4111-1111-1111-1112", "信用卡號 ████-████-████-████"),
    ("信用卡：4111 1111 1111 1112", "信用卡：████ ████ ████ ████"),
    ("Card number: 4111 1111 1111 1112", "Card number: ████ ████ ████ ████"),
    ("卡號：4111 1111 1111 1111", "卡號：████ ████ ████ 1111"),
    # 有效期限、安全碼
    ("有效期限：12/28", "有效期限：██/██"),
    ("有效期限 12 / 28", "有效期限 ██ / ██"),
    ("有效年月：12/2028", "有效年月：██/████"),
    ("Exp: 01/29", "Exp: ██/██"),
    ("VALID THRU 12/28", "VALID THRU ██/██"),
    ("安全碼：123", "安全碼：███"),
    ("CVV：123", "CVV：███"),
    ("cvc 1234", "cvc ████"),
    ("CVV2: 123", "CVV2: ███"),
    ("4111 1111 1111 1111 12/28 123", "████ ████ ████ 1111 ██/██ ███"),
    ("378282246310005 12/28", "███████████0005 ██/██"),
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
    "4111 1111 1111 1112", "1234567890123456", "378282246310006", "3782 822463 10006", "30569309025905",
    "有效期限：2026/12/31", "有效期限：12/28/2026", "有效期限：3 天", "期限 12/28", "12/28 123", "信用卡 3 張", "信用卡：2 張",
    "安全碼 3 碼", "CVV 3 碼", "安全碼：12345", "CVV", "Expo 12/28", "2026/12/24 1234",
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


# 決策樹：詞表裡沒有的名字（合成），出現在一般句子裡
TREE_NAMES = ["羅翊瑄", "蔡沛蓁", "黃郁翔", "周志翰", "葉秋蓉", "梁詠晴", "朱偉勳", "蘇盈瑩", "范可昕", "江宥勝"]


@pytest.mark.parametrize("context", ["昨天{}去台北開會", "主管把文件交給{}簽名", "{}說明天會到", "記者{}報導"])
@pytest.mark.parametrize("name", TREE_NAMES)
def test_tree_masks_uncommon_names(name, context):
    assert name[1:] not in tw.GIVEN_PAIRS
    assert shape(context.format(name)) == context.format(name[0] + "██")


@pytest.mark.parametrize("text", [
    "萬紫千紅的花園", "江郎才盡", "金枝玉葉", "花團錦簇", "白得發亮", "林志工明天到場", "張文件夾", "高志願服務",
    "黃金時段的廣告", "周年慶優惠", "何時可以領取", "方便的話請回覆", "石化工業", "江南水鄉", "溫和的天氣",
    "高雄市政府", "連假前後", "馬上就到", "於是我們決定", "余額不足", "應該如何申請", "許多人喜歡", "程式設計",
    "華語流行音樂", "林業試驗所", "田園生活", "水電工程行",
])
def test_tree_leaves_everyday_text(text):
    assert shape(text) == text


def fake(n: int, alphabet: str = "abcdEFGH1234") -> str:
    """假金鑰在執行時才拼出來，專案裡不留完整字串，以免觸發金鑰掃描。"""
    return (alphabet * (n // len(alphabet) + 1))[:n]


ALPHABET = {"UPPER": "ABCD2345", "HEX": "abcd1234"}
KEYS = [(p, f) for f in keys.KEY_FORMATS for p in f.prefixes]


@pytest.mark.parametrize("prefix,fmt", KEYS, ids=[p for p, _ in KEYS])
def test_api_key_prefixes(prefix, fmt):
    body = fake(fmt.run, ALPHABET.get(fmt.charset, "abcdEFGH1234"))
    long = body + fake(60, ALPHABET.get(fmt.charset, "abcdEFGH1234"))
    for lead in ("", "KEY=", "金鑰：", "請用 ", '"', "（"):
        assert shape(f"{lead}{prefix}{long} ok") == f"{lead}{prefix}{'█' * len(long)} ok"
    assert shape(prefix + body) == prefix + "█" * len(body)
    assert shape(prefix + body[:8]) == prefix + body[:8]       # 太短，不是金鑰


@pytest.mark.parametrize("text,visible", [
    ("ghs_" + "123456_" + fake(40) + "." + fake(60) + "." + fake(43), 4),
    ("eyJ" + fake(33) + "." + "eyJ" + fake(40) + "." + fake(43), 3),
    ("SG." + fake(22) + "." + fake(43), 3),
    ("xoxb-1111111111-2222222222-" + fake(24), 5),
    ("github_pat_" + fake(22) + "_" + fake(59), 11),
    ("sb_secret_" + fake(22) + "_" + fake(8), 10),
    ("123456789:AA" + fake(33), 10),
    ("OPENAI_API_KEY=" + fake(32), 15),
    ('"api_key": "' + fake(32), 12),
    ("aws_secret_access_key = " + fake(20) + "/" + fake(10) + "+" + fake(8), 24),
    ("Authorization: Bearer " + fake(40), 22),
    ("client_secret: " + fake(30) + "==", 15),
])
def test_api_key_shapes(text, visible):
    assert shape(text) == text[:visible] + "█" * (len(text) - visible)
    assert shape(text + "。") == text[:visible] + "█" * (len(text) - visible) + "。"


def test_webhook_keeps_slashes():
    text = "https://hooks.slack.com/services/" + "T00000000/B00000000/" + fake(24)
    assert shape(text) == "https://hooks.slack.com/services/" + "█" * 9 + "/" + "█" * 9 + "/" + "█" * 24


@pytest.mark.parametrize("text", [
    "sk-learn", "sk-1", "sk-ant-api03-", "scikit-learn", "task-proj-" + fake(40), "disk-" + fake(30), "FAQ." + fake(40),
    "npm_config_registry", "npm_config_registry_authentication_token_value", "hf_hub_download",
    "pk_live_" + fake(24), "pk_test_" + fake(24), "sb_publishable_" + fake(31),
    "token", "token: string", "max_tokens = 4096", "API_KEY=process.env.OPENAI_API_KEY", "password: required",
    "the bearer of this letter", "Asia Pacific", "12:30", "2026-12-25T10:30:00Z", "dapibus",
    "https://sz.ws/zhehei", "git checkout feat/v1.1-cards-keys", "3f2a9c1e", "secret: ask the front desk",
])
def test_ordinary_code_stays_visible(text):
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


@pytest.mark.parametrize("head,length", [("34", 15), ("37", 15), ("36", 14), ("38", 14)])
def test_short_cards_agree_with_luhn(head, length):
    rng = random.Random(length)
    for _ in range(200):
        n = head + "".join(rng.choices("0123456789", k=length - 2))
        good = luhn_ok(n.rjust(16, "0"))
        assert shape(n) == ("█" * (length - 4) + n[-4:] if good else n)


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
