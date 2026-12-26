from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from restaurant_roi.api.routes import router
from restaurant_roi.calc_service import CalcError, InputValidationError, SiteResolutionError
from restaurant_roi.chat import ChatService
from restaurant_roi.comparison import ComparisonError
from restaurant_roi.config import Settings, get_settings
from restaurant_roi.db import Database
from restaurant_roi.location import LocationError, LocationService
from restaurant_roi.logging_conf import configure_logging, log_event
from restaurant_roi.project_service import ProjectService, ProjectValidationError
from restaurant_roi.report import ReportConsistencyError, ReportExportError, ReportService
from restaurant_roi.versioning import ConfirmationRequired, NotFoundError, VersioningError
from restaurant_roi.calc_service import CalculationService

import logging

logger = logging.getLogger("restaurant_roi.api")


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
    )
    app.state.settings = settings
    app.state.db = db
    app.state.location = location
    app.state.calc = calc
    app.state.projects = projects
    app.state.reports = reports
    app.state.chat = chat_service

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
                }
            },
        )

    @app.exception_handler(NotFoundError)
    async def _handle_not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404, content={"detail": {"code": "not_found", "message": str(exc)}}
        )

    @app.exception_handler(ProjectValidationError)
    @app.exception_handler(InputValidationError)
    @app.exception_handler(ComparisonError)
    async def _handle_validation(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=422, content={"detail": {"code": "validation_error", "message": str(exc)}}
        )

    @app.exception_handler(SiteResolutionError)
    @app.exception_handler(LocationError)
    async def _handle_location(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=422, content={"detail": {"code": "location_error", "message": str(exc)}}
        )

    @app.exception_handler(ReportExportError)
    @app.exception_handler(ReportConsistencyError)
    async def _handle_report(request: Request, exc: Exception) -> JSONResponse:
        code = "consistency_failed" if isinstance(exc, ReportConsistencyError) else "report_export_error"
        return JSONResponse(status_code=409, content={"detail": {"code": code, "message": str(exc)}})

    @app.exception_handler(VersioningError)
    @app.exception_handler(CalcError)
    @app.exception_handler(ValueError)
    async def _handle_generic(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=409, content={"detail": {"code": "operation_error", "message": str(exc)}}
        )

    app.include_router(router)
    return app
