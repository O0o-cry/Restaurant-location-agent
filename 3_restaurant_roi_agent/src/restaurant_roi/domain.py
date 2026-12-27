"""阶段一领域模型（Pydantic v2 Schema）。

覆盖：UserProfile / CostAssumptions / SiteCandidate / Evidence / CalculationResult / PlanVersion
以及阶段一最小 API 的请求/响应模型。所有外部输入均通过 Pydantic 校验（extra="forbid"）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from restaurant_roi.assumptions import resolve_category
from restaurant_roi.location.base import LocationQueryParams, LocationQueryResult

StoreType = Literal["mall", "community", "street"]
Experience = Literal["first_timer", "some", "experienced"]
Involvement = Literal["full_time", "partial", "investor"]
RiskPreference = Literal["conservative", "balanced", "aggressive"]
SourceType = Literal["user", "mock", "mcp", "assumption", "computed"]
VersionStatus = Literal[
    "draft",
    "pending_confirm",
    "confirmed",
    "archived",
    "applied",
    "superseded",
]

CAPABILITY_IDS: tuple[str, ...] = (
    "resident_region_month",
    "resident_aoi_month",
    "traffic_region_day",
    "traffic_aoi_day",
    "traffic_region_hour",
    "traffic_aoi_hour",
    "resident_fence_month",
    "traffic_fence_day",
    "traffic_fence_hour",
    "vehicle_fence_day",
    "resident_heat_grid",
    "traffic_heat_grid_day",
    "traffic_heat_grid_hour",
    "poi_count_region",
    "poi_detail_region",
    "reachability_walk",
    "reachability_drive_ride",
)


# --------------------------------------------------------------------------- 用户画像
class UserProfile(BaseModel):
    """用户画像：城市、商圈、品类、品牌、店型、面积、预算、经验、在店程度、风险偏好。

    允许部分字段为空以支持 `POST /api/projects/{id}/profile` 增量更新；非空字段做严格校验。
    """

    model_config = ConfigDict(extra="forbid")

    city: str | None = Field(default=None, max_length=40, description="城市，如 杭州")
    business_area: str | None = Field(default=None, max_length=80, description="商圈，如 湖滨商圈")
    category: str | None = Field(default=None, max_length=40, description="品类：茶饮/咖啡/快餐/烘焙/火锅/小吃")
    brand: str | None = Field(default=None, max_length=100, description="品牌（可为空）")
    store_type: StoreType | None = Field(default=None, description="店型：mall 商场店 / community 社区店 / street 街边店")
    area_sqm: float | None = Field(default=None, gt=0, le=5000, description="店型面积（㎡）")
    budget: float | None = Field(default=None, gt=0, le=1_000_000_000, description="总预算（元）")
    experience: Experience | None = Field(default=None, description="经营经验")
    involvement: Involvement | None = Field(default=None, description="在店程度")
    risk_preference: RiskPreference | None = Field(default=None, description="风险偏好")

    @field_validator("city")
    @classmethod
    def _normalize_city(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().removesuffix("市")
        return cleaned or None

    @field_validator("business_area", "brand")
    @classmethod
    def _strip_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("category")
    @classmethod
    def _normalize_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        resolved = resolve_category(value.strip())
        if not resolved:
            raise ValueError(f"暂不支持该品类：{value}（支持：茶饮/咖啡/快餐/烘焙/火锅/小吃）")
        return resolved

    def missing_required(self) -> list[str]:
        """测算前必须齐备的字段。"""

        required = ("city", "category", "store_type", "area_sqm", "budget")
        return [key for key in required if getattr(self, key) is None]


# --------------------------------------------------------------------------- 成本假设
class CostAssumptions(BaseModel):
    """成本假设：一次性投入、月度成本、变动成本率、客单价、日均单量、营业天数。

    这些字段既是测算输入，也是 `assumption_sets` 表的一次快照；全部为非负数值，比例字段 < 1。
    """

    model_config = ConfigDict(extra="forbid")

    # 一次性投入（元）
    franchise_fee: float = Field(default=38000, ge=0, description="加盟费")
    deposit: float = Field(default=10000, ge=0, description="品牌保证金（可退）")
    decoration: float = Field(default=54000, ge=0, description="装修")
    equipment: float = Field(default=60000, ge=0, description="设备")
    first_stock: float = Field(default=15000, ge=0, description="首批原料")
    license_training: float = Field(default=5000, ge=0, description="证照/培训")
    opening_marketing: float = Field(default=10000, ge=0, description="开业营销")
    transfer_fee: float = Field(default=0, ge=0, description="转让费")
    rent_deposit: float = Field(default=15600, ge=0, description="房租押金（可退）")
    working_capital: float = Field(default=92300, ge=0, description="流动资金储备")

    # 月度成本（元/月）
    monthly_rent: float = Field(default=7800, ge=0, description="月租金")
    monthly_labor: float = Field(default=10620, ge=0, description="月人工")
    monthly_utilities: float = Field(default=800, ge=0, description="月水电")
    other_fixed_monthly: float = Field(default=0, ge=0, description="其他固定月费")

    # 变动成本率（营收占比）
    cogs_ratio: float = Field(default=0.36, ge=0, lt=1, description="食材成本率")
    platform_fee_ratio: float = Field(default=0.06, ge=0, lt=1, description="平台佣金率")

    # 经营参数
    avg_ticket: float = Field(default=18, gt=0, le=10000, description="客单价（元）")
    daily_orders: float = Field(default=225, ge=0, le=100000, description="日均单量")
    operating_days: float = Field(default=30, ge=1, le=31, description="月营业天数")

    @model_validator(mode="after")
    def _check_variable_ratio(self) -> "CostAssumptions":
        if self.cogs_ratio + self.platform_fee_ratio >= 0.98:
            raise ValueError("食材成本率 + 平台佣金率合计需小于 98%")
        return self

    @property
    def upfront_total(self) -> float:
        return (
            self.franchise_fee
            + self.deposit
            + self.decoration
            + self.equipment
            + self.first_stock
            + self.license_training
            + self.opening_marketing
            + self.transfer_fee
            + self.rent_deposit
            + self.working_capital
        )

    @property
    def monthly_fixed_total(self) -> float:
        return self.monthly_rent + self.monthly_labor + self.monthly_utilities + self.other_fixed_monthly


# --------------------------------------------------------------------------- 候选点位
class RevenueRange(BaseModel):
    """候选点位营收区间（示例/模拟口径）。"""

    model_config = ConfigDict(extra="forbid")

    pessimistic_daily_revenue: float = Field(ge=0)
    neutral_daily_revenue: float = Field(ge=0)
    optimistic_daily_revenue: float = Field(ge=0)
    basis: str = "示例/模拟：品类×店型基准日营收 × 客流因子（非真实预测）"
    is_sample: bool = True


class SiteCandidate(BaseModel):
    """候选点位：点位类型、位置指标、营收区间与来源标记。"""

    model_config = ConfigDict(extra="forbid")

    candidate_id: str | None = None
    project_id: str | None = None
    site_id: str = Field(min_length=1, max_length=60)
    name: str = Field(default="", max_length=240)
    city: str = Field(default="", max_length=60)
    district: str = Field(default="", max_length=60)
    business_area: str = Field(default="", max_length=80)
    site_type: StoreType
    site_type_label: str = ""
    address: str = Field(default="", max_length=240)
    lng: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    location_indicators: dict[str, Any] = Field(default_factory=dict, description="位置指标（客流/竞争/消费/可达/热力等）")
    revenue_range: RevenueRange | None = None
    source: str = "mock"
    is_sample: bool = True
    evidence_id: str | None = None
    raw_snapshot_ref: str | None = None
    trace_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# --------------------------------------------------------------------------- 证据
class Evidence(BaseModel):
    """证据记录（阶段一 Schema）：evidence_id、type、source、tool、params、raw_result_ref、caliber、retrieved_at、confidence。"""

    model_config = ConfigDict(extra="ignore")

    evidence_id: str = Field(min_length=3, max_length=24)
    type: str = Field(min_length=1, max_length=40, description="user_profile / assumption / location / calculation")
    source: SourceType = Field(description="user / mock / mcp / assumption / computed")
    tool: str | None = Field(default=None, max_length=160)
    params: dict[str, Any] = Field(default_factory=dict)
    raw_result_ref: str | None = Field(default=None, max_length=400)
    caliber: str = Field(min_length=1)
    retrieved_at: str = Field(min_length=1, max_length=48)
    confidence: float = Field(ge=0, le=1)
    # 扩展字段（可选）
    project_id: str | None = None
    scenario_id: str | None = None
    version_id: str | None = None
    metric: str | None = None
    label: str | None = None
    value_num: float | None = None
    value_text: str | None = None
    unit: str | None = None
    is_sample: bool = False
    lineage: list[str] = Field(default_factory=list)
    created_at: datetime | None = None

    @field_validator("retrieved_at")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("retrieved_at 不能为空")
        return cleaned


# --------------------------------------------------------------------------- 测算结果
class FormulaItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    expression: str
    value: float | int | dict[str, float] | None = None


class CalculationResult(BaseModel):
    """结构化测算结果：公式、输入引用、引擎版本、结果。"""

    model_config = ConfigDict(extra="forbid")

    calculation_id: str
    project_id: str
    version_id: str | None = None
    engine_version: str
    formula: list[FormulaItem] = Field(default_factory=list)
    input_refs: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    assumption_set_id: str | None = None
    site_candidate_id: str | None = None
    trace_id: str | None = None
    created_at: datetime | None = None


# --------------------------------------------------------------------------- 方案版本
class PlanVersion(BaseModel):
    """方案版本：版本号、假设集、状态、创建时间、确认状态。"""

    model_config = ConfigDict(extra="ignore")

    id: str
    project_id: str
    scenario_id: str | None = None
    version_no: int = Field(ge=1)
    parent_version_no: int | None = None
    status: VersionStatus
    assumption_set_id: str | None = None
    confirmed: bool = False
    confirmed_at: datetime | None = None
    confirmed_by: str | None = None
    created_at: datetime | None = None
    applied_at: datetime | None = None
    note: str | None = None
    calculation_id: str | None = None
    engine_version: str | None = None
    result_summary: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------- 阶段一 API 请求/响应
class LocationQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability: str = Field(description="能力 id（见 GET /api/meta/catalog，共 17 项）")
    site_id: str | None = Field(default=None, max_length=60, description="候选点位 id；不传则用项目最近点位/默认点位")
    params: LocationQueryParams = Field(
        default_factory=LocationQueryParams,
        description="能力参数（snake_case，如 day_type/ds/hours/category；Pydantic 校验，禁止未知字段）",
    )

    @field_validator("capability")
    @classmethod
    def _known_capability(cls, value: str) -> str:
        if value not in CAPABILITY_IDS:
            raise ValueError(f"未知能力：{value}；可选：{', '.join(CAPABILITY_IDS)}")
        return value


class LocationQueryResponse(BaseModel):
    trace_id: str | None = None
    project_id: str
    location: LocationQueryResult
    evidence_id: str
    tool_call_id: int
    site_candidate: SiteCandidate | None = None


class ProfileUpdateResponse(BaseModel):
    trace_id: str | None = None
    project_id: str
    profile: UserProfile
    profile_id: str
    updated_fields: list[str] = Field(default_factory=list)
    evidence_id: str | None = None


class CalculateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_id: str | None = Field(default=None, max_length=60, description="候选点位 id；不传则用项目已存点位/默认点位")
    assumption_set_id: str | None = Field(default=None, max_length=36, description="复用已有假设集 id")
    assumptions: CostAssumptions | None = Field(default=None, description="本次测算的完整成本假设；不传则复用激活假设集或按画像生成默认假设")
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _not_both_assumptions(self) -> "CalculateRequest":
        if self.assumption_set_id and self.assumptions is not None:
            raise ValueError("assumption_set_id 与 assumptions 不能同时提供")
        return self


class CalculationResponse(BaseModel):
    trace_id: str | None = None
    project_id: str
    version: PlanVersion
    calculation: CalculationResult
    evidence_ids: list[str] = Field(default_factory=list)
    message: str = ""


class VersionListResponse(BaseModel):
    trace_id: str | None = None
    project_id: str
    versions: list[PlanVersion] = Field(default_factory=list)


class ConfirmVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False
    reason: str | None = Field(default=None, max_length=500)


class ConfirmVersionResponse(BaseModel):
    trace_id: str | None = None
    project_id: str
    version: PlanVersion
    superseded_version_nos: list[int] = Field(default_factory=list)
    message: str = ""
