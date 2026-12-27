from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from restaurant_roi.api.routes import router
from restaurant_roi.api.routes_v2 import router as router_v2
from restaurant_roi.workflow_v2 import WorkflowService
from restaurant_roi.calc_service import CalcError, InputValidationError, SiteResolutionError
from restaurant_roi.chat import ChatService
from restaurant_roi.comparison import ComparisonError
from restaurant_roi.config import Settings, get_settings
from restaurant_roi.db import Database
from restaurant_roi.location import LocationError, LocationService
from restaurant_roi.logging_conf import configure_logging, log_event
from restaurant_roi.project_service import ProjectService, ProjectValidationError
from restaurant_roi.report import ReportConsistencyError, ReportExportError, ReportService
from restaurant_roi.trace import get_trace_id, new_trace_id, reset_trace_id, set_trace_id
from restaurant_roi.versioning import ConfirmationRequired, NotFoundError, VersioningError
from restaurant_roi.calc_service import CalculationService

import logging

logger = logging.getLogger("restaurant_roi.api")


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """统一错误 JSON：detail.code/detail.message + 顶层 trace_id。"""
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": {"code": code, "message": message},
            "trace_id": get_trace_id(),
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    db = Database(settings.db_url)
    location = LocationService.from_settings(settings)
    calc = CalculationService(location, engine_version=settings.engine_version)
    projects = ProjectService(location, calc)
    reports = ReportService()
    chat_service = ChatService(location, calc, projects, reports, settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description=(
            "对话式餐饮加盟选址与投资回报测算 Agent：确定性财务计算 + 位置数据（Mock/云睿 MCP 适配器）"
            " + 证据链 + 版本/确认门禁 + 报告数字一致性校验。默认使用示例/模拟数据，不构成投资建议。"
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-Id"],
    )

    @app.middleware("http")
    async def _trace_middleware(request: Request, call_next):
        """为每个请求分配/沿用 trace_id：写入 ContextVar（审计/工具调用自动关联）与响应头。"""

        incoming = (request.headers.get("X-Trace-Id") or request.headers.get("X-Request-Id") or "").strip()
        trace_id = incoming[:48] if incoming else new_trace_id()
        token = set_trace_id(trace_id)
        try:
            response = await call_next(request)
            response.headers["X-Trace-Id"] = trace_id
            return response
        finally:
            reset_trace_id(token)
    app.state.settings = settings
    app.state.db = db
    app.state.location = location
    app.state.calc = calc
    app.state.projects = projects
    app.state.reports = reports
    app.state.chat = chat_service
    app.state.workflow = WorkflowService(location, settings)

    @app.on_event("startup")
    async def _startup() -> None:
        info = location.info()
        log_event(
            logger,
            "service_started",
            location_provider=info["provider_active"],
            data_mode=info["data_mode"],
            is_sample=info["is_sample"],
            fallback_reason=info["fallback_reason"],
            llm_enabled=settings.llm_enabled,
        )

    @app.exception_handler(ConfirmationRequired)
    async def _handle_confirmation(request: Request, exc: ConfirmationRequired) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "detail": {
                    "code": "confirmation_required",
                    "action": exc.action,
                    "message": exc.message,
                },
                "trace_id": get_trace_id(),
            },
        )

    @app.exception_handler(NotFoundError)
    async def _handle_not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return _error_response(404, "not_found", str(exc))

    @app.exception_handler(ProjectValidationError)
    @app.exception_handler(InputValidationError)
    @app.exception_handler(ComparisonError)
    async def _handle_validation(request: Request, exc: Exception) -> JSONResponse:
        return _error_response(422, "validation_error", str(exc))

    @app.exception_handler(SiteResolutionError)
    @app.exception_handler(LocationError)
    async def _handle_location(request: Request, exc: Exception) -> JSONResponse:
        return _error_response(422, "location_error", str(exc))

    @app.exception_handler(ReportExportError)
    @app.exception_handler(ReportConsistencyError)
    async def _handle_report(request: Request, exc: Exception) -> JSONResponse:
        code = "consistency_failed" if isinstance(exc, ReportConsistencyError) else "report_export_error"
        return _error_response(409, code, str(exc))

    @app.exception_handler(VersioningError)
    @app.exception_handler(CalcError)
    @app.exception_handler(ValueError)
    async def _handle_generic(request: Request, exc: Exception) -> JSONResponse:
        return _error_response(409, "operation_error", str(exc))

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # 保持 FastAPI 默认的 detail 列表结构，补充统一 error 与 trace_id（旧契约兼容）
        return JSONResponse(
            status_code=422,
            content={
                "detail": jsonable_encoder(exc.errors()),
                "error": {"code": "validation_error", "message": "请求参数校验失败"},
                "trace_id": get_trace_id(),
            },
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error trace_id=%s", get_trace_id())
        return _error_response(500, "internal_error", "服务器内部错误，请稍后重试；排查时请提供 trace_id")

    app.include_router(router)
    app.include_router(router_v2)
    return app
