"""报告数字一致性校验：报告里的数字必须来自注册表（证据库/计算结果）或显式静态口径白名单。"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

EVIDENCE_ID_RE = re.compile(r"EV-[0-9A-Z]{6,}")
NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def normalize_token(token: str) -> str:
    return token.replace(",", "").lstrip("-")


def extract_numeric_tokens(text: str) -> list[str]:
    cleaned = EVIDENCE_ID_RE.sub(" ", text)
    tokens: list[str] = []
    for match in NUMBER_RE.finditer(cleaned):
        token = normalize_token(match.group(0))
        if token and token != ".":
            tokens.append(token)
    return tokens


class NumberRegistry:
    """报告生成时的数字注册表：动态数字登记 → 生成后逐一比对。"""

    def __init__(self) -> None:
        self.registered: Counter[str] = Counter()
        self.whitelist: Counter[str] = Counter()
        self.required: list[dict[str, str]] = []

    def number(self, value: float, decimals: int = 0) -> str:
        text = f"{value:,.{decimals}f}"
        token = normalize_token(text)
        self.registered[token] += 1
        return text

    def static(self, text: str) -> str:
        """登记静态说明文本（口径、免责声明、画像规则文案等）中出现的数字。"""
        for token in extract_numeric_tokens(text):
            self.whitelist[token] += 1
        return text

    def require(self, key: str, token_text: str, evidence_id: str) -> None:
        self.required.append(
            {
                "key": key,
                "token": normalize_token(token_text),
                "evidence_id": evidence_id,
            }
        )

    def manifest(self) -> dict[str, Any]:
        return {
            "registered": sorted(self.registered),
            "whitelist": sorted(self.whitelist),
            "required": list(self.required),
            "registry_count": len(self.registered),
            "whitelist_count": len(self.whitelist),
        }


def check_report_text(text: str, manifest: dict[str, Any]) -> dict[str, Any]:
    tokens = extract_numeric_tokens(text)
    registered = set(manifest.get("registered", []))
    whitelist = set(manifest.get("whitelist", []))
    unmatched = sorted({tok for tok in tokens if tok not in registered and tok not in whitelist})

    missing_required: list[dict[str, Any]] = []
    token_set = set(tokens)
    for req in manifest.get("required", []):
        if req.get("evidence_id") not in text or req.get("token") not in token_set:
            missing_required.append(req)

    passed = not unmatched and not missing_required
    return {
        "passed": passed,
        "checked_count": len(tokens),
        "unique_count": len(token_set),
        "unmatched": unmatched,
        "missing_required": missing_required,
        "registry_count": int(manifest.get("registry_count", len(registered))),
        "whitelist_count": int(manifest.get("whitelist_count", len(whitelist))),
        "required_count": len(manifest.get("required", [])),
    }
