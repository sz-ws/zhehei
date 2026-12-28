<div align="center">

<img src="docs/hero.png" width="860" alt="一盤活字：「陳」之後是兩顆實心黑字塊，後排是 0912 與三顆黑字塊">

# 遮黑體 Zhehei Sans TW

**會自行打碼的中文字型。** 換上字型，姓名、身分證字號、手機、地址、信用卡與 API key 即顯示為黑條。無需 JavaScript。

[下載](#下載) · [使用](#使用) · [可變軸](#可變軸) · [自訂圖形](#自訂圖形) · [限制](#限制) · [English](#english)

<img src="docs/typing.gif" width="860" alt="同一段字同步輸入：上半一般顯示，下半遮黑體將名字、身分證字號、手機與地址換成黑條">

</div>

> [!IMPORTANT]
> 遮蔽只在畫面上。複製、朗讀、網頁原始碼與 PDF 文字層仍是原文，不可取代資料端的去識別化。

## 打碼項目

| 類型 | 原文 | 顯示 | 判斷方式 |
|---|---|---|---|
| 身分證、新式居留證 | A123456789 | A▇▇▇▇▇▇▇▇▇ | 驗算檢查碼，不符者照常顯示 |
| 信用卡 | 4111 1111 1111 1111 | ▇▇▇▇ ▇▇▇▇ ▇▇▇▇ 1111 | 16、15、14 碼，驗算 Luhn 檢查碼。前方有「卡號」時免驗算 |
| 有效期限、安全碼 | 有效期限：12/28 | 有效期限：▇▇/▇▇ | 依前方標籤，或緊接在卡號之後 |
| 手機、市話 | 0912-345-678 | 0912-▇▇▇-▇▇▇ | 含 +886、分機 |
| 地址 | 平安路二段100號5樓 | ▇▇路▇段▇▇▇號▇樓 | 路段巷弄號樓 |
| 姓名 | 陳怡君 | 陳▇▇ | 標籤、稱謂、名單、高頻名字，其餘逐字計分。含複姓與兩字姓名 |
| 生日、帳號、驗證碼 | 生日：79/05/20 | 生日：▇▇/▇▇/▇▇ | 依前方標籤 |
| 電子郵件 | chen@example.com | ▇▇▇▇@example.com | 保留網域 |
| API key | sk-ant-（其後 24 碼以上） | sk-ant-▇▇▇▇▇▇▇▇ | 依各廠商的固定開頭，保留開頭 |

訂單編號、統一編號、日期、「高雄市」「黃金價格」照常顯示。

<img src="docs/context.png" width="860" alt="左欄打碼：林先生、身分證、手機、地址；右欄照常顯示：高雄市政府、檢查碼不符的編號、訂單編號、黃金價格">

### 姓名命中率

<img src="docs/accuracy.png" width="430" alt="姓名命中率長條圖，1.1 版與 1.2 版對照：三字姓名 65% 增為 87%，兩字姓名 2% 增為 82%，複姓 15% 增為 87%">

以 1,365 個訓練時沒看過的公開人名套入維基百科的句子測試，前後沒有「姓名：」等標籤。複姓一列是複姓加上同一批名字。前方有標籤或後方有稱謂時，1.1 版即已近乎全部打碼。

命中率提高，誤遮也變多：日常對話每萬字由 0.7 處增為 3.1 處，多半是外國譯名，例如「羅納德」。

### 手動標記

<img src="docs/marks.png" width="430" alt="手動標記示範：##阿寶## 顯示為黑條，#!陳怡君 照常顯示，符號都不顯示">

字型判斷不出來的內容，例如綽號、英文名、公司名，可在文字裡加符號指定。符號須緊貼文字，全形半形皆可，生效後不顯示。

| 寫法 | 效果 | 顯示 |
|---|---|---|
| `##阿寶##` | 強制打碼，最多 30 字 | ▇▇ |
| `#!陳怡君` | 緊接的姓名、號碼、信箱或地址不打碼 | 陳怡君 |
| `身分證 #!A123456789!#` | 中文後面接英文字母開頭的內容，結尾另加 `!#` | 身分證 A123456789 |

- 符號仍留在原文，複製或換成其他字型時會出現。
- `## 標題` 這類 Markdown 語法有空格，照常顯示。
- 瀏覽器將中文與英文分段排版，跨段的符號互相看不到，因此有以下限制：
  - 一組 `##` 內請勿中英混寫，應分開標記，例如 `##Kevin####小林##。`。
  - 前面是英文、後面以中文結尾時，最後的 `##` 之後須再接標點或文字，例如 `OK ##小林##。`，否則不會打碼。
  - 行內只有單獨一組 `##` 時，前面的文字可能整段打碼；位於行末則符號不顯示。
  - 英文後面的中文姓名無法以 `#!` 取消。
- `#!` 遇標點，或「住、在」等字為止。姓名後面直接接地址時，請以標點隔開，否則地址也可能照常顯示。

### API key

共 68 種開頭，格式以各廠商文件為主，文件沒寫長度的參考 gitleaks 與 trufflehog，列於 `src/data_keys.py`：

- AI：OpenAI、Anthropic、Google、OpenRouter、Groq、xAI、NVIDIA、Hugging Face、Replicate、Perplexity
- 程式碼與套件：GitHub、GitLab、npm、PyPI
- 雲端與資料庫：AWS、Cloudflare、Vercel、Supabase、DigitalOcean、Databricks
- 金流、通訊與其他：Stripe、Shopify、Slack、Discord、Telegram、SendGrid、Notion、Figma、Linear、JWT

沒有固定開頭的金鑰，前方須有 `api_key=`、`token:`、`password=`、`Bearer` 等英文名稱，且值的開頭須有連續 16 個以上的英數字、`_` 或 `-`（`Bearer` 後須 20 個）才會打碼。較短的密碼，或前段含 `/ + . ! @` 等符號的值，例如部分 AWS secret，整組照常顯示。`pk_live_` 等可公開的金鑰照常顯示。

## 下載

| 檔案 | 適用 |
|---|---|
| `dist/ZheheiSansTW-VF.ttf` | 可變字型，含所有字重、字寬與五種樣式，建議安裝 |
| `dist/ZheheiSansTWFull-*.woff2` | 網頁用，Regular 與 Bold，搭配 `zhehei.css` |
| `dist/ZheheiSansTW-*.woff2` | 網頁精簡版，僅常用字。姓名含次常用字時會漏遮，勿用於敏感資料 |
| [Releases](https://github.com/sz-ws/zhehei/releases/latest) 的 `desktop.zip` | 全部桌面字型。`variable` 是可變字型，`static` 供不支援可變字型的軟體使用，每種樣式各一家族 |

## 使用

```html
<link rel="stylesheet" href="dist/zhehei.css">

<td class="zhehei">陳怡君 0912-345-678</td>
<p class="zhehei-prose zhehei-circle">昨天林志明先生來電。</p>
```

欄位與號碼用 `zhehei`（不折行），內文用 `zhehei-prose`（只在標點與空格折行）。

| 樣式 | 效果 | class | `MASK` 軸 | 風格組 |
|---|---|---|---|---|
| 墨條 | 陳▇▇ | 預設 | 0 | 預設 |
| 字塊 | 陳■■ | `zhehei-tile` | 1 | `ss03` |
| 細條 | 陳━━ | `zhehei-slim` | 2 | `ss04` |
| 圈號 | 陳○○ | `zhehei-circle` | 3 | `ss01` |
| 化名 | 陳小明 | `zhehei-alias` | 4 | `ss02` |

<img src="docs/styles.png" width="430" alt="五種遮蔽樣式的實際顯示">

顯示原文：`font-feature-settings: "rlig" 0`。

## 可變軸

<img src="docs/axes.gif" width="860" alt="依序調整打碼樣式、字重、字寬與漢字字距">

| 軸 | 範圍 | 預設 | 說明 |
|---|---|---|---|
| `MASK` | 0–4 | 0 | 打碼樣式，依序為墨條、字塊、細條、圈號、化名 |
| `wght` | 200–900 | 400 | 字重 |
| `wdth` | 75–125 | 100 | 字寬 |
| `IDSP` | 0–500 | 0 | 漢字字距，以千分之一字身為單位 |

```css
.name { font-variation-settings: "MASK" 3, "wght" 600, "wdth" 90; }
```

字型選單內另有 35 個預設項目，命名為 `[樣式] [字重]`，墨條省略樣式名：

- 樣式：`Tile` 字塊、`Slim` 細條、`Circle` 圈號、`Alias` 化名
- 字重：`ExtraLight` 200、`Light` 300、`Regular` 400、`Medium` 500、`SemiBold` 600、`Bold` 700、`Heavy` 900
- 例：`Bold`、`Tile Regular`、`Alias Medium`

## 自訂圖形

墨條可換成自己的圖案，或字型內的任一個字。直接修改現成的字型，約 15 秒，不需底字，也不必重新建置。

<img src="docs/covers.png" width="860" alt="同一段姓名與手機，依序以墨條、貓掌、塗鴉、「喵」字打碼">

```bash
pip install -r requirements.txt
python cover.py covers/paw.svg          # 用 SVG
python cover.py 喵 --name Meow          # 用一個字
```

完成的字型在 `dist/custom/`，家族名稱另外加上 `Paw`、`Meow`，可與原版同時安裝。

- SVG 須為單色外框。線條與文字請先轉為外框，群組請先合併成路徑。
- 圖案等比縮放至一個字的大小，每個打碼的字各放一個；數字較窄，圖案隨之縮小。
- 只取代墨條，其餘四種樣式不變。打碼規則與字寬也不變。
- 鏤空或太細的圖案不影響安全性：原字已換掉，不是蓋在下面。
- 網頁用可加 `--font dist/ZheheiSansTWFull-Regular.woff2`，輸出同為 woff2。`zhehei.css` 的 `@font-face` 須改指向新檔。

## 限制

- 身分證字號、手機、地址須輸入完整才會打碼，輸入途中照常顯示。錄影或分享螢幕時，請貼上整段文字，避免逐字輸入。
- 網頁字型下載完成前，或下載失敗時，瀏覽器會以備用字型顯示原文。敏感頁面請待 `document.fonts.load()` 完成再顯示內容。
- 規則逐行運作。姓名或號碼在中間折行時，該處不會遮蔽。API key 較長，又常在連字號處折行，一折行整組都可能照常顯示，請務必用不折行的 `zhehei`。
- 漢字與英文字母分段處理。「API 金鑰：」後方若是沒有固定開頭的英數字，不會打碼。
- 句中姓名若無標籤、稱謂或引導字，詞表內約 1,250 個高頻名字會打碼，其他名字逐字計分，以訓練時沒看過的公開人名套入維基百科句子測試，三字姓名約 87%、兩字姓名約 82% 會打碼（完整版字型）。同一個名字換了前後文，結果可能不同。少數普通詞語與外國譯名會誤判為姓名。
- 名字恰好是常用詞，或與後面的字連成詞時，可能漏遮，例如「王明說明天會到」的「明說」。
- 收錄 Unicode 基本漢字 20,992 字，不含擴充區罕用字。缺字時改用備用字型顯示，該處不會打碼。請勿以 `unicode-range` 切割字型。
- canvas 須設定 `ctx.textRendering = "optimizeLegibility"`。
- 直排時墨條不相連。由遮蔽長度仍可推知字數。
- 長度或格式不符的 API key 與密碼不會打碼，分享前請目視確認。
- 未處理車牌、13 碼與 19 碼卡號、英文姓名、護照的英文字母、舊式居留證。

## 原理

<img src="docs/logic.png" width="430" alt="連字與遮蔽規則：f 接 i 換成 fi；標籤接姓氏，其後換成黑塊"> <img src="docs/checksum.png" width="430" alt="身分證字號的編碼規則：最後一碼是檢查碼，總和除以 10 餘 0 才符合">

規則寫在 OpenType 的 GSUB 表，由排版引擎執行。身分證字號的最後一碼是檢查碼，由前面九碼算出。驗算以一部 10 個狀態的狀態機完成：逐位將「數字＋累計餘數」替換為暫存字符，末位餘數為 0 則遮蔽，否則還原。信用卡的 Luhn 檢查碼也用同樣的方法驗算。

句中較少見的姓名以計分判斷。每個字依「多像名字」給一個整數分數，姓、名與前後文的分數相加，達到門檻即打碼。字型不會加法，因此先把所有剛好達標的組合列完，各寫成一條比對規則，並排除橫跨常用詞的組合，例如「林｜文化」。姓氏越明確，名字的字越少見也能達標，所以罕見字組成的名字也能打碼。分數由 `tools/train_names.py` 訓練，材料是中文維基百科的隨機條目、公開人物條目的用字頻率，以及 [Common Voice](https://github.com/common-voice/common-voice) 的台灣中文語句（CC0），常用詞參考 jieba（MIT）與 OpenCC（Apache-2.0）的詞典。訓練用的姓名為隨機合成，專案與字型都不含真實姓名清單。其餘詞表與規則全部手寫。

遮蔽圖形的尺寸於建置時量自底字：墨條貼齊大寫字高，字塊取「國」的外框，圈號取「一」的粗細，並隨字重與字寬變化。

## 建置

```bash
pip install -r requirements.txt
python build.py ZevHeiTC-N-VF.ttf
pytest tests && python tests/measure.py
```

底字 `ZevHeiTC-N-VF.ttf` 請自[宙黑體](https://github.com/chiron-fonts/zev-hei-tc)下載。目前的檔案以 SHA-256 `93c83375335bb43cc4846e862d60f8136feb3467a54f730aa2ebd025f36bfcbd` 的版本建置。

## 致謝與授權

修改自 Tamcy 的[宙黑體 Zev Hei TC](https://github.com/chiron-fonts/zev-hei-tc)，其中含思源黑體與 Mona Sans。構想參考 Cloaked Sans PII。

`dist/` 與 Releases 內的字型採 [SIL OFL 1.1](dist/OFL.txt)，自行修改後的字型亦須沿用 OFL。其餘程式碼採 [MIT](LICENSE)。

## English

Zhehei Sans TW is a Traditional Chinese font that masks Taiwanese personal data as it renders: names, national IDs (checksum-verified), phone numbers, addresses, payment cards (number, expiry date and security code), emails and API keys with known prefixes from about 30 vendors. Short passwords and keys in other formats stay visible, so check before you share. The rules live in the font's GSUB table, so no script is needed. It changes only what is drawn; the underlying text stays intact, so it does not replace real redaction. Numbers and addresses are masked once complete, so digits stay visible while they are being typed. In running text without a label or title, about 1,250 common given names are recognised, and a small scoring model compiled into the font catches most of the rest, including compound surnames and two-character names. Wrap anything else in `##…##` to force a mask, or put `#!` directly before something to leave it visible; a value that wraps across lines is not masked, so keep long API keys on one line; and the original text shows until the web font has loaded. To use your own cover instead of the black bar, run `python cover.py your.svg`, or pass a single character. Based on Zev Hei TC. The fonts are licensed under the OFL 1.1, the code under MIT.
