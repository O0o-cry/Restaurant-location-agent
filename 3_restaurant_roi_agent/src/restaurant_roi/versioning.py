from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.audit import write_audit
from restaurant_roi.evidence import new_evidence_id
from restaurant_roi.models import Evidence, PlanVersion, Project, Scenario, utcnow


class VersioningError(Exception):
    pass


class NotFoundError(VersioningError):
    pass


class ConfirmationRequired(VersioningError):
    def __init__(self, action: str, message: str) -> None:
        super().__init__(message)
        self.action = action
        self.message = message


def version_summary(version: PlanVersion) -> dict[str, Any]:
    result = version.result_json or {}
    return {
        "id": version.id,
        "scenario_id": version.scenario_id,
        "project_id": version.project_id,
        "version_no": version.version_no,
        "parent_version_no": version.parent_version_no,
        "status": version.status,
        "params_hash": version.params_hash,
        "note": version.note,
        "summary": result.get("summary", {}),
        "created_at": version.created_at,
        "applied_at": version.applied_at,
    }


def version_detail(version: PlanVersion) -> dict[str, Any]:
    out = version_summary(version)
    out["params"] = version.params_json or {}
    out["result"] = version.result_json or {}
    return out


def get_version(session: Session, version_id: str) -> PlanVersion:
    version = session.get(PlanVersion, version_id)
    if not version:
        raise NotFoundError(f"未找到版本：{version_id}")
    return version


def list_versions(session: Session, scenario_id: str) -> list[PlanVersion]:
    stmt = (
        select(PlanVersion)
        .where(PlanVersion.scenario_id == scenario_id)
        .order_by(PlanVersion.version_no.desc())
    )
    return list(session.scalars(stmt))


