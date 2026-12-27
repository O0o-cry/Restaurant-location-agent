"""阶段二版本管理：draft / pending_confirm / confirmed / archived 生命周期、确认门禁、归档与回退。"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from restaurant_roi.audit import write_audit
from restaurant_roi.evidence import new_evidence_id
from restaurant_roi.models import (
    AgentWorkflowRun,
    AssumptionSet,
    CalculationResultRecord,
    Evidence,
    PlanVersion,
    Project,
    utcnow,
)
from restaurant_roi.trace import get_trace_id
from restaurant_roi.versioning import ConfirmationRequired, NotFoundError, VersioningError


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _remap_evidence_ids(obj: Any, mapping: dict[str, str]) -> Any:
    """递归把结果/报告中的旧 evidence_id 替换为新 id（支持字符串子串替换，保证报告内联编号同步）。"""

    if isinstance(obj, str):
        out = obj
        for old, new in mapping.items():
            out = out.replace(old, new)
        return out
    if isinstance(obj, list):
        return [_remap_evidence_ids(item, mapping) for item in obj]
    if isinstance(obj, dict):
        return {
            (_remap_evidence_ids(key, mapping) if isinstance(key, str) else key): _remap_evidence_ids(value, mapping)
            for key, value in obj.items()
        }
    return obj


def resolve_version(session: Session, project_id: str, version_ref: str) -> PlanVersion:
    version: PlanVersion | None = None
    ref = str(version_ref).strip()
    if len(ref) > 1 and ref[0] in {"v", "V"} and ref[1:].isdigit():
        ref = ref[1:]
    if ref.isdigit():
        version = session.scalars(
            select(PlanVersion)
            .where(
                PlanVersion.project_id == project_id,
                PlanVersion.version_no == int(ref),
                PlanVersion.scenario_id.is_(None),
            )
            .order_by(PlanVersion.created_at.desc())
        ).first()
    if version is None:
        found = session.get(PlanVersion, str(version_ref))
        if found is not None and found.project_id == project_id:
            version = found
    if version is None:
        raise NotFoundError(f"项目 {project_id} 下未找到版本：{version_ref}")
    return version


def calc_for_version(session: Session, version_id: str) -> CalculationResultRecord | None:
    return session.scalars(
        select(CalculationResultRecord)
        .where(CalculationResultRecord.version_id == version_id)
        .order_by(CalculationResultRecord.created_at.desc())
        .limit(1)
    ).first()


def version_out(session: Session, version: PlanVersion) -> dict[str, Any]:
    result = version.result_json or {}
    calc = calc_for_version(session, version.id)
    params = version.params_json or {}
    return {
        "id": version.id,
        "project_id": version.project_id,
        "version_no": version.version_no,
        "parent_version_no": version.parent_version_no,
        "status": version.status,
        "confirmed": bool(version.confirmed),
        "confirmed_at": version.confirmed_at,
        "confirmed_by": version.confirmed_by,
        "created_at": version.created_at,
        "applied_at": version.applied_at,
        "note": version.note,
        "assumption_set_id": version.assumption_set_id,
        "calculation_id": calc.id if calc is not None else None,
        "engine_version": calc.engine_version if calc is not None else result.get("engine_version"),
        "config_version": result.get("config_version") if isinstance(result, dict) else None,
        "result_summary": result.get("summary", {}) if isinstance(result, dict) else {},
        "report_consistency": (
            (result.get("report") or {}).get("consistency") if isinstance(result, dict) else None
        ),
        "workflow_run_id": params.get("workflow_run_id") if isinstance(params, dict) else None,
    }


def list_versions(session: Session, project_id: str) -> list[dict[str, Any]]:
    rows = list(
        session.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == project_id, PlanVersion.scenario_id.is_(None))
            .order_by(PlanVersion.version_no.desc())
        )
    )
    return [version_out(session, row) for row in rows]


def _result_meta(result: dict[str, Any]) -> dict[str, Any]:
    meta = result.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        result["meta"] = meta
    return meta


def _mark_run_archived(session: Session, project_id: str, version_id: str, actor: str, reason: str) -> None:
    runs = list(
        session.scalars(
            select(AgentWorkflowRun).where(
                AgentWorkflowRun.project_id == project_id,
                AgentWorkflowRun.version_id == version_id,
            )
        )
    )
    for run in runs:
        if run.state == "ARCHIVED":
            continue
        history = list(run.transitions_json or [])
        history.append(
            {"from": run.state, "to": "ARCHIVED", "reason": reason, "ts": _now_iso(), "version_id": version_id}
        )
        run.transitions_json = history
        run.state = "ARCHIVED"
        run.message = f"版本已归档：{reason}"
        run.updated_at = utcnow()
        write_audit(
            session,
            project_id=project_id,
            actor=actor,
            action="workflow_transition",
            target_type="workflow_run",
            target_id=run.id,
            detail={"from": history[-2]["from"] if len(history) > 1 else run.state, "to": "ARCHIVED", "reason": reason},
        )


def _archive_version_row(
    session: Session, project: Project, version: PlanVersion, *, actor: str, reason: str
) -> None:
    if version.status == "archived":
        return
    version.status = "archived"
    result = deepcopy(version.result_json or {})
    meta = _result_meta(result)
    meta["version_status"] = "archived"
    meta["archived_at"] = _now_iso()
    meta["archived_reason"] = reason
    version.result_json = result
    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="archive_version",
        target_type="plan_version",
        target_id=version.id,
        detail={"version_no": version.version_no, "reason": reason},
    )
    _mark_run_archived(session, project.id, version.id, actor, reason)


def confirm_version(
    session: Session,
    project: Project,
    version_ref: str,
    *,
    confirmed: bool,
    reason: str | None = None,
    actor: str = "api_user",
) -> tuple[PlanVersion, list[int]]:
    """用户二次确认后应用版本：pending_confirm/draft → confirmed；旧 confirmed 自动 archived。"""

    version = resolve_version(session, project.id, version_ref)
    if not confirmed:
        raise ConfirmationRequired(
            "confirm_version",
            f"即将确认并应用方案版本 v{version.version_no}（当前已确认版本会自动归档，可回退），请用户确认后再执行。",
        )
    if version.status == "confirmed":
        return version, []
    if version.status == "archived":
        raise VersioningError(
            f"版本 v{version.version_no} 已归档，不能直接确认；请使用版本回退接口从该版本恢复为新版本。"
        )
    if version.status not in {"draft", "pending_confirm"}:
        raise VersioningError(f"版本 v{version.version_no} 当前状态为 {version.status}，不可确认")

    superseded: list[int] = []
    others = list(
        session.scalars(
            select(PlanVersion).where(
                PlanVersion.project_id == project.id,
                PlanVersion.scenario_id.is_(None),
                PlanVersion.status == "confirmed",
                PlanVersion.id != version.id,
            )
        )
    )
    for other in others:
        _archive_version_row(
            session,
            project,
            other,
            actor=actor,
            reason=f"新版本 v{version.version_no} 已确认应用，旧版本自动归档",
        )
        superseded.append(other.version_no)

    now = utcnow()
    version.status = "confirmed"
    version.confirmed = True
    version.confirmed_at = now
    version.confirmed_by = actor
    version.applied_at = now
    result = deepcopy(version.result_json or {})
    meta = _result_meta(result)
    meta["version_status"] = "confirmed"
    meta["confirmed_at"] = _now_iso()
    meta["confirmed_by"] = actor
    meta["confirm_reason"] = reason
    version.result_json = result
    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="confirm_version",
        target_type="plan_version",
        target_id=version.id,
        detail={
            "version_no": version.version_no,
            "superseded_version_nos": superseded,
            "reason": reason,
        },
    )
    session.flush()
    return version, superseded


def archive_version(
    session: Session,
    project: Project,
    version_ref: str,
    *,
    confirmed: bool,
    reason: str | None = None,
    actor: str = "api_user",
) -> PlanVersion:
    version = resolve_version(session, project.id, version_ref)
    if not confirmed:
        raise ConfirmationRequired(
            "archive_version",
            f"即将归档已确认版本 v{version.version_no}（归档后仍可通过回退恢复为新版本），请用户确认后再执行。",
        )
    if version.status == "archived":
        return version
    if version.status != "confirmed":
        raise VersioningError(f"只有已确认版本可以归档；v{version.version_no} 当前状态为 {version.status}")
    _archive_version_row(
        session, project, version, actor=actor, reason=reason or "用户确认归档"
    )
    session.flush()
    return version


def rollback_version(
    session: Session,
    project: Project,
    target_ref: str,
    *,
    confirmed: bool,
    reason: str | None = None,
    actor: str = "api_user",
) -> PlanVersion:
    """回退：基于目标历史版本创建新的已确认版本（不删除历史，旧当前版本归档，可再次回退）。"""

    target = resolve_version(session, project.id, target_ref)
    if not confirmed:
        raise ConfirmationRequired(
            "rollback_version",
            f"即将回退到版本 v{target.version_no}：系统会基于该版本创建一个新的已确认版本，并保留全部历史（可再次回退），请确认后再执行。",
        )
    if target.status not in {"confirmed", "archived"}:
        raise VersioningError(
            f"只能回退到已确认或已归档的历史版本；v{target.version_no} 当前状态为 {target.status}"
        )

    superseded: list[int] = []
    for other in list(
        session.scalars(
            select(PlanVersion).where(
                PlanVersion.project_id == project.id,
                PlanVersion.scenario_id.is_(None),
                PlanVersion.status == "confirmed",
            )
        )
    ):
        _archive_version_row(
            session,
            project,
            other,
            actor=actor,
            reason=f"回退到 v{target.version_no}，当前版本自动归档",
        )
        superseded.append(other.version_no)

    # 假设集不可变：回退创建新的假设集副本，而不是修改旧假设集
    source_assumption = (
        session.get(AssumptionSet, target.assumption_set_id) if target.assumption_set_id else None
    )
    new_assumption = AssumptionSet(
        id=str(uuid4()),
        project_id=project.id,
        name=f"回退自 v{target.version_no} 的假设副本"[:120],
        assumptions_json=deepcopy(source_assumption.assumptions_json or {}) if source_assumption else {},
        is_active=True,
        trace_id=get_trace_id(),
    )
    session.add(new_assumption)
    session.flush()

    max_no = int(
        session.scalar(
            select(func.max(PlanVersion.version_no)).where(PlanVersion.project_id == project.id)
        )
        or 0
    )
    next_no = max_no + 1
    new_id = str(uuid4())

    source_evidence = list(
        session.scalars(
            select(Evidence).where(Evidence.version_id == target.id).order_by(Evidence.created_at, Evidence.evidence_id)
        )
    )
    old_ids = [row.evidence_id for row in source_evidence]
    new_ids = [new_evidence_id() for _ in source_evidence]
    mapping = dict(zip(old_ids, new_ids))

    cloned_result = _remap_evidence_ids(deepcopy(target.result_json or {}), mapping)
    meta = _result_meta(cloned_result)
    meta["version_status"] = "confirmed"
    meta["version_id"] = new_id
    meta["version_no"] = next_no
    meta["rollback_from_version_no"] = target.version_no
    meta["rollback_from_version_id"] = target.id
    meta["rolled_back_at"] = _now_iso()
    meta["rolled_back_by"] = actor

    new_version = PlanVersion(
        id=new_id,
        project_id=project.id,
        scenario_id=None,
        version_no=next_no,
        parent_version_no=target.version_no,
        status="confirmed",
        params_hash=target.params_hash,
        params_json={
            **(deepcopy(target.params_json or {})),
            "rollback_from_version_no": target.version_no,
            "rollback_from_version_id": target.id,
            "rollback_reason": reason,
        },
        result_json=cloned_result,
        note=f"回退自 v{target.version_no}" + (f"：{reason}" if reason else ""),
        assumption_set_id=new_assumption.id,
        confirmed=True,
        confirmed_at=utcnow(),
        confirmed_by=actor,
        applied_at=utcnow(),
    )
    session.add(new_version)
    session.flush()

    new_evidence_rows: list[Evidence] = []
    for row in source_evidence:
        new_evidence_rows.append(
            Evidence(
                evidence_id=mapping[row.evidence_id],
                project_id=row.project_id,
                scenario_id=row.scenario_id,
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
    session.add_all(new_evidence_rows)

    source_calc = calc_for_version(session, target.id)
    new_calc_id = str(uuid4())
    if source_calc is not None:
        session.add(
            CalculationResultRecord(
                id=new_calc_id,
                project_id=project.id,
                version_id=new_version.id,
                assumption_set_id=new_assumption.id,
                site_candidate_id=source_calc.site_candidate_id,
                engine_version=source_calc.engine_version,
                trace_id=get_trace_id(),
                input_refs_json=_remap_evidence_ids(deepcopy(source_calc.input_refs_json or {}), mapping),
                formula_json=_remap_evidence_ids(deepcopy(source_calc.formula_json or []), mapping),
                result_json=_remap_evidence_ids(deepcopy(source_calc.result_json or {}), mapping),
            )
        )

    write_audit(
        session,
        project_id=project.id,
        actor=actor,
        action="rollback",
        target_type="plan_version",
        target_id=new_version.id,
        detail={
            "target_version_no": target.version_no,
            "new_version_no": next_no,
            "new_assumption_set_id": new_assumption.id,
            "new_calculation_id": new_calc_id if source_calc is not None else None,
            "superseded_version_nos": superseded,
            "reason": reason,
        },
    )
    session.flush()
    return new_version
