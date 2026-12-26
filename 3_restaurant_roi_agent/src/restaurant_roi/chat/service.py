from __future__ import annotations

import logging
from typing import Any

from langchain_core.runnables import RunnableConfig
from sqlalchemy.orm import Session

from restaurant_roi.audit import append_chat_message, write_audit
from restaurant_roi.calc_service import CalcError, CalculationService
from restaurant_roi.chat.graph import ChatState, build_chat_graph
from restaurant_roi.chat.llm import llm_explain_result, llm_extract_slots, merge_parsed
from restaurant_roi.chat.parser import ParsedMessage, parse_message
from restaurant_roi.chat.reply import (
    compose_calc_reply,
    compose_clarify_reply,
    compose_compare_reply,
    compose_confirm_prompt,
    compose_explain_reply,
    compose_exported_reply,
    compose_help_reply,
    compose_missing_reply,
    compose_report_reply,
    compose_sites_reply,
    money,
    months,
)
from restaurant_roi.comparison import ComparisonError, build_comparison
from restaurant_roi.config import Settings
from restaurant_roi.location import LocationService
from restaurant_roi.models import Project, Scenario
from restaurant_roi.project_service import ProjectService, ProjectValidationError
from restaurant_roi.report import ReportService
from restaurant_roi.schemas import ProfileIn, ScenarioCreate, ScenarioParams, ScenarioPatch
from restaurant_roi.versioning import (
    ConfirmationRequired,
    NotFoundError,
    VersioningError,
    applied_version,
    clear_pending_action,
    confirm_version,
    get_version,
    latest_version,
    rollback_version,
    set_pending_action,
    version_summary,
)

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(
        self,
        location: LocationService,
        calc: CalculationService,
        projects: ProjectService,
        reports: ReportService,
        settings: Settings,
    ) -> None:
        self.location = location
        self.calc = calc
        self.projects = projects
        self.reports = reports
        self.settings = settings
        self.graph = build_chat_graph(self)

    async def chat(
        self,
        session: Session,
        project_id: str,
        text: str,
        *,
        scenario_id: str | None = None,
        actor: str = "chat_user",
    ) -> dict[str, Any]:
        project = session.get(Project, project_id)
        if not project:
            raise NotFoundError(f"未找到项目：{project_id}")
        append_chat_message(session, project_id=project_id, role="user", content=text)
        initial: ChatState = {"project_id": project_id, "text": text, "scenario_id": scenario_id}
        final = await self.graph.ainvoke(
            initial, config={"configurable": {"session": session, "actor": actor}}
        )
        response = final.get("response") or {
            "project_id": project_id,
            "reply": "（系统未生成回复，请重试）",
            "intent": "clarify",
            "method": "rule",
            "extracted": {},
            "scenario_id": scenario_id,
            "version": None,
            "result": None,
            "pending_action": project.pending_action_json,
            "needs_confirmation": False,
            "missing_slots": [],
            "suggestions": [],
        }
        append_chat_message(
            session,
            project_id=project_id,
            role="assistant",
            content=response["reply"],
            meta={
                "intent": response.get("intent"),
                "method": response.get("method"),
                "scenario_id": response.get("scenario_id"),
                "version_no": (response.get("version") or {}).get("version_no"),
                "needs_confirmation": response.get("needs_confirmation"),
                "extracted": response.get("extracted", {}),
            },
        )
        write_audit(
            session,
            project_id=project_id,
            actor=actor,
            action="chat_turn",
            target_type="project",
            target_id=project_id,
            detail={
                "intent": response.get("intent"),
                "method": response.get("method"),
                "scenario_id": response.get("scenario_id"),
                "version_no": (response.get("version") or {}).get("version_no"),
            },
        )
        session.flush()
        return response

    # ------------------------------------------------------------------ helpers
    def _active_scenario(
        self, session: Session, project: Project, state: ChatState
    ) -> Scenario | None:
        if not project.scenarios:
            return None
        pending = project.pending_action_json or {}
        pending_sid = pending.get("scenario_id")
        if pending_sid:
            match = next((s for s in project.scenarios if s.id == pending_sid), None)
            if match:
                return match
        if state.get("scenario_id"):
            match = next((s for s in project.scenarios if s.id == state["scenario_id"]), None)
            if match:
                return match
        return max(project.scenarios, key=lambda s: s.updated_at or s.created_at)

    async def _next_site(self, session: Session, scenario: Scenario, slots: dict[str, Any]):
        city = slots.get("city", scenario.city)
        store_type = slots.get("store_type", scenario.store_type)
        candidates = await self.location.list_sites(city=city, store_type=store_type)
        if len(candidates) <= 1:
            return None
        ids = [c.site_id for c in candidates]
        if scenario.site_id in ids:
            index = (ids.index(scenario.site_id) + 1) % len(ids)
        else:
            index = 0
        return candidates[index]

    # ------------------------------------------------------------------ graph nodes
    async def _node_parse(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        project = session.get(Project, state["project_id"])
        sites = await self.location.list_sites()
        parsed = parse_message(state["text"], sites=sites, has_scenario=bool(project.scenarios))
        if self.settings.llm_enabled:
            llm_parsed = llm_extract_slots(state["text"], self.settings)
            parsed = merge_parsed(parsed, llm_parsed)
        scenario = self._active_scenario(session, project, state)
        return {
            "parsed": parsed.to_dict(),
            "sites": [s.model_dump() for s in sites],
            "scenario_id_used": scenario.id if scenario else None,
        }

    def _route_after_parse(self, state: ChatState) -> str:
        intent = (state.get("parsed") or {}).get("intent", "clarify")
        if intent in {"confirm", "cancel", "apply", "rollback", "export", "report"}:
            return "action"
        if intent == "compare":
            return "compare"
        if intent in {"help", "list_sites", "explain", "clarify"}:
            return "simple"
        if intent in {"provide_info", "new_scenario", "recalculate"}:
            return "workflow"
        return "simple"

    async def _apply_and_calculate(
        self,
        session: Session,
        project: Project,
        scenario: Scenario | None,
        parsed: ParsedMessage,
        actor: str,
    ) -> tuple[Any, dict[str, Any] | None, bool, str | None, list[str]]:
        slots = dict(parsed.slots)
        profile_patch: dict[str, Any] = {}
        for key in ("city", "category", "brand", "experience", "involvement", "risk_preference"):
            if key in slots:
                profile_patch[key] = slots[key]
        current_budget = scenario.budget if scenario else (project.profile_json or {}).get("budget")
        current_area = scenario.area_sqm if scenario else (project.profile_json or {}).get("area_sqm")
        if "budget" in slots:
            current_budget = slots["budget"]
        if "area_sqm" in slots:
            current_area = slots["area_sqm"]
        if "budget" in parsed.adds:
            current_budget = (current_budget or 0) + parsed.adds["budget"]
            slots["budget"] = current_budget
        if "area_sqm" in parsed.adds:
            current_area = (current_area or 0) + parsed.adds["area_sqm"]
            slots["area_sqm"] = current_area
        if "budget" in slots or "budget" in parsed.adds:
            profile_patch["budget"] = current_budget
        if "area_sqm" in slots or "area_sqm" in parsed.adds:
            profile_patch["area_sqm"] = current_area
        if "site_id" in slots:
            profile_patch["site_id"] = slots["site_id"]
        if profile_patch:
            self.projects.update_profile(session, project, ProfileIn(**profile_patch), actor=actor)

        params_patch = dict(parsed.params_patch)
        if "monthly_rent" in parsed.adds and scenario is not None:
            base_rent = (scenario.params_json or {}).get("monthly_rent")
            if base_rent is None:
                snap = await self.location.get_snapshot(scenario.site_id, category=scenario.category)
                if snap.rent_per_sqm_sample is not None:
                    base_rent = snap.rent_per_sqm_sample * scenario.area_sqm
            if base_rent is not None:
                params_patch["monthly_rent"] = max(0.0, float(base_rent) + parsed.adds["monthly_rent"])

        if scenario is None:
            profile = project.profile_json or {}
            merged = {
                **profile,
                **{
                    k: v
                    for k, v in slots.items()
                    if k in ("city", "category", "brand", "store_type", "area_sqm", "budget", "site_id")
                },
            }
            missing = [
                k for k in ("city", "category", "store_type", "area_sqm", "budget") if not merged.get(k)
            ]
            if missing:
                return None, None, False, None, missing
            scenario = await self.projects.create_scenario(
                session,
                project,
                ScenarioCreate(
                    site_id=merged.get("site_id"),
                    city=merged.get("city"),
                    store_type=merged.get("store_type"),
                    category=merged.get("category"),
                    brand=merged.get("brand"),
                    area_sqm=merged.get("area_sqm"),
                    budget=merged.get("budget"),
                    params=ScenarioParams(**params_patch),
                ),
                actor=actor,
            )
        else:
            patch_data: dict[str, Any] = {}
            for key in ("city", "store_type", "category", "brand", "area_sqm", "budget"):
                if key in slots:
                    patch_data[key] = slots[key]
            if "site_id" in slots:
                patch_data["site_id"] = slots["site_id"]
            elif parsed.site_hint == "next":
                next_site = await self._next_site(session, scenario, slots)
                if next_site is not None:
                    patch_data["site_id"] = next_site.site_id
                else:
                    profile = project.profile_json or {}
                    # 如果同时指定了城市/店型，回退到该城市/店型的默认点位
                    target_city = slots.get("city", scenario.city)
                    target_store = slots.get("store_type", scenario.store_type)
                    candidates = await self.location.list_sites(city=target_city, store_type=target_store)
                    if candidates:
                        patch_data["site_id"] = candidates[0].site_id
            patch = ScenarioPatch(
                **patch_data,
                params=ScenarioParams(**params_patch) if params_patch else None,
            )
            scenario = await self.projects.update_scenario(session, project, scenario, patch, actor=actor)

        version, result, created = await self.calc.calculate(
            session, project, scenario, actor=actor, note=f"chat:{parsed.intent}"
        )
        return version, result, created, scenario.id, []

    async def _new_scenario(
        self,
        session: Session,
        project: Project,
        base: Scenario | None,
        parsed: ParsedMessage,
        actor: str,
    ) -> tuple[Scenario, Any, dict[str, Any], bool]:
        slots = dict(parsed.slots)
        profile = project.profile_json or {}
        city = slots.get("city") or (base.city if base else profile.get("city"))
        store_type = slots.get("store_type") or (base.store_type if base else profile.get("store_type"))
        category = slots.get("category") or (base.category if base else profile.get("category"))
        brand = slots.get("brand") if "brand" in slots else (base.brand if base else profile.get("brand"))
        area = slots.get("area_sqm") if "area_sqm" in slots else (base.area_sqm if base else profile.get("area_sqm"))
        budget = slots.get("budget") if "budget" in slots else (base.budget if base else profile.get("budget"))
        if "area_sqm" in parsed.adds:
            area = (area or 0) + parsed.adds["area_sqm"]
        if "budget" in parsed.adds:
            budget = (budget or 0) + parsed.adds["budget"]
        profile_patch = {
            k: slots[k]
            for k in ("city", "category", "brand", "experience", "involvement", "risk_preference", "budget", "area_sqm")
            if k in slots
        }
        if profile_patch:
            self.projects.update_profile(session, project, ProfileIn(**profile_patch), actor=actor)
        params_patch = dict(parsed.params_patch)
        if "monthly_rent" in parsed.adds:
            base_rent = (base.params_json or {}).get("monthly_rent") if base else None
            params_patch["monthly_rent"] = max(
                0.0, float(base_rent or 0) + parsed.adds["monthly_rent"]
            )
        new_scenario = await self.projects.create_scenario(
            session,
            project,
            ScenarioCreate(
                site_id=slots.get("site_id"),
                city=city,
                store_type=store_type,
                category=category,
                brand=brand,
                area_sqm=area,
                budget=budget,
                params=ScenarioParams(**params_patch),
            ),
            actor=actor,
        )
        version, result, created = await self.calc.calculate(
            session, project, new_scenario, actor=actor, note="chat:new_scenario"
        )
        return new_scenario, version, result, created

    async def _node_workflow(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = config["configurable"].get("actor", "chat_user")
        project = session.get(Project, state["project_id"])
        scenario = (
            session.get(Scenario, state["scenario_id_used"]) if state.get("scenario_id_used") else None
        )
        parsed = ParsedMessage.from_dict(state["parsed"])
        try:
            if parsed.intent == "new_scenario":
                new_scenario, version, result, created = await self._new_scenario(
                    session, project, scenario, parsed, actor
                )
                reply = compose_calc_reply(
                    result,
                    version_summary(version),
                    new_scenario.name,
                    created_new=created,
                    extra_note=f"已新建方案「{new_scenario.name}」并完成测算。",
                )
                return {
                    "scenario_id_used": new_scenario.id,
                    "version": version_summary(version),
                    "result": result,
                    "reply": reply,
                }
            version, result, created, scenario_id, missing = await self._apply_and_calculate(
                session, project, scenario, parsed, actor
            )
            if missing:
                return {
                    "missing_slots": missing,
                    "reply": compose_missing_reply(missing, project.profile_json or {}),
                }
            sc = session.get(Scenario, scenario_id)
            reply = compose_calc_reply(
                result, version_summary(version), sc.name, created_new=created
            )
            return {
                "scenario_id_used": scenario_id,
                "version": version_summary(version),
                "result": result,
                "reply": reply,
            }
        except (ProjectValidationError, CalcError, NotFoundError, ValueError) as exc:
            return {
                "reply": f"⚠️ 暂时无法完成这次调整：{exc}\n\n" + compose_clarify_reply(scenario is not None)
            }

    def _execute_pending(
        self, session: Session, project: Project, pending: dict[str, Any], actor: str
    ) -> dict[str, Any]:
        action = pending.get("action")
        confirm_reason = pending.get("confirm_reason") or "confirmed"
        if action == "apply_version":
            version = confirm_version(
                session, pending["version_id"], confirmed=True, actor=actor, reason=confirm_reason
            )
            scenario = session.get(Scenario, version.scenario_id)
            result = version.result_json or {}
            s = result.get("summary", {})
            brief = (
                f"- 一次性总投入 {money(s.get('total_initial'))}；中性回本 {months(s.get('payback_months'))}；"
                f"综合评分 {s.get('score_total', 0):.1f} 分（{s.get('recommendation_label', '')}）。"
            )
            reply = (
                f"✅ 已应用方案「{scenario.name}」的 **v{version.version_no}**（状态：已应用）。\n"
                "之前已应用版本已保留为历史版本，可随时回退；本次应用已写入审计日志。\n\n"
                f"{brief}\n\n下一步可回复「生成报告」预览，或「导出报告」并确认后导出。"
            )
            return {
                "reply": reply,
                "scenario_id_used": scenario.id,
                "scenario_id": scenario.id,
                "version": version_summary(version),
                "result": result,
                "needs_confirmation": False,
            }
        if action == "rollback":
            new_version = rollback_version(
                session,
                project_id=project.id,
                scenario_id=pending["scenario_id"],
                target_version_no=int(pending["target_version_no"]),
                confirmed=True,
                actor=actor,
                reason=confirm_reason,
            )
            scenario = session.get(Scenario, new_version.scenario_id)
            result = new_version.result_json or {}
            s = result.get("summary", {})
            brief = (
                f"- 一次性总投入 {money(s.get('total_initial'))}；中性回本 {months(s.get('payback_months'))}；"
                f"综合评分 {s.get('score_total', 0):.1f} 分（{s.get('recommendation_label', '')}）。"
            )
            reply = (
                f"✅ 已回退到 v{new_version.parent_version_no}：系统基于该版本创建了新的已应用版本 "
                f"**v{new_version.version_no}**（父版本 v{new_version.parent_version_no}），全部历史版本保留。\n\n"
                f"{brief}\n\n可回复「重新算一下」或修改参数继续测算。"
            )
            return {
                "reply": reply,
                "scenario_id_used": scenario.id,
                "scenario_id": scenario.id,
                "version": version_summary(new_version),
                "result": result,
                "needs_confirmation": False,
            }
        if action == "export_report":
            scenario = session.get(Scenario, pending["scenario_id"])
            report = self.reports.export(
                session,
                project,
                scenario,
                version_id=pending["version_id"],
                confirmed=True,
                actor=actor,
                reason=confirm_reason,
            )
            version = get_version(session, report["version_id"])
            return {
                "reply": compose_exported_reply(report),
                "scenario_id_used": scenario.id,
                "scenario_id": scenario.id,
                "version": version_summary(version),
                "result": None,
                "report": report,
                "needs_confirmation": False,
            }
        clear_pending_action(session, project)
        return {"reply": "未识别的待确认操作，已取消。", "needs_confirmation": False}

    def execute_pending_confirmed(
        self,
        session: Session,
        project: Project,
        *,
        confirmed: bool,
        actor: str = "api_user",
        reason: str | None = None,
    ) -> dict[str, Any]:
        pending = project.pending_action_json
        if not pending:
            raise VersioningError("当前没有待确认的操作")
        if not confirmed:
            raise ConfirmationRequired(
                pending.get("action", "pending"),
                pending.get("prompt") or "请确认后再执行",
            )
        payload = {**pending, "confirm_reason": reason or "user confirmed"}
        return self._execute_pending(session, project, payload, actor)

    def _node_action(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        actor = config["configurable"].get("actor", "chat_user")
        project = session.get(Project, state["project_id"])
        scenario = (
            session.get(Scenario, state["scenario_id_used"]) if state.get("scenario_id_used") else None
        )
        parsed = ParsedMessage.from_dict(state["parsed"])
        intent = parsed.intent
        try:
            if intent == "confirm":
                pending = project.pending_action_json
                if not pending:
                    return {
                        "reply": "当前没有待确认的操作。你可以先测算，再说「应用方案」「导出报告」或「回退到上一版」。"
                    }
                expected = {
                    "apply_version": "apply",
                    "rollback": "rollback",
                    "export_report": "export",
                }.get(pending.get("action"), "any")
                target = parsed.confirm_target or "any"
                if target not in ("any", expected):
                    return {
                        "reply": f"当前待确认的操作是：{pending.get('prompt', '')}。请回复对应的确认指令（或「取消」）。"
                    }
                return self._execute_pending(session, project, pending, actor)
            if intent == "cancel":
                if project.pending_action_json:
                    clear_pending_action(session, project)
                    write_audit(
                        session,
                        project_id=project.id,
                        actor=actor,
                        action="cancel_pending",
                        target_type="project",
                        target_id=project.id,
                        detail={},
                    )
                    return {"reply": "已取消待确认操作，未做任何更改。"}
                return {"reply": "当前没有待确认操作。"}
            if intent == "apply":
                if not scenario:
                    return {"reply": "还没有可应用的方案，请先提供开店信息完成测算。"}
                latest = latest_version(session, scenario.id)
                if not latest:
                    return {"reply": "当前方案还没有测算版本，请先完成测算。"}
                if latest.status == "applied":
                    return {
                        "reply": f"当前最新版本 v{latest.version_no} 已是已应用版本，无需重复应用。",
                        "version": version_summary(latest),
                        "result": latest.result_json,
                    }
                pending = set_pending_action(
                    session,
                    project,
                    {
                        "action": "apply_version",
                        "scenario_id": scenario.id,
                        "version_id": latest.id,
                        "version_no": latest.version_no,
                        "prompt": (
                            f"将方案「{scenario.name}」的 v{latest.version_no} 设为已应用版本"
                            "（当前已应用版本会保留为历史版本，可随时回退）"
                        ),
                    },
                )
                return {"reply": compose_confirm_prompt(pending), "needs_confirmation": True}
            if intent == "rollback":
                if not scenario:
                    return {"reply": "还没有可回退的方案，请先完成测算。"}
                versions = sorted(scenario.versions, key=lambda v: v.version_no)
                target_v = None
                if parsed.requested_version is not None:
                    target_v = next(
                        (v for v in versions if v.version_no == parsed.requested_version), None
                    )
                    if target_v is None:
                        available = ", ".join(f"v{v.version_no}" for v in versions) or "暂无"
                        return {
                            "reply": f"方案「{scenario.name}」没有 v{parsed.requested_version} 版本；现有版本：{available}。"
                        }
                else:
                    current = applied_version(session, scenario.id)
                    if current:
                        earlier = [v for v in versions if v.version_no < current.version_no]
                        target_v = earlier[-1] if earlier else None
                    else:
                        latest = latest_version(session, scenario.id)
                        if latest and latest.parent_version_no is not None:
                            target_v = next(
                                (v for v in versions if v.version_no == latest.parent_version_no), None
                            )
                if target_v is None:
                    return {"reply": "没有可回退的历史版本（当前已是最早版本）。"}
                if target_v.status == "applied":
                    return {"reply": f"v{target_v.version_no} 已经是当前已应用版本，无需回退。"}
                pending = set_pending_action(
                    session,
                    project,
                    {
                        "action": "rollback",
                        "scenario_id": scenario.id,
                        "target_version_no": target_v.version_no,
                        "prompt": (
                            f"将方案「{scenario.name}」回退到 v{target_v.version_no}"
                            "（系统会基于该版本创建一个新的已应用版本，历史版本全部保留）"
                        ),
                    },
                )
                return {"reply": compose_confirm_prompt(pending), "needs_confirmation": True}
            if intent == "export":
                if not scenario:
                    return {"reply": "还没有可导出的报告，请先完成测算并确认应用版本。"}
                applied = applied_version(session, scenario.id)
                if not applied:
                    latest = latest_version(session, scenario.id)
                    if not latest:
                        return {"reply": "当前方案还没有测算版本，请先完成测算。"}
                    return {
                        "reply": (
                            f"当前最新版本 v{latest.version_no} 还是草稿，报告只能从已应用版本导出。"
                            "请先回复「应用方案」并确认应用，再导出报告。"
                        )
                    }
                pending = set_pending_action(
                    session,
                    project,
                    {
                        "action": "export_report",
                        "scenario_id": scenario.id,
                        "version_id": applied.id,
                        "version_no": applied.version_no,
                        "prompt": f"导出方案「{scenario.name}」v{applied.version_no} 的测算报告（Markdown）",
                    },
                )
                return {"reply": compose_confirm_prompt(pending), "needs_confirmation": True}
            if intent == "report":
                if not scenario:
                    return {"reply": "还没有可生成报告的方案，请先提供开店信息完成测算。"}
                latest = applied_version(session, scenario.id) or latest_version(session, scenario.id)
                if not latest:
                    return {"reply": "当前方案还没有测算版本，请先完成测算。"}
                report = self.reports.preview(session, project, scenario, version_id=latest.id)
                return {
                    "report": report,
                    "version": version_summary(latest),
                    "result": None,
                    "reply": compose_report_reply(report),
                }
        except (VersioningError, NotFoundError, ValueError) as exc:
            return {"reply": f"⚠️ 操作未完成：{exc}"}
        return {"reply": compose_clarify_reply(scenario is not None)}

    def _node_compare(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        project = session.get(Project, state["project_id"])
        try:
            comparison = build_comparison(session, project, [s.id for s in project.scenarios])
            reply = compose_compare_reply(comparison)
        except ComparisonError as exc:
            reply = (
                f"暂时无法对比：{exc}\n\n"
                "你可以说「再算一个社区店方案」新增对比方案，或先完成各方案测算。"
            )
        return {"reply": reply}

    async def _node_simple(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        parsed = ParsedMessage.from_dict(state["parsed"])
        scenario = (
            session.get(Scenario, state["scenario_id_used"]) if state.get("scenario_id_used") else None
        )
        if parsed.intent == "list_sites":
            sites = await self.location.list_sites(
                city=parsed.slots.get("city"), store_type=parsed.slots.get("store_type")
            )
            return {"reply": compose_sites_reply(sites, self.location.info())}
        if parsed.intent == "help":
            return {"reply": compose_help_reply(self.location.info())}
        if parsed.intent == "explain":
            version = (
                applied_version(session, scenario.id) or latest_version(session, scenario.id)
                if scenario
                else None
            )
            if version:
                result = version.result_json or {}
                reply = compose_explain_reply(result)
                llm_text = llm_explain_result(result, self.settings)
                if llm_text:
                    reply = f"**通俗解释（LLM 仅复述已校验数字）**：{llm_text}\n\n" + reply
                return {"reply": reply, "version": version_summary(version)}
            return {
                "reply": "当前还没有测算结果。先告诉我城市、品类、店型、面积和预算，我就能生成测算并解释每一步口径。"
            }
        return {
            "reply": compose_clarify_reply(scenario is not None),
            "missing_slots": [] if scenario else ["city", "category", "store_type", "area_sqm", "budget"],
        }

    def _node_compose(self, state: ChatState, config: RunnableConfig) -> dict[str, Any]:
        session: Session = config["configurable"]["session"]
        project = session.get(Project, state["project_id"])
        parsed = state.get("parsed") or {}
        intent = parsed.get("intent", "clarify")
        scenario_id = state.get("scenario_id_used")
        scenario = session.get(Scenario, scenario_id) if scenario_id else None
        reply = state.get("reply")
        if not reply:
            if state.get("result") and scenario is not None:
                latest = latest_version(session, scenario.id)
                reply = compose_calc_reply(
                    state["result"], version_summary(latest), scenario.name, created_new=True
                )
            else:
                reply = compose_clarify_reply(scenario is not None)
        version = state.get("version")
        if version is None and scenario is not None:
            latest = applied_version(session, scenario.id) or latest_version(session, scenario.id)
            if latest:
                version = version_summary(latest)
        pending = project.pending_action_json
        needs_confirmation = bool(state.get("needs_confirmation")) or (
            pending is not None and intent not in ("cancel", "confirm")
        )
        if pending is not None:
            keyword = {
                "apply_version": "确认应用",
                "rollback": "确认回退",
                "export_report": "确认导出",
            }.get(pending.get("action"), "确认")
            suggestions = [keyword, "取消"]
        elif intent in ("help", "list_sites"):
            suggestions = [
                "我想在杭州开一家奶茶店，商场店，30 平米，预算 30 万，第一次开店，我自己全职看店，风险保守",
                "有哪些候选点位？",
            ]
        elif intent == "compare":
            suggestions = ["生成报告", "应用方案", "再算一个街边店方案"]
        elif state.get("report") is not None:
            suggestions = ["导出报告", "重新算一下"]
        elif state.get("result") is not None:
            suggestions = ["对比方案", "生成报告", "应用方案", "再算一个社区店方案"]
        else:
            suggestions = ["重新算一下", "对比方案", "生成报告"]
        extracted = {
            k: parsed.get(k)
            for k in ("slots", "params_patch", "adds", "site_hint", "matched")
            if parsed.get(k)
        }
        response = {
            "project_id": state["project_id"],
            "reply": reply,
            "intent": intent,
            "method": parsed.get("method", "rule"),
            "extracted": extracted,
            "scenario_id": scenario_id,
            "version": version,
            "result": state.get("result"),
            "report": state.get("report"),
            "pending_action": pending,
            "needs_confirmation": needs_confirmation,
            "missing_slots": state.get("missing_slots", []),
            "suggestions": state.get("suggestions") or suggestions,
        }
        return {"reply": reply, "response": response}
