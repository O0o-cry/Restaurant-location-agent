"""阶段二配置加载：所有公式假设、权重、阈值、工作流限制均来自 data/*.json，不硬编码在 prompt。"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from restaurant_roi.config import DATA_DIR

ENGINE_CONFIG_FILE = "engine_config.json"
TOOL_REGISTRY_FILE = "tool_registry.json"


@lru_cache
def load_engine_config() -> dict[str, Any]:
    return json.loads((DATA_DIR / ENGINE_CONFIG_FILE).read_text(encoding="utf-8"))


@lru_cache
def load_tool_registry_config() -> dict[str, Any]:
    return json.loads((DATA_DIR / TOOL_REGISTRY_FILE).read_text(encoding="utf-8"))


def config_version() -> str:
    return str(load_engine_config()["meta"]["version"])


def engine_version() -> str:
    return str(load_engine_config()["meta"]["engine_version"])


def state_spec(state: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_engine_config()
    spec = cfg["workflow"]["states"].get(state)
    if spec is None:
        raise KeyError(f"未知工作流状态：{state}")
    return spec
