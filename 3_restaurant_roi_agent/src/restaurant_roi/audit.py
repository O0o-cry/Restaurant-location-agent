from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.models import AuditLog, ChatMessage, utcnow
from restaurant_roi.trace import get_trace_id


def write_audit(
    session: Session,
    *,
    project_id: str,
    actor: str,
    action: str,
    target_type: str,
    target_id: str,
    detail: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> AuditLog:
    row = AuditLog(
        project_id=project_id,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail_json=detail or {},
        trace_id=trace_id or get_trace_id(),
    )
    session.add(row)
    return row


def list_audits(session: Session, project_id: str, limit: int = 200) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .where(AuditLog.project_id == project_id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))


def append_chat_message(
    session: Session,
    *,
    project_id: str,
    role: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> ChatMessage:
    row = ChatMessage(
        project_id=project_id,
        role=role,
        content=content,
        meta_json=meta or {},
        created_at=utcnow(),
    )
    session.add(row)
    return row


def list_chat_messages(session: Session, project_id: str, limit: int = 60) -> list[ChatMessage]:
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.project_id == project_id)
        .order_by(ChatMessage.id.desc())
        .limit(limit)
    )
    rows = list(session.scalars(stmt))
    return list(reversed(rows))
