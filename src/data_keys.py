"""API key 的公開格式。只收前綴與長度，不含任何真實金鑰。

格式以各廠商文件為主，文件沒寫長度的，參考 gitleaks 與 trufflehog 的掃描規則（2026-12 查證）。
AN 為英數字，B64U 再加上 _ 與 -。run 是「前綴後面至少連續幾個字元才打碼」，用來避開一般單字。
"""
from __future__ import annotations

from typing import NamedTuple


class KeyFormat(NamedTuple):
    prefixes: tuple[str, ...]
    charset: str            # AN / B64U / UPPER / HEX / URL
    run: int


# 長的前綴排前面。可公開的 pk_live_、sb_publishable_、phc_ 不列入
KEY_FORMATS = (
    KeyFormat(("hooks.slack.com/services/", "discord.com/api/webhooks/"), "URL", 20),
    KeyFormat(("sk-ant-",), "B64U", 24),
    KeyFormat(("sk-proj-", "sk-svcacct-", "sk-admin-"), "B64U", 32),
    KeyFormat(("sk-or-v1-", "lin_api_", "pplx-"), "AN", 32),
    KeyFormat(("github_pat_",), "B64U", 22),
    KeyFormat(("ghp_", "gho_", "ghu_", "ghr_"), "AN", 30),
    KeyFormat(("ghs_",), "B64U", 30),
    KeyFormat(("glpat-", "glrt-", "gldt-", "glptt-"), "B64U", 20),
    KeyFormat(("AIza", "AQ."), "B64U", 30),
    KeyFormat(("GOCSPX-", "ya29."), "B64U", 20),
    KeyFormat(("AKIA", "ASIA"), "UPPER", 16),
    KeyFormat(("sk_live_", "sk_test_", "rk_live_", "rk_test_", "sk_org_live_", "sk_org_test_"), "AN", 16),
    KeyFormat(("whsec_",), "AN", 24),
    KeyFormat(("xoxb-", "xoxp-", "xoxa-", "xoxr-", "xoxs-", "xoxe-", "xoxe.xoxb-", "xoxe.xoxp-", "xapp-"), "B64U", 20),
    KeyFormat(("sb_secret_",), "B64U", 20),
    KeyFormat(("sbp_",), "AN", 32),
    KeyFormat(("cfut_", "cfat_", "cfk_"), "AN", 40),
    KeyFormat(("vcp_", "vci_", "vca_", "vcr_", "vck_"), "AN", 24),
    KeyFormat(("hf_", "npm_"), "AN", 30),
    KeyFormat(("pypi-AgE",), "B64U", 40),
    KeyFormat(("gsk_",), "AN", 40),
    KeyFormat(("xai-",), "B64U", 40),
    KeyFormat(("nvapi-",), "B64U", 40),
    KeyFormat(("r8_",), "AN", 30),
    KeyFormat(("ntn_",), "AN", 32),
    KeyFormat(("figd_",), "B64U", 32),
    KeyFormat(("dop_v1_",), "HEX", 40),
    KeyFormat(("shpat_", "shpss_", "shpca_", "dapi"), "HEX", 32),
    KeyFormat(("SG.",), "B64U", 20),
    KeyFormat(("eyJ",), "B64U", 24),
    KeyFormat(("sk-",), "AN", 20),            # DeepSeek、舊版 OpenAI；sk-learn 不足 20 碼
)

# 沒有固定前綴的金鑰（AWS secret、Azure、LINE）只能靠名稱判斷，須有 = 或 :
KEY_LABELS = ("api_key", "api-key", "api key", "apikey", "secret", "secret_key", "secret_access_key",
              "client_secret", "access_token", "auth_token", "token", "password", "passwd", "accountkey")
KEY_LABEL_RUN = 16
BEARER_RUN = 20
