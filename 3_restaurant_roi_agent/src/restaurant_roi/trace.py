"""请求级 trace_id 上下文：中间件写入，审计/工具调用/计算记录自动关联。"""

from __future__ import annotations

import uuid
from contextvars import ContextVar, Token

_trace_id_var: ContextVar[str | None] = ContextVar("restaurant_roi_trace_id", default=None)


def new_trace_id() -> str:
    """生成请求追踪号：tr_ + 16 位十六进制。"""

    return f"tr_{uuid.uuid4().hex[:16]}"


def set_trace_id(trace_id: str) -> Token:
    return _trace_id_var.set(trace_id)


def reset_trace_id(token: Token) -> None:
    _trace_id_var.reset(token)


def get_trace_id() -> str | None:
    return _trace_id_var.get()
