from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from restaurant_roi.assumptions import load_cost_templates
from restaurant_roi import foundation_service
from restaurant_roi.audit import list_audits, write_audit
from restaurant_roi.calc_service import CalculationService
from restaurant_roi.chat import ChatService
from restaurant_roi.comparison import build_comparison
from restaurant_roi.domain import (
    CalculationResponse,
    CalculateRequest,
    ConfirmVersionRequest,
    ConfirmVersionResponse,
    LocationQueryRequest,
    LocationQueryResponse,
    ProfileUpdateResponse,
    UserProfile,
    VersionListResponse,
)
from restaurant_roi.evidence import (
    evidence_to_dict,
    get_evidence,
    lineage_records,
    list_evidence,
)
from restaurant_roi.location import LocationService, compute_location_score
from restaurant_roi.models import Project, Scenario
from restaurant_roi.project_service import (
    ProjectService,
    project_detail,
    scenario_out,
)
from restaurant_roi.report import ReportService
from restaurant_roi.trace import get_trace_id
from restaurant_roi.schemas import (
    AuditLogOut,
    ChatRequest,
    ChatResponse,
    CompareOut,
    ConfirmRequest,
    DemoBootstrapOut,
    EvidenceDetail,
    EvidenceOut,
    ProfileIn,
    ProjectCreate,
    ProjectDetail,
    ProjectListItem,
    ReportExportRequest,
    ReportOut,
    RollbackRequest,
    ScenarioCreate,
    ScenarioOut,
    ScenarioPatch,
    VersionDetail,
    VersionSummary,
)
from restaurant_roi.versioning import (
    ConfirmationRequired,
    NotFoundError,
    VersioningError,
    clear_pending_action,
    confirm_version,
    get_version,
    rollback_version,
    version_detail,
    version_summary,
)

router = APIRouter()


def get_session(request: Request) -> Iterator[Session]:
    db = request.app.state.db
    with db.session() as session:
        yield session


def _project_or_404(session: Session, project_id: str) -> Project:
    project = session.get(Project, project_id)
    if not project:
        raise NotFoundError(f"未找到项目：{project_id}")
    return project


def _scenario_or_404(session: Session, project: Project, scenario_id: str) -> Scenario:
    scenario = session.get(Scenario, scenario_id)
    if not scenario or scenario.project_id != project.id:
        raise NotFoundError(f"未找到方案：{scenario_id}")
    return scenario


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    location: LocationService = request.app.state.location
    db = request.app.state.db
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
        "engine_version": settings.engine_version,
        "location": location.info(),
        "llm_enabled": bool(settings.llm_enabled),
        "db": {"dialect": db.engine.dialect.name, "tables": len(db.table_names())},
        "trace_id": get_trace_id(),
    }


@router.get("/api/meta/catalog")
def meta_catalog(request: Request) -> dict[str, Any]:
    location: LocationService = request.app.state.location
    catalog = location.catalog()
    return {**catalog, "provider": location.info()}


@router.get("/api/meta/cost-templates")
def meta_cost_templates() -> dict[str, Any]:
    return load_cost_templates()


@router.get("/api/meta/sites")
async def meta_sites(
    request: Request,
    city: str | None = None,
    store_type: str | None = None,
) -> dict[str, Any]:
    location: LocationService = request.app.state.location
    sites = await location.list_sites(city=city, store_type=store_type)
    return {"provider": location.info(), "sites": [s.model_dump() for s in sites]}


@router.get("/api/meta/sites/{site_id}")
async def meta_site_detail(request: Request, site_id: str, category: str | None = None) -> dict[str, Any]:
    location: LocationService = request.app.state.location
    snapshot = await location.get_snapshot(site_id, category=category)
    return {
        "provider": location.info(),
        "snapshot": snapshot.model_dump(),
        "location_scores": compute_location_score(snapshot),
    }


