"""阶段二受控工作流 / 报告 / 版本确认 API（/api/v2）。

设计要点：
- 工作流推进、确认、归档都经过 LangGraph 状态机并写 audit_logs；
- 回滚只基于已确认/已归档历史版本创建新版本，不删除历史；
- 未携带 confirmed=true 的确认/归档/回滚请求返回 409 confirmation_required。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi import version_manager_v2 as vm
from restaurant_roi import foundation_service
from restaurant_roi.calculation_graph import evidence_rows_for_version
from restaurant_roi.comparison_v2 import (
    STORE_TYPE_LABELS,
    build_candidate_row,
    compare_rows,
)
from restaurant_roi.domain import UserProfile
from restaurant_roi.models import PlanVersion, Project
from restaurant_roi.report_export import (
    build_export_markdown,
    export_filename,
    markdown_to_html,
)
from restaurant_roi.schemas import ProfileIn, ProjectCreate
from restaurant_roi.stage2_config import engine_version
from restaurant_roi.trace import get_trace_id
from restaurant_roi.version_manager_v2 import rollback_version
from restaurant_roi.versioning import NotFoundError
from restaurant_roi.workflow_v2 import WorkflowService

router = APIRouter(prefix="/api/v2", tags=["stage2"])


class WorkflowStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str | None = Field(default=None, max_length=2000)
    site_id: str | None = Field(default=None, max_length=60)
    assumptions_override: dict[str, Any] = Field(default_factory=dict)


class WorkflowMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)


class V2ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False
    version_ref: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=500)


class V2RollbackRequest(V2ConfirmRequest):
    version_ref: str = Field(min_length=1, max_length=64)


class CompareCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=60)
    store_type: Literal["mall", "community", "street"]
    site_id: str | None = Field(default=None, max_length=60)
    area_sqm: float | None = Field(default=None, gt=0, le=5000)


class V2CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="候选点位对比", max_length=120)
    profile: ProfileIn
    candidates: list[CompareCandidate] = Field(
        default_factory=lambda: [
            CompareCandidate(label="商场店", store_type="mall", site_id="HZ-MALL-01"),
            CompareCandidate(label="社区店", store_type="community", site_id="HZ-COMM-01"),
        ],
        min_length=2,
        max_length=4,
    )


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.db.session() as session:
        yield session


def _service(request: Request) -> WorkflowService:
    return request.app.state.workflow


def _project_or_404(session: Session, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise NotFoundError(f"未找到项目：{project_id}")
    return project


def _profile_out(session: Session, project: Project) -> dict[str, Any]:
    return foundation_service.profile_model_from_record(
        foundation_service.get_profile_record(session, project.id), project.profile_json
    ).model_dump(exclude_none=True)


@router.post("/projects")
def create_project_v2(
    payload: ProjectCreate, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    service = _service(request)
    profile_data = payload.profile.model_dump(exclude_unset=True, exclude_none=True)
    profile_data.pop("site_id", None)  # 点位由工作流在 LOCATING 阶段按店型选择或显式传入
    profile = UserProfile(**profile_data)
    project = service.create_project(session, name=payload.name, profile=profile, actor="api_v2")
    session.flush()
    return {
        "trace_id": get_trace_id(),
        "project_id": project.id,
        "id": project.id,
        "name": project.name,
        "profile": _profile_out(session, project),
        "created_at": project.created_at,
        "config_version": str(service.config["meta"]["version"]),
        "engine_version": service.config["meta"].get("engine_version"),
    }


@router.post("/projects/{project_id}/profile")
def update_profile_v2(
    project_id: str,
    payload: ProfileIn,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    data = payload.model_dump(exclude_unset=True, exclude_none=True)
    data.pop("site_id", None)
    profile = _service(request).update_profile(session, project, data, actor="api_v2")
    session.flush()
    return {
        "trace_id": get_trace_id(),
        "project_id": project.id,
        "profile": profile.model_dump(exclude_none=True),
    }


@router.post("/projects/{project_id}/workflow/start")
async def start_workflow(
    project_id: str,
    payload: WorkflowStartRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    service = _service(request)
    run = await service.start_workflow(
        session,
        project,
        message=payload.message,
        site_id=payload.site_id,
        assumptions_override=payload.assumptions_override,
        actor="api_v2",
    )
    session.flush()
    return service.workflow_response(session, run)


@router.post("/projects/{project_id}/workflow/message")
async def send_workflow_message(
    project_id: str,
    payload: WorkflowMessageRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    service = _service(request)
    run = await service.send_message(session, project, payload.message, actor="api_v2")
    session.flush()
    return service.workflow_response(session, run)


@router.get("/projects/{project_id}/workflow")
def get_workflow(
    project_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    service = _service(request)
    run = service.latest_run(session, project.id)
    return service.workflow_response(session, run)


@router.get("/projects/{project_id}/versions")
def list_versions_v2(
    project_id: str, session: Session = Depends(get_session)
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    return {
        "trace_id": get_trace_id(),
        "project_id": project.id,
        "versions": vm.list_versions(session, project.id),
    }


@router.get("/projects/{project_id}/reports/{version_ref}")
def get_report(
    project_id: str,
    version_ref: str,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    return _service(request).report_for_version(session, project, version_ref)


@router.post("/projects/{project_id}/confirm")
async def confirm_version_v2(
    project_id: str,
    payload: V2ConfirmRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    service = _service(request)
    outcome = await service.confirm(
        session,
        project,
        version_ref=payload.version_ref,
        confirmed=payload.confirmed,
        reason=payload.reason,
        actor="api_v2_user",
    )
    session.flush()
    return outcome


@router.post("/projects/{project_id}/archive")
async def archive_version_v2(
    project_id: str,
    payload: V2ConfirmRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    service = _service(request)
    outcome = await service.archive(
        session,
        project,
        version_ref=payload.version_ref,
        confirmed=payload.confirmed,
        reason=payload.reason,
        actor="api_v2_user",
    )
    session.flush()
    return outcome


@router.post("/projects/{project_id}/rollback")
def rollback_version_v2(
    project_id: str,
    payload: V2RollbackRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    new_version = rollback_version(
        session,
        project,
        payload.version_ref,
        confirmed=payload.confirmed,
        reason=payload.reason,
        actor="api_v2_user",
    )
    session.flush()
    service = _service(request)
    return {
        "trace_id": get_trace_id(),
        "project_id": project.id,
        "version": vm.version_out(session, new_version),
        "versions": vm.list_versions(session, project.id),
        "message": f"回退完成：基于历史版本 {payload.version_ref} 创建新的已确认版本 v{new_version.version_no}",
        "config_version": str(service.config["meta"]["version"]),
    }


@router.post("/compare")
async def compare_candidates_v2(
    payload: V2CompareRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """按同一画像运行 2–4 个候选点位（默认商场店 vs 社区店），返回后端结果对比。"""

    service = _service(request)
    base_profile = payload.profile.model_dump(exclude_unset=True, exclude_none=True)
    base_profile.pop("site_id", None)
    rows: list[dict[str, Any]] = []
    for candidate in payload.candidates:
        label = candidate.label or STORE_TYPE_LABELS.get(candidate.store_type, candidate.store_type)
        profile_data = dict(base_profile)
        profile_data["store_type"] = candidate.store_type
        if candidate.area_sqm is not None:
            profile_data["area_sqm"] = candidate.area_sqm
        profile = UserProfile(**profile_data)
        project = service.create_project(
            session, name=f"{payload.name}·{label}", profile=profile, actor="api_v2_compare"
        )
        run = await service.start_workflow(
            session, project, site_id=candidate.site_id, actor="api_v2_compare"
        )
        session.flush()
        response = service.workflow_response(session, run)
        row = build_candidate_row(
            response,
            project_id=project.id,
            label=label,
        )
        rows.append(row)
    return {
        "trace_id": get_trace_id(),
        "name": payload.name,
        "profile": base_profile,
        "candidates": rows,
        "deltas": compare_rows(rows),
        "data_source": rows[0].get("data_source") if rows else None,
        "is_sample": True,
        "config_version": str(service.config["meta"]["version"]),
        "engine_version": engine_version(),
        "note": "候选对比由后端确定性引擎分别运行受控工作流得到；示例/模拟数据，不构成投资建议。",
    }


@router.get("/projects/{project_id}/reports/{version_ref}/export")
def export_report_v2(
    project_id: str,
    version_ref: str,
    request: Request,
    fmt: Literal["markdown", "html"] = Query("markdown", alias="format"),
    compare_project_id: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """导出带证据附录与候选点位对比的 Markdown / HTML 报告；内容全部来自后端。"""

    project = _project_or_404(session, project_id)
    version = vm.resolve_version(session, project.id, version_ref)
    payload = version.result_json or {}
    report = payload.get("report")
    if not isinstance(report, dict) or not report.get("markdown"):
        raise NotFoundError(f"版本 v{version.version_no} 尚未生成报告，请先运行工作流到 REVIEWING")
    rows = evidence_rows_for_version(session, version.id)

    compare_data: list[dict[str, Any]] = []
    if compare_project_id:
        peer_project = _project_or_404(session, compare_project_id)
        peer_version = session.scalars(
            select(PlanVersion)
            .where(PlanVersion.project_id == peer_project.id, PlanVersion.scenario_id.is_(None))
            .order_by(PlanVersion.version_no.desc())
            .limit(1)
        ).first()
        if peer_version is None:
            raise NotFoundError(f"对照项目 {peer_project.name} 尚无方案版本")
        compare_data = [
            build_candidate_row(
                payload,
                project_id=project.id,
                label=project.name,
                version_no=version.version_no,
                version_status=version.status,
            ),
            build_candidate_row(
                peer_version.result_json or {},
                project_id=peer_project.id,
                label=peer_project.name,
                version_no=peer_version.version_no,
                version_status=peer_version.status,
            ),
        ]

    markdown = build_export_markdown(
        report["markdown"],
        rows,
        compare_rows_data=compare_data,
    )
    title = f"{project.name} v{version.version_no} 投资测算报告"
    if fmt == "html":
        content = markdown_to_html(markdown, title=title)
        media_type = "text/html"
    else:
        content = markdown
        media_type = "text/markdown"
    return {
        "trace_id": get_trace_id(),
        "project_id": project.id,
        "version": vm.version_out(session, version),
        "format": fmt,
        "filename": export_filename(project.name, version.version_no, fmt),
        "media_type": media_type,
        "content": content,
        "consistency": report.get("consistency"),
        "evidence_count": len(rows),
        "compare_included": bool(compare_data),
        "generated_by": "backend",
        "disclaimer": "报告数字来自后端计算结果与证据库；示例/模拟数据，不构成投资建议。",
    }