def latest_version(session: Session, scenario_id: str) -> PlanVersion | None:
    stmt = (
        select(PlanVersion)
        .where(PlanVersion.scenario_id == scenario_id)
        .order_by(PlanVersion.version_no.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def applied_version(session: Session, scenario_id: str) -> PlanVersion | None:
    stmt = (
        select(PlanVersion)
        .where(PlanVersion.scenario_id == scenario_id, PlanVersion.status == "applied")
        .order_by(PlanVersion.version_no.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def set_pending_action(session: Session, project: Project, action: dict[str, Any]) -> dict[str, Any]:
    payload = {**action, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    project.pending_action_json = payload
    session.flush()
    return payload


def clear_pending_action(session: Session, project: Project) -> None:
    project.pending_action_json = None
    session.flush()


def confirm_version(
    session: Session,
    version_id: str,
    *,
    confirmed: bool,
    actor: str = "api",
    reason: str | None = None,
) -> PlanVersion:
    version = get_version(session, version_id)
    scenario = session.get(Scenario, version.scenario_id)
    project = session.get(Project, version.project_id)
    if not scenario or not project:
        raise NotFoundError("版本关联的方案或项目不存在")
    if not confirmed:
        raise ConfirmationRequired(
            "apply_version",
            f"即将把方案「{scenario.name}」的 v{version.version_no} 设为已应用版本"
            f"（当前已应用版本会变为历史版本，可随时回退），请用户确认后再执行。",
        )
    if version.status == "applied":
        return version
    superseded: list[int] = []
    for other in list(scenario.versions):
        if other.status == "applied" and other.id != version.id:
            other.status = "superseded"
            superseded.append(other.version_no)
    version.status = "applied"
    version.applied_at = utcnow()
    version.confirmed = True
    version.confirmed_at = version.applied_at
    version.confirmed_by = actor
    pending = project.pending_action_json or {}
    if pending.get("action") == "apply_version" and pending.get("version_id") == version.id:
        project.pending_action_json = None
    result = deepcopy(version.result_json or {})
    if isinstance(result.get("meta"), dict):
        result["meta"]["version_status"] = "applied"
        version.result_json = result
    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="apply_version",
        target_type="plan_version",
        target_id=version.id,
        detail={
            "scenario_id": scenario.id,
            "version_no": version.version_no,
            "superseded_versions": superseded,
            "reason": reason,
        },
    )
    session.flush()
    return version


def _remap_evidence_ids(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [_remap_evidence_ids(item, mapping) for item in obj]
    if isinstance(obj, dict):
        return {
            (mapping.get(key, key) if isinstance(key, str) else key): _remap_evidence_ids(value, mapping)
            for key, value in obj.items()
        }
    return obj


def rollback_version(
    session: Session,
    *,
    project_id: str,
    scenario_id: str,
    target_version_no: int,
    confirmed: bool,
    actor: str = "api",
    reason: str | None = None,
) -> PlanVersion:
    scenario = session.get(Scenario, scenario_id)
    project = session.get(Project, project_id)
    if not scenario or not project or scenario.project_id != project_id:
        raise NotFoundError("未找到对应的项目或方案")
    target = next((v for v in scenario.versions if v.version_no == target_version_no), None)
    if not target:
        raise NotFoundError(f"方案「{scenario.name}」不存在版本 v{target_version_no}")
    if not confirmed:
        raise ConfirmationRequired(
            "rollback",
            f"即将把方案「{scenario.name}」回退到 v{target_version_no}：系统会基于该版本创建一个新的已应用版本，并保留全部历史版本。请确认后再执行。",
        )
    current_applied = applied_version(session, scenario_id)
    latest = latest_version(session, scenario_id)
    next_no = (latest.version_no + 1) if latest else 1

    source_rows = list(
        session.scalars(
            select(Evidence).where(Evidence.version_id == target.id).order_by(Evidence.created_at)
        )
    )
    old_ids = [row.evidence_id for row in source_rows]
    new_ids = [new_evidence_id() for _ in source_rows]
    mapping = dict(zip(old_ids, new_ids))

    cloned_result = deepcopy(target.result_json or {})
    cloned_result = _remap_evidence_ids(cloned_result, mapping)
    new_id = str(uuid4())
    meta = cloned_result.setdefault("meta", {})
    meta["version_status"] = "applied"
    meta["rollback_from_version_no"] = target.version_no
    meta["rolled_back_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # 版本标识必须在写入 PlanVersion 之前改好：JSON 列不追踪原地修改，flush 后再改不会落库
    meta["version_id"] = new_id
    meta["version_no"] = next_no

    new_version = PlanVersion(
        id=new_id,
        project_id=project_id,
        scenario_id=scenario_id,
        version_no=next_no,
        parent_version_no=target.version_no,
        status="applied",
        params_hash=target.params_hash,
        params_json=deepcopy(target.params_json or {}),
        result_json=cloned_result,
        note=f"回退自 v{target.version_no}" + (f"：{reason}" if reason else ""),
        applied_at=utcnow(),
        confirmed=True,
        confirmed_at=utcnow(),
        confirmed_by=actor,
    )
    superseded: list[int] = []
    for other in list(scenario.versions):
        if other.status == "applied" and other.id != new_version.id:
            other.status = "superseded"
            superseded.append(other.version_no)
    session.add(new_version)
    session.flush()

    cloned_rows: list[Evidence] = []
    for row, new_id in zip(source_rows, new_ids):
        cloned_rows.append(
            Evidence(
                evidence_id=new_id,
                project_id=project_id,
                scenario_id=scenario_id,
                version_id=new_version.id,
                source_type=row.source_type,
                source_name=row.source_name,
                tool_name=row.tool_name,
                metric=row.metric,
                label=row.label,
                value_num=row.value_num,
                value_text=row.value_text,
                unit=row.unit,
                params_json=deepcopy(row.params_json or {}),
                caliber=row.caliber,
                confidence=row.confidence,
                as_of=row.as_of,
                is_sample=row.is_sample,
                lineage_json=[mapping.get(pid, pid) for pid in (row.lineage_json or [])],
                evidence_type=row.evidence_type,
                source=row.source,
                tool=row.tool,
                raw_result_ref=row.raw_result_ref,
                retrieved_at=row.retrieved_at,
            )
        )
    session.add_all(cloned_rows)

    pending = project.pending_action_json or {}
    if pending.get("action") == "rollback" and pending.get("target_version_no") == target_version_no:
        project.pending_action_json = None

    write_audit(
        session,
        project_id=project_id,
        actor=actor,
        action="rollback",
        target_type="plan_version",
        target_id=new_version.id,
        detail={
            "scenario_id": scenario_id,
            "target_version_no": target_version_no,
            "from_applied_version_no": current_applied.version_no if current_applied else None,
            "new_version_no": next_no,
            "superseded_versions": superseded,
            "reason": reason,
        },
    )
    session.flush()
    return new_version