@router.post("/api/projects", response_model=ProjectDetail)
async def create_project(
    payload: ProjectCreate, request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    projects: ProjectService = request.app.state.projects
    project = await projects.create_project(session, payload, actor="api")
    session.flush()
    return {**project_detail(session, project), "trace_id": get_trace_id()}


@router.get("/api/projects", response_model=list[ProjectListItem])
def list_projects(session: Session = Depends(get_session)) -> list[dict[str, Any]]:
    rows = list(session.scalars(select(Project).order_by(Project.updated_at.desc())))
    return [
        {
            "id": p.id,
            "name": p.name,
            "profile": p.profile_json or {},
            "scenario_count": len(p.scenarios),
            "created_at": p.created_at,
            "updated_at": p.updated_at,
        }
        for p in rows
    ]


@router.get("/api/projects/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    return project_detail(session, project)


@router.patch("/api/projects/{project_id}/profile")
def patch_profile(
    project_id: str,
    payload: ProfileIn,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    projects: ProjectService = request.app.state.projects
    profile = projects.update_profile(session, project, payload, actor="api")
    return {"project_id": project.id, "profile": profile}


@router.post("/api/projects/{project_id}/chat", response_model=ChatResponse)
async def chat(
    project_id: str,
    payload: ChatRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    _project_or_404(session, project_id)
    chat_service: ChatService = request.app.state.chat
    return await chat_service.chat(
        session,
        project_id,
        payload.message,
        scenario_id=payload.scenario_id,
        actor="chat_user",
    )


@router.post("/api/projects/{project_id}/pending/confirm")
def confirm_pending(
    project_id: str,
    payload: ConfirmRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    pending = project.pending_action_json
    if not pending:
        raise VersioningError("当前没有待确认的操作")
    chat_service: ChatService = request.app.state.chat
    outcome = chat_service.execute_pending_confirmed(
        session, project, confirmed=payload.confirmed, actor="api_user", reason=payload.reason
    )
    return {"executed": True, "action": pending.get("action"), **outcome}


@router.post("/api/projects/{project_id}/pending/cancel")
def cancel_pending(project_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    had_pending = project.pending_action_json is not None
    if had_pending:
        clear_pending_action(session, project)
        write_audit(
            session,
            project_id=project_id,
            actor="api_user",
            action="cancel_pending",
            target_type="project",
            target_id=project_id,
            detail={"via": "api"},
        )
        session.flush()
    return {"cancelled": had_pending}


@router.post("/api/projects/{project_id}/scenarios", response_model=ScenarioOut)
async def create_scenario(
    project_id: str,
    payload: ScenarioCreate,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    projects: ProjectService = request.app.state.projects
    scenario = await projects.create_scenario(session, project, payload, actor="api")
    session.flush()
    return scenario_out(session, scenario)


@router.patch("/api/projects/{project_id}/scenarios/{scenario_id}", response_model=ScenarioOut)
async def patch_scenario(
    project_id: str,
    scenario_id: str,
    payload: ScenarioPatch,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    scenario = _scenario_or_404(session, project, scenario_id)
    projects: ProjectService = request.app.state.projects
    scenario = await projects.update_scenario(session, project, scenario, payload, actor="api")
    session.flush()
    return scenario_out(session, scenario)


@router.post("/api/projects/{project_id}/scenarios/{scenario_id}/calculate")
async def calculate_scenario(
    project_id: str,
    scenario_id: str,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    scenario = _scenario_or_404(session, project, scenario_id)
    calc: CalculationService = request.app.state.calc
    version, result, created = await calc.calculate(session, project, scenario, actor="api")
    return {
        "created_new": created,
        "version": version_summary(version),
        "result": result,
        "message": "已生成新的草稿版本，确认应用后生效" if created else "参数未变化，复用当前版本",
    }


@router.get(
    "/api/projects/{project_id}/scenarios/{scenario_id}/versions",
    response_model=list[VersionSummary],
)
def get_versions(
    project_id: str, scenario_id: str, session: Session = Depends(get_session)
) -> list[dict[str, Any]]:
    project = _project_or_404(session, project_id)
    scenario = _scenario_or_404(session, project, scenario_id)
    return [version_summary(v) for v in sorted(scenario.versions, key=lambda v: v.version_no, reverse=True)]


@router.get("/api/versions/{version_id}", response_model=VersionDetail)
def get_version_detail(version_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    version = get_version(session, version_id)
    return version_detail(version)


@router.post("/api/versions/{version_id}/confirm", response_model=VersionSummary)
def confirm_version_route(
    version_id: str,
    payload: ConfirmRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    version = confirm_version(
        session, version_id, confirmed=payload.confirmed, actor="api_user", reason=payload.reason
    )
    return version_summary(version)


@router.post("/api/projects/{project_id}/scenarios/{scenario_id}/rollback")
def rollback(
    project_id: str,
    scenario_id: str,
    payload: RollbackRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    _scenario_or_404(session, project, scenario_id)
    new_version = rollback_version(
        session,
        project_id=project_id,
        scenario_id=scenario_id,
        target_version_no=payload.target_version_no,
        confirmed=payload.confirmed,
        actor="api_user",
        reason=payload.reason,
    )
    return {
        "version": version_summary(new_version),
        "result": new_version.result_json,
        "message": f"已回退到 v{payload.target_version_no}，并创建新的已应用版本 v{new_version.version_no}",
    }


@router.get("/api/projects/{project_id}/compare", response_model=CompareOut)
def compare_scenarios(
    project_id: str,
    scenario_ids: str | None = Query(default=None, description="逗号分隔的方案 ID"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    ids = [s.strip() for s in scenario_ids.split(",") if s.strip()] if scenario_ids else None
    return build_comparison(session, project, ids)


@router.get(
    "/api/projects/{project_id}/scenarios/{scenario_id}/report",
    response_model=ReportOut,
)
def preview_report(
    project_id: str,
    scenario_id: str,
    request: Request,
    version_id: str | None = None,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    scenario = _scenario_or_404(session, project, scenario_id)
    reports: ReportService = request.app.state.reports
    return reports.preview(session, project, scenario, version_id=version_id)


@router.post(
    "/api/projects/{project_id}/scenarios/{scenario_id}/report/export",
    response_model=ReportOut,
)
def export_report(
    project_id: str,
    scenario_id: str,
    payload: ReportExportRequest,
    request: Request,
    version_id: str | None = None,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = _project_or_404(session, project_id)
    scenario = _scenario_or_404(session, project, scenario_id)
    reports: ReportService = request.app.state.reports
    return reports.export(
        session,
        project,
        scenario,
        version_id=version_id,
        confirmed=payload.confirmed,
        actor="api_user",
        reason=payload.reason,
    )


@router.get("/api/evidence/{evidence_id}", response_model=EvidenceDetail)
def get_evidence_detail(evidence_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    row = get_evidence(session, evidence_id)
    if not row:
        raise NotFoundError(f"未找到证据：{evidence_id}")
    data = evidence_to_dict(row)
    data["lineage_records"] = lineage_records(session, row.lineage_json or [])
    return data


@router.get("/api/projects/{project_id}/evidence", response_model=list[EvidenceOut])
def get_project_evidence(
    project_id: str,
    version_id: str | None = None,
    scenario_id: str | None = None,
    source_type: str | None = None,
    metric: str | None = None,
    limit: int = Query(default=300, ge=1, le=1000),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    _project_or_404(session, project_id)
    rows = list_evidence(
        session,
        project_id,
        scenario_id=scenario_id,
        version_id=version_id,
        source_type=source_type,
        metric_contains=metric,
        limit=limit,
    )
    return [evidence_to_dict(row) for row in rows]


@router.get("/api/projects/{project_id}/audit", response_model=list[AuditLogOut])
def get_project_audit(
    project_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    _project_or_404(session, project_id)
    rows = list_audits(session, project_id, limit=limit)
    return [
        {
            "id": row.id,
            "project_id": row.project_id,
            "actor": row.actor,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "detail": row.detail_json or {},
            "created_at": row.created_at,
        }
        for row in rows
    ]


@router.post("/api/demo/bootstrap", response_model=DemoBootstrapOut)
async def demo_bootstrap(
    request: Request, session: Session = Depends(get_session)
) -> dict[str, Any]:
    projects: ProjectService = request.app.state.projects
    project, scenarios = await projects.bootstrap_demo(session, actor="demo")
    return {
        "project_id": project.id,
        "scenario_ids": [s.id for s in scenarios],
        "message": "已创建演示项目（杭州茶饮：商场店 vs 社区店），并生成两个草稿版本；请确认应用后再导出报告。",
    }


# ============================================================ 阶段一（可运行底座）最小端点
@router.post("/api/projects/{project_id}/profile", response_model=ProfileUpdateResponse)
def post_profile(
    project_id: str,
    payload: UserProfile,
    session: Session = Depends(get_session),
) -> ProfileUpdateResponse:
    """按 UserProfile 增量更新画像（仅更新显式提交字段），写证据与审计。"""

    project = _project_or_404(session, project_id)
    return foundation_service.update_profile(session, project, payload, actor="api")


@router.post("/api/projects/{project_id}/location/query", response_model=LocationQueryResponse)
async def post_location_query(
    project_id: str,
    payload: LocationQueryRequest,
    request: Request,
    session: Session = Depends(get_session),
) -> LocationQueryResponse:
    """查询 17 项位置能力之一（默认 Mock，source=mock，示例/模拟数据），写 tool_calls + evidence。"""

    project = _project_or_404(session, project_id)
    return await foundation_service.query_location(
        session, project, request.app.state.location, payload, actor="api"
    )


@router.post("/api/projects/{project_id}/calculate", response_model=CalculationResponse)
async def post_calculate(
    project_id: str,
    request: Request,
    payload: CalculateRequest | None = None,
    session: Session = Depends(get_session),
) -> CalculationResponse:
    """确定性测算：生成计算记录、证据与草稿版本（需 confirm 后才应用）。"""

    project = _project_or_404(session, project_id)
    settings = request.app.state.settings
    return await foundation_service.calculate_project(
        session,
        project,
        request.app.state.location,
        payload or CalculateRequest(),
        engine_version=settings.engine_version,
        actor="api",
    )


@router.get("/api/projects/{project_id}/versions", response_model=VersionListResponse)
def get_project_versions(
    project_id: str, session: Session = Depends(get_session)
) -> VersionListResponse:
    project = _project_or_404(session, project_id)
    return foundation_service.list_project_versions(session, project)


@router.post(
    "/api/projects/{project_id}/versions/{version}/confirm",
    response_model=ConfirmVersionResponse,
)
def confirm_project_version_route(
    project_id: str,
    version: str,
    session: Session = Depends(get_session),
    payload: ConfirmVersionRequest | None = None,
) -> ConfirmVersionResponse:
    """确认并应用版本；version 可为版本号（如 1）或版本 id；confirmed 不为 true 时返回 409。"""

    project = _project_or_404(session, project_id)
    return foundation_service.confirm_project_version(
        session, project, version, payload or ConfirmVersionRequest(), actor="api_user"
    )
