from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from restaurant_roi.assumptions import (
    STORE_TYPE_LABELS,
    category_label,
    resolve_category,
    store_type_label,
)
from restaurant_roi.audit import list_chat_messages, write_audit
from restaurant_roi.calc_service import CalculationService
from restaurant_roi.foundation_service import sync_profile_record
from restaurant_roi.location import LocationService
from restaurant_roi.location.base import SiteCandidate
from restaurant_roi.models import Project, Scenario, utcnow
from restaurant_roi.persona import normalize_profile
from restaurant_roi.schemas import (
    ProfileIn,
    ProjectCreate,
    ScenarioCreate,
    ScenarioParams,
    ScenarioPatch,
)
from restaurant_roi.versioning import (
    applied_version,
    latest_version,
    version_summary,
)


class ProjectError(Exception):
    pass


class ProjectValidationError(ProjectError):
    pass


def scenario_out(session: Session, scenario: Scenario) -> dict[str, Any]:
    latest = latest_version(session, scenario.id)
    applied = applied_version(session, scenario.id)
    return {
        "id": scenario.id,
        "project_id": scenario.project_id,
        "name": scenario.name,
        "city": scenario.city,
        "site_id": scenario.site_id,
        "site_name": scenario.site_name,
        "store_type": scenario.store_type,
        "category": scenario.category,
        "brand": scenario.brand,
        "area_sqm": scenario.area_sqm,
        "budget": scenario.budget,
        "params": scenario.params_json or {},
        "latest_version": version_summary(latest) if latest else None,
        "applied_version": version_summary(applied) if applied else None,
        "created_at": scenario.created_at,
        "updated_at": scenario.updated_at,
    }


def project_detail(session: Session, project: Project) -> dict[str, Any]:
    messages = list_chat_messages(session, project.id)
    return {
        "id": project.id,
        "name": project.name,
        "profile": project.profile_json or {},
        "pending_action": project.pending_action_json,
        "scenarios": [scenario_out(session, s) for s in project.scenarios],
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "meta": m.meta_json or {},
                "created_at": m.created_at,
            }
            for m in messages
        ],
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


