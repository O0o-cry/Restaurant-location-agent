from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Experience = Literal["first_timer", "some", "experienced"]
Involvement = Literal["full_time", "partial", "investor"]
RiskPreference = Literal["conservative", "balanced", "aggressive"]
StoreType = Literal["mall", "community", "street"]
VersionStatus = Literal["draft", "applied", "superseded"]
SourceType = Literal["user", "mock", "mcp", "assumption", "computed"]
ProviderMode = Literal["mock", "mcp"]


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget: float | None = Field(default=None, gt=0, le=1_000_000_000, description="总预算（元）")
    experience: Experience | None = None
    involvement: Involvement | None = None
    risk_preference: RiskPreference | None = None
    city: str | None = Field(default=None, max_length=40)
    business_area: str | None = Field(default=None, max_length=80, description="商圈，如 湖滨商圈")
    category: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=100)
    store_type: StoreType | None = None
    area_sqm: float | None = Field(default=None, gt=0, le=5000, description="店型面积（㎡）")
    site_id: str | None = Field(default=None, max_length=60)


class ScenarioParams(BaseModel):
    """可覆盖的测算参数（全部可选，未填则使用模板/位置数据/画像规则）。"""

    model_config = ConfigDict(extra="forbid")

    monthly_rent: float | None = Field(default=None, ge=0)
    avg_ticket: float | None = Field(default=None, gt=0, le=10000)
    conversion_adjust: float | None = Field(default=None, gt=0, le=3)
    cogs_ratio: float | None = Field(default=None, ge=0, lt=1)
    staff_count: int | None = Field(default=None, ge=1, le=100)
    staff_wage: float | None = Field(default=None, ge=0)
    marketing_fixed: float | None = Field(default=None, ge=0)
    working_capital_months: float | None = Field(default=None, ge=0, le=24)
    franchise_fee: float | None = Field(default=None, ge=0)
    deposit_fee: float | None = Field(default=None, ge=0)
    decoration_per_sqm: float | None = Field(default=None, ge=0)
    equipment: float | None = Field(default=None, ge=0)
    first_stock: float | None = Field(default=None, ge=0)
    opening_marketing: float | None = Field(default=None, ge=0)
    license_training: float | None = Field(default=None, ge=0)
    rent_deposit_months: float | None = Field(default=None, ge=0, le=12)
    property_fee: float | None = Field(default=None, ge=0)
    utilities_monthly: float | None = Field(default=None, ge=0)
    insurance_misc: float | None = Field(default=None, ge=0)
    brand_fixed_fee: float | None = Field(default=None, ge=0)
    brand_royalty_ratio: float | None = Field(default=None, ge=0, lt=1)
    platform_fee_ratio: float | None = Field(default=None, ge=0, lt=1)
    trustee_fee_ratio: float | None = Field(default=None, ge=0, lt=1)
    supervisor_fee: float | None = Field(default=None, ge=0)
    operating_days_per_month: float | None = Field(default=None, ge=1, le=31)

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.model_dump().items() if v is not None}


class ScenarioCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    site_id: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=40)
    store_type: StoreType | None = None
    category: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=100)
    area_sqm: float | None = Field(default=None, gt=0, le=5000)
    budget: float | None = Field(default=None, gt=0, le=1_000_000_000)
    params: ScenarioParams = Field(default_factory=ScenarioParams)


class ScenarioPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    site_id: str | None = Field(default=None, max_length=60)
    city: str | None = Field(default=None, max_length=40)
    store_type: StoreType | None = None
    category: str | None = Field(default=None, max_length=40)
    brand: str | None = Field(default=None, max_length=100)
    area_sqm: float | None = Field(default=None, gt=0, le=5000)
    budget: float | None = Field(default=None, gt=0, le=1_000_000_000)
    params: ScenarioParams | None = None
    replace_params: bool = False


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="我的开店方案", max_length=120)
    profile: ProfileIn = Field(default_factory=ProfileIn)
    scenario: ScenarioCreate | None = None
    auto_calculate: bool = False


class ProjectProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile: ProfileIn


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=2000)
    scenario_id: str | None = Field(default=None, max_length=36)


class ConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: bool = False
    reason: str | None = Field(default=None, max_length=500)


class RollbackRequest(ConfirmRequest):
    target_version_no: int = Field(ge=1)


class ReportExportRequest(ConfirmRequest):
    format: Literal["markdown"] = "markdown"


class VersionSummary(BaseModel):
    id: str
    scenario_id: str
    project_id: str
    version_no: int
    parent_version_no: int | None = None
    status: VersionStatus
    params_hash: str
    note: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    applied_at: datetime | None = None


class VersionDetail(VersionSummary):
    params: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)


class ScenarioOut(BaseModel):
    id: str
    project_id: str
    name: str
    city: str
    site_id: str
    site_name: str
    store_type: str
    category: str
    brand: str
    area_sqm: float
    budget: float
    params: dict[str, Any] = Field(default_factory=dict)
    latest_version: VersionSummary | None = None
    applied_version: VersionSummary | None = None
    created_at: datetime
    updated_at: datetime


class ChatMessageOut(BaseModel):
    id: int
    role: str
    content: str
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ProjectDetail(BaseModel):
    id: str
    name: str
    profile: dict[str, Any] = Field(default_factory=dict)
    pending_action: dict[str, Any] | None = None
    scenarios: list[ScenarioOut] = Field(default_factory=list)
    messages: list[ChatMessageOut] = Field(default_factory=list)
    trace_id: str | None = None
    created_at: datetime
    updated_at: datetime


class ProjectListItem(BaseModel):
    id: str
    name: str
    profile: dict[str, Any] = Field(default_factory=dict)
    scenario_count: int = 0
    created_at: datetime
    updated_at: datetime


class ChatResponse(BaseModel):
    project_id: str
    reply: str
    intent: str
    method: str = "rule"
    extracted: dict[str, Any] = Field(default_factory=dict)
    scenario_id: str | None = None
    version: VersionSummary | None = None
    result: dict[str, Any] | None = None
    report: dict[str, Any] | None = None
    pending_action: dict[str, Any] | None = None
    needs_confirmation: bool = False
    missing_slots: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class EvidenceOut(BaseModel):
    evidence_id: str
    project_id: str
    scenario_id: str | None = None
    version_id: str | None = None
    source_type: str
    source_name: str
    tool_name: str | None = None
    metric: str
    label: str
    value_num: float | None = None
    value_text: str | None = None
    unit: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    caliber: str = ""
    confidence: float
    as_of: str = ""
    is_sample: bool = False
    lineage: list[str] = Field(default_factory=list)
    created_at: datetime


class EvidenceDetail(EvidenceOut):
    lineage_records: list[EvidenceOut] = Field(default_factory=list)


class ReportOut(BaseModel):
    id: str | None = None
    project_id: str
    scenario_id: str
    version_id: str
    version_no: int
    version_status: str
    content_md: str
    consistency: dict[str, Any]
    exported: bool = False
    exported_at: datetime | None = None
    is_sample: bool = True
    data_mode: str = "mock"
    disclaimer: str = ""


class AuditLogOut(BaseModel):
    id: int
    project_id: str
    actor: str
    action: str
    target_type: str
    target_id: str
    detail: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class CompareOut(BaseModel):
    project_id: str
    rows: list[dict[str, Any]] = Field(default_factory=list)
    ranked: list[dict[str, Any]] = Field(default_factory=list)
    best: dict[str, Any] = Field(default_factory=dict)
    insights: list[str] = Field(default_factory=list)
    disclaimer: str = ""


class DemoBootstrapOut(BaseModel):
    project_id: str
    scenario_ids: list[str]
    message: str