class ProjectService:
    def __init__(self, location: LocationService, calc: CalculationService) -> None:
        self.location = location
        self.calc = calc

    async def resolve_site(
        self, *, city: str | None, store_type: str | None, site_id: str | None = None
    ) -> SiteCandidate:
        if site_id:
            candidates = await self.location.list_sites()
            match = next((c for c in candidates if c.site_id == site_id), None)
            if not match:
                raise ProjectValidationError(
                    f"未找到点位 {site_id}；可选点位：{', '.join(c.site_id for c in candidates)}"
                )
            if city and match.city != city:
                raise ProjectValidationError(f"点位 {site_id} 位于{match.city}，与指定城市「{city}」不一致")
            if store_type and match.store_type != store_type:
                raise ProjectValidationError(
                    f"点位 {site_id} 的店型为 {store_type_label(match.store_type)}，与指定店型「{store_type_label(store_type)}」不一致"
                )
            return match
        if not city:
            raise ProjectValidationError("请提供城市（当前示例数据支持：杭州、成都）")
        if not store_type:
            raise ProjectValidationError("请提供店型：mall（商场店）/ community（社区店）/ street（街边店）")
        if store_type not in STORE_TYPE_LABELS:
            raise ProjectValidationError(f"不支持的店型：{store_type}")
        candidates = await self.location.list_sites(city=city, store_type=store_type)
        if not candidates:
            all_sites = await self.location.list_sites()
            cities = sorted({c.city for c in all_sites})
            raise ProjectValidationError(
                f"当前位置数据没有「{city} / {store_type_label(store_type)}」的候选点位；"
                f"可用城市：{', '.join(cities)}，可用店型：商场店/社区店/街边店"
            )
        return candidates[0]

    def update_profile(
        self, session: Session, project: Project, patch: ProfileIn, *, actor: str = "api"
    ) -> dict[str, Any]:
        incoming = patch.model_dump(exclude_unset=True, exclude_none=True)
        if "category" in incoming:
            resolved = resolve_category(incoming["category"])
            if not resolved:
                raise ProjectValidationError(f"暂不支持该品类：{incoming['category']}")
            incoming["category"] = resolved
        if "city" in incoming:
            incoming["city"] = str(incoming["city"]).strip().replace("市", "")
        if "brand" in incoming:
            incoming["brand"] = str(incoming["brand"]).strip()
        if "site_id" in incoming:
            incoming["site_id"] = str(incoming["site_id"]).strip().upper()
        merged = {**(project.profile_json or {}), **incoming}
        project.profile_json = merged
        project.updated_at = utcnow()
        sync_profile_record(session, project, merged)
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="update_profile",
            target_type="project",
            target_id=project.id,
            detail={"fields": incoming},
        )
        session.flush()
        return merged

    async def create_project(
        self, session: Session, payload: ProjectCreate, *, actor: str = "api"
    ) -> Project:
        profile = payload.profile.model_dump(exclude_none=True)
        if "category" in profile:
            resolved = resolve_category(profile["category"])
            if not resolved:
                raise ProjectValidationError(f"暂不支持该品类：{profile['category']}")
            profile["category"] = resolved
        if "city" in profile:
            profile["city"] = str(profile["city"]).strip().replace("市", "")
        if "brand" in profile:
            profile["brand"] = str(profile["brand"]).strip()
        project = Project(
            id=str(uuid4()),
            name=(payload.name or "我的开店方案").strip() or "我的开店方案",
            profile_json=profile,
        )
        session.add(project)
        session.flush()
        sync_profile_record(session, project, profile)
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="create_project",
            target_type="project",
            target_id=project.id,
            detail={"name": project.name, "profile_fields": sorted(profile.keys())},
        )
        if payload.scenario is not None:
            scenario = await self.create_scenario(session, project, payload.scenario, actor=actor)
            if payload.auto_calculate:
                await self.calc.calculate(session, project, scenario, actor=actor)
        session.flush()
        return project

    async def create_scenario(
        self, session: Session, project: Project, payload: ScenarioCreate, *, actor: str = "api"
    ) -> Scenario:
        profile = project.profile_json or {}
        profile_norm = normalize_profile(profile)
        city = payload.city or profile_norm.get("city")
        store_type = payload.store_type or profile_norm.get("store_type")
        site_id = payload.site_id
        if site_id:
            candidate = await self.resolve_site(city=None, store_type=None, site_id=site_id)
            if payload.city and payload.city != candidate.city:
                raise ProjectValidationError(
                    f"点位 {site_id} 位于{candidate.city}，与指定城市「{payload.city}」不一致"
                )
            if payload.store_type and payload.store_type != candidate.store_type:
                raise ProjectValidationError(
                    f"点位 {site_id} 的店型为 {store_type_label(candidate.store_type)}，与指定店型不一致"
                )
            city, store_type = candidate.city, candidate.store_type
        else:
            candidate = await self.resolve_site(city=city, store_type=store_type)
            city, store_type = candidate.city, candidate.store_type

        raw_category = payload.category or profile_norm.get("category")
        category = resolve_category(raw_category)
        if not category:
            raise ProjectValidationError(
                f"请提供品类（如：茶饮/咖啡/快餐/烘焙/火锅/小吃）{'；当前值：' + str(raw_category) if raw_category else ''}"
            )
        area = payload.area_sqm if payload.area_sqm is not None else profile_norm.get("area_sqm")
        if area is None or area <= 0:
            raise ProjectValidationError("请提供店型面积（㎡）")
        budget = payload.budget if payload.budget is not None else profile_norm.get("budget")
        if budget is None or budget <= 0:
            raise ProjectValidationError("请提供总预算（元）")
        brand = payload.brand if payload.brand is not None else (profile_norm.get("brand") or "")
        name = payload.name or f"{city}{category_label(category)}·{store_type_label(store_type)}（{candidate.business_area}）"
        params = payload.params.as_dict() if isinstance(payload.params, ScenarioParams) else {}
        scenario = Scenario(
            id=str(uuid4()),
            project_id=project.id,
            name=name,
            city=city,
            site_id=candidate.site_id,
            site_name=candidate.name,
            store_type=store_type,
            category=category,
            brand=brand,
            area_sqm=float(area),
            budget=float(budget),
            params_json=params,
        )
        session.add(scenario)
        session.flush()
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="create_scenario",
            target_type="scenario",
            target_id=scenario.id,
            detail={
                "name": scenario.name,
                "site_id": scenario.site_id,
                "store_type": store_type,
                "category": category,
                "area_sqm": scenario.area_sqm,
                "budget": scenario.budget,
            },
        )
        return scenario

    async def update_scenario(
        self,
        session: Session,
        project: Project,
        scenario: Scenario,
        patch: ScenarioPatch,
        *,
        actor: str = "api",
    ) -> Scenario:
        changed: list[str] = []
        if patch.name is not None and patch.name != scenario.name:
            scenario.name = patch.name
            changed.append("name")
        if patch.category is not None:
            resolved = resolve_category(patch.category)
            if not resolved:
                raise ProjectValidationError(f"暂不支持该品类：{patch.category}")
            if resolved != scenario.category:
                scenario.category = resolved
                changed.append("category")
        if patch.area_sqm is not None and patch.area_sqm != scenario.area_sqm:
            scenario.area_sqm = float(patch.area_sqm)
            changed.append("area_sqm")
        if patch.budget is not None and patch.budget != scenario.budget:
            scenario.budget = float(patch.budget)
            changed.append("budget")
        if patch.brand is not None and patch.brand != scenario.brand:
            scenario.brand = patch.brand
            changed.append("brand")

        city_changed = patch.city is not None and patch.city != scenario.city
        store_changed = patch.store_type is not None and patch.store_type != scenario.store_type
        site_changed = patch.site_id is not None and patch.site_id != scenario.site_id
        if patch.site_id is not None:
            candidate = await self.resolve_site(city=None, store_type=None, site_id=patch.site_id)
            if patch.city and patch.city != candidate.city:
                raise ProjectValidationError(
                    f"点位 {patch.site_id} 位于{candidate.city}，与指定城市「{patch.city}」不一致"
                )
            if patch.store_type and patch.store_type != candidate.store_type:
                raise ProjectValidationError("点位店型与指定店型不一致")
            old_city, old_store = scenario.city, scenario.store_type
            scenario.site_id = candidate.site_id
            scenario.site_name = candidate.name
            scenario.city = candidate.city
            scenario.store_type = candidate.store_type
            changed.extend(["site_id"])
            if candidate.city != old_city:
                changed.append("city")
            if candidate.store_type != old_store:
                changed.append("store_type")
        elif city_changed or store_changed:
            candidate = await self.resolve_site(
                city=patch.city if patch.city is not None else scenario.city,
                store_type=patch.store_type if patch.store_type is not None else scenario.store_type,
            )
            scenario.site_id = candidate.site_id
            scenario.site_name = candidate.name
            scenario.city = candidate.city
            scenario.store_type = candidate.store_type
            changed.extend(["site_id"])
            if city_changed:
                changed.append("city")
            if store_changed:
                changed.append("store_type")

        params_changed = False
        if patch.replace_params:
            new_params = patch.params.as_dict() if patch.params else {}
            if new_params != (scenario.params_json or {}):
                scenario.params_json = new_params
                params_changed = True
        elif patch.params is not None:
            incoming = patch.params.as_dict()
            merged = {**(scenario.params_json or {}), **incoming}
            if merged != (scenario.params_json or {}):
                scenario.params_json = merged
                params_changed = True
        if params_changed:
            changed.append("params")
        scenario.updated_at = utcnow()
        write_audit(
            session,
            project_id=project.id,
            actor=actor,
            action="update_scenario",
            target_type="scenario",
            target_id=scenario.id,
            detail={"changed_fields": changed, "params": scenario.params_json or {}},
        )
        session.flush()
        return scenario

    async def bootstrap_demo(self, session: Session, *, actor: str = "demo") -> tuple[Project, list[Scenario]]:
        project = await self.create_project(
            session,
            ProjectCreate(
                name="示例演示：杭州茶饮 · 商场店 vs 社区店",
                profile=ProfileIn(
                    budget=300000,
                    experience="first_timer",
                    involvement="full_time",
                    risk_preference="conservative",
                    city="杭州",
                    category="tea",
                    brand="蜜雪冰城（示例）",
                    store_type="mall",
                    area_sqm=30,
                ),
            ),
            actor=actor,
        )
        mall_scenario = await self.create_scenario(
            session,
            project,
            ScenarioCreate(
                name="商场店 · 湖滨商圈（30㎡）",
                site_id="HZ-MALL-01",
                store_type="mall",
                category="tea",
                area_sqm=30,
                budget=300000,
                params=ScenarioParams(),
            ),
            actor=actor,
        )
        community_scenario = await self.create_scenario(
            session,
            project,
            ScenarioCreate(
                name="社区店 · 拱墅社区（30㎡）",
                site_id="HZ-COMM-01",
                store_type="community",
                category="tea",
                area_sqm=30,
                budget=300000,
                params=ScenarioParams(),
            ),
            actor=actor,
        )
        await self.calc.calculate(session, project, mall_scenario, actor=actor)
        await self.calc.calculate(session, project, community_scenario, actor=actor)
        session.flush()
        return project, [mall_scenario, community_scenario]
