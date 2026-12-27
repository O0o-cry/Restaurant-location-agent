# 阶段一（可运行底座）实施与验收说明

> 日期：2026-12-26 ｜ 环境：conda `agent-restlocation`（Python 3.12.16） ｜ 版本：v1.1.0-phase1

## 1. 本阶段目标与完成情况

| 目标 | 交付 | 状态 |
|---|---|---|
| 领域模型与 Pydantic Schema | `src/restaurant_roi/domain.py`：`UserProfile` / `CostAssumptions` / `SiteCandidate` / `RevenueRange` / `Evidence` / `FormulaItem` / `CalculationResult` / `PlanVersion`，以及阶段一 API 请求/响应模型；外部输入 `extra="forbid"` | ✅ |
| SQLite 持久层 | 默认 `data/app.db`；`db.py` 启用 WAL、外键、`busy_timeout=5000`、自动建目录；9 类必需表 + 3 张 v1.0 兼容表；`scripts/init_db.py` 与启动时 `create_all()` | ✅ |
| LocationDataProvider | `MockProvider.query` 覆盖 17 项能力（`data/mock_location_fixtures.json`，`source=mock`、`is_sample=true`）；`MCPProvider.query` 为显式占位；统一返回 `source/tool/params/data/caliber/retrieved_at/confidence` | ✅ |
| 7 个最小 API | `/health`、`POST /api/projects`、`POST /api/projects/{id}/profile`、`POST /api/projects/{id}/location/query`、`POST /api/projects/{id}/calculate`、`GET /api/projects/{id}/versions`、`POST /api/projects/{id}/versions/{version}/confirm` | ✅ |
| trace_id 与审计 | 请求级 `trace_id`（`trace.py` + 中间件，支持 `X-Trace-Id` 透传）；7 个端点响应体 + 所有响应头带 `trace_id`；关键调用写 `audit_logs` / `tool_calls`（失败也留痕） | ✅ |
| 测试 | 新增 `tests/test_phase1_foundation.py`（8 项）；原有 56 项测试全部保持通过；合计 **64 passed** | ✅ |

未改动 Streamlit 前端；v1.0 的对话、场景测算、对比、报告、导出等能力保留且测试通过。

## 2. 变更文件清单

### 新增（3_restaurant_roi_agent/）
- `src/restaurant_roi/trace.py`：ContextVar `trace_id`（`tr_` + 16 位十六进制）。
- `src/restaurant_roi/domain.py`：阶段一领域模型与 API Schema（`CAPABILITY_IDS` 17 项）。
- `src/restaurant_roi/foundation_service.py`：画像落库、位置查询编排、示例营收区间、确定性测算、版本列表与确认门禁。
- `src/restaurant_roi/data/mock_location_fixtures.json`：从官方 HTML 能力目录/示例值整理的 17 项 fixtures（显式示例/模拟数据）。
- `scripts/init_db.py`：初始化/重建数据库并打印表清单与 PRAGMA 状态。
- `tests/test_phase1_foundation.py`：Schema / SQLite / MockProvider / MCP 占位 / API 全流程测试。
- `docs/PHASE1_FOUNDATION.md`：本文件。

### 修改
- `src/restaurant_roi/config.py`：`DEFAULT_DB_URL` 指向 `<项目根>/data/app.db`。
- `src/restaurant_roi/db.py`：连接级 PRAGMA、自动建目录、`init_db(reset=)`、`table_names()`、`pragma()`。
- `src/restaurant_roi/models.py`：新增 `user_profiles`、`site_candidates`、`assumption_sets`、`tool_calls`、`calculation_results`；为 `plan_versions` 增加 `assumption_set_id/confirmed/confirmed_at/confirmed_by`，为 `evidence` 增加 `type/source/tool/raw_result_ref/retrieved_at`，为 `audit_logs` 增加 `trace_id`（均双写兼容旧列）。
- `src/restaurant_roi/audit.py`：`write_audit` 自动带当前 `trace_id`。
- `src/restaurant_roi/evidence.py`：`save_evidence` 双写新列；新增 `record_evidence(...)`；`evidence_to_dict` 输出新字段。
- `src/restaurant_roi/versioning.py`：回退克隆证据时同步新列。
- `src/restaurant_roi/location/base.py`：新增 `LocationQueryParams`、`LocationQueryResult`、`LocationParamError`、`UnknownCapabilityError`、`LocationDataProvider.query`。
- `src/restaurant_roi/location/mock_provider.py`：实现 `query(capability, params)`（17 项能力、参数 Pydantic 校验、站点/时段/类别投影）。
- `src/restaurant_roi/location/mcp_provider.py`：新增 `CAPABILITY_TOOL_MAP`、`query` 占位与接入点/配置项/鉴权位置说明。
- `src/restaurant_roi/location/service.py`：`LocationService.query` 透传。
- `src/restaurant_roi/assumptions.py`：新增 `load_mock_fixtures()`。
- `src/restaurant_roi/project_service.py`：创建项目/旧 PATCH 画像时同步 `user_profiles`。
- `src/restaurant_roi/schemas.py`：`ProjectDetail` 增加可选 `trace_id`。
- `src/restaurant_roi/api/routes.py`：新增 5 个路由（profile POST、location/query、calculate、versions GET、versions confirm POST）；`/health` 与 `POST /api/projects` 增加 `trace_id`/DB 信息。
- `src/restaurant_roi/api/app.py`：trace 中间件；统一错误 JSON 带 `trace_id`；保留旧错误字段与 422 `detail` 列表契约；新增 `RequestValidationError` 与兜底 500 处理器。

## 3. 数据库与迁移说明

- 默认 URL：`sqlite:///<项目根>/data/app.db`，可用环境变量 `RESTAURANT_DB_URL` 覆盖。
- 必需 9 表：`projects`、`user_profiles`、`site_candidates`、`assumption_sets`、`plan_versions`、`evidence`、`tool_calls`、`calculation_results`、`audit_logs`。
- 兼容保留的 v1.0 表：`scenarios`、`reports`、`chat_messages`（合计 12 表）。
- 初始化：
  ```bash
  cd 3_restaurant_roi_agent
  python scripts/init_db.py            # 幂等：自动创建 data/ 与所有表
  python scripts/init_db.py --reset    # 原型期迁移：先删表再重建（会清空数据）
  ```
- 迁移策略（本阶段不引入 Alembic）：
  1. 新库：启动应用（`Database.__init__` 自动 `create_all`）或运行 `init_db.py`。
  2. 旧 v1.0 库升级：`create_all` 只会新增缺失的表，不会给已有表补列。可选择 `--reset` 重建（原型期推荐，数据可重放），或手工执行：
     ```sql
     ALTER TABLE evidence ADD COLUMN type VARCHAR(40);
     ALTER TABLE evidence ADD COLUMN source VARCHAR(20);
     ALTER TABLE evidence ADD COLUMN tool VARCHAR(160);
     ALTER TABLE evidence ADD COLUMN raw_result_ref VARCHAR(400);
     ALTER TABLE evidence ADD COLUMN retrieved_at VARCHAR(48);
     ALTER TABLE plan_versions ADD COLUMN assumption_set_id VARCHAR(36);
     ALTER TABLE plan_versions ADD COLUMN confirmed BOOLEAN DEFAULT 0;
     ALTER TABLE plan_versions ADD COLUMN confirmed_at DATETIME;
     ALTER TABLE plan_versions ADD COLUMN confirmed_by VARCHAR(64);
     ALTER TABLE audit_logs ADD COLUMN trace_id VARCHAR(48);
     ```
  3. 后续阶段若需要在线升级，再引入 Alembic（当前未引入）。

## 4. 7 个最小 API 与示例

所有响应头带 `X-Trace-Id`；请求可传 `X-Trace-Id` 沿用。7 个端点响应体均带 `trace_id`。错误统一为 `{"detail": {"code": "...", "message": "..."}, "trace_id": "..."}`（Pydantic 请求校验错误保留 FastAPI `detail` 列表 + `error` + `trace_id`）。

```bash
# 一条命令启动（默认 http://127.0.0.1:8080，默认 data/app.db）
cd 3_restaurant_roi_agent
python scripts/run_api.py --port 8080

# 1) 健康检查
curl http://127.0.0.1:8080/health

# 2) 创建项目
curl -X POST http://127.0.0.1:8080/api/projects \
  -H "Content-Type: application/json" \
  -d '{"name":"我的开店方案","profile":{"city":"杭州","category":"茶饮","store_type":"mall","area_sqm":30,"budget":300000}}'

# 3) 增量写入画像
curl -X POST http://127.0.0.1:8080/api/projects/<project_id>/profile \
  -H "Content-Type: application/json" \
  -d '{"business_area":"湖滨商圈","risk_preference":"balanced"}'

# 4) 查询 Mock 位置数据（17 项能力之一）
curl -X POST http://127.0.0.1:8080/api/projects/<project_id>/location/query \
  -H "Content-Type: application/json" \
  -d '{"capability":"traffic_aoi_day","params":{"site_id":"HZ-MALL-01","day_type":"weekend"}}'

# 5) 确定性测算（不传 assumptions 则用激活假设集或按画像生成默认示例假设）
curl -X POST http://127.0.0.1:8080/api/projects/<project_id>/calculate \
  -H "Content-Type: application/json" -d '{}'

# 6) 版本列表
curl http://127.0.0.1:8080/api/projects/<project_id>/versions

# 7) 确认应用版本（version 可为版本号或版本 id；confirmed=false 返回 409）
curl -X POST http://127.0.0.1:8080/api/projects/<project_id>/versions/1/confirm \
  -H "Content-Type: application/json" -d '{"confirmed":true,"reason":"确认采用"}'
```

`/location/query` 的 `capability` 取值（17 项）：
`resident_region_month`、`resident_aoi_month`、`traffic_region_day`、`traffic_aoi_day`、`traffic_region_hour`、`traffic_aoi_hour`、`resident_fence_month`、`traffic_fence_day`、`traffic_fence_hour`、`vehicle_fence_day`、`resident_heat_grid`、`traffic_heat_grid_day`、`traffic_heat_grid_hour`、`poi_count_region`、`poi_detail_region`、`reachability_walk`、`reachability_drive_ride`。

阶段一测算口径（`foundation_service.compute_financials`，确定性纯 Python）：
- `upfront_total = 10 项一次性投入之和`
- `monthly_fixed_total = 月租金 + 月人工 + 月水电 + 其他固定月费`
- `variable_ratio = cogs_ratio + platform_fee_ratio`
- `monthly_revenue = avg_ticket × daily_orders × operating_days`
- `monthly_profit = monthly_revenue × (1 − variable_ratio) − monthly_fixed_total`
- `breakeven_daily_revenue = monthly_fixed_total ÷ (1 − variable_ratio) ÷ operating_days`
- `payback_months = upfront_total ÷ monthly_profit`（`monthly_profit ≤ 0` 时为 `null`）
- 三情景：月营业额 × 0.9 / 1.0 / 1.1（悲观/中性/乐观），成本随营收同比变动项、固定成本不变。
- 默认 `CostAssumptions` 示例值：一次性投入合计 299,900 元；月固定成本 19,220 元；日均 225 单 × 客单价 18 元 × 30 天 → 月营业额 121,500 元、月利润 51,250 元、静态回本 5.85 个月；均为示例/模拟数据，不是真实品牌报价或预测。

位置口径（写入每条 `caliber` 并在 `Evidence` 落库）：
- 客流/人口/车流/热力指数为相对指数，**不是精确人数**，也不是百分比；
- TGI = 区域占比 ÷ 城市占比，1 为城市基准，**不是百分比**；
- POI 数量统计点位记录，**可能包含商场分区**，不等同独立门店数；
- 可达圈按中心点与出行条件查询，**不按月份统计**；
- 网格热力指数仅作空间比较，不是人数或占比。

## 5. 测试与验证结果

| 检查 | 结果 |
|---|---|
| `python -m pytest -q`（conda `agent-restlocation`） | **64 passed**（原 56 + 新增 8；约 4.4s） |
| `python -m compileall -q src scripts tests` | 通过 |
| `python scripts/init_db.py` | 生成 `data/app.db`，12 表，`journal_mode=wal`，`foreign_keys=1` |
| 真实 uvicorn + httpx 冒烟（127.0.0.1:8765，`data/app.db`） | `/health` → 创建项目 → 写画像 → 3 次位置查询（traffic_aoi_day / poi_count_region / reachability_walk）→ calculate（v1 draft，total=299900.0，profit=51250.0，payback=5.85，7 条证据）→ versions → confirm v1 applied；全部 200 |
| 真实 DB 行数抽查 | projects 1 / user_profiles 1 / site_candidates 1 / assumption_sets 1 / plan_versions 1 / evidence 11 / tool_calls 3 / calculation_results 1 / audit_logs 7 |

> 说明：本机环境变量带有 HTTP 代理时，`httpx` 访问 `127.0.0.1` 需 `trust_env=False`（或 `NO_PROXY=127.0.0.1`）；这是代理影响，不是服务异常。

## 6. 遗留问题与边界

1. `MCPProvider.query` 是显式占位：构造需注入 `tool_caller` + endpoint/token；未配置时抛出 `MCPProviderNotConfigured`，`LocationService.from_settings` 显式回退 Mock 并记录 `fallback_reason`；不会返回 `source=mcp` 的伪造数据。`get_snapshot` 仍保留 v1.0 的归一化适配逻辑。
2. 未引入 Alembic；原型期结构升级用 `init_db.py --reset` 或手工 `ALTER TABLE`。
3. 阶段一测算（`foundation_service.compute_financials`）是简化的确定性占位模型，与 v1.0 场景级 `finance.compute_plan`（画像规则、位置因子、产能约束、敏感性/评分/报告）尚未合并；v1.0 对话/场景/报告链路仍走旧接口，测试全部通过。
4. 为保持 v1.0 契约，旧接口中返回列表的响应体未强制加入 `trace_id`（响应头 `X-Trace-Id` 全量覆盖）；7 个阶段一端点与 `/health`、`POST /api/projects` 响应体均带 `trace_id`。
5. Mock fixtures 为固定示例值：按时段/类别/站点参数做投影与标识绑定，但同一能力在不同点位下的数值不逐一变化（fixtures 仅用于底座与口径验证）；正式接入后由 MCP 返回真实差异。
6. 默认示例营收区间（`site_candidates.revenue_range`）仅为「品类×店型基准日营收 × 客流因子（0.7–1.3 截断）」的示例口径，不是预测。

## 7. 下一步（阶段二已启动，建议顺序）

1. **对话流式输出（SSE）**：解决网页对话「一股脑蹦出来」的问题——不是 Mock 数据导致，而是后端 `POST /api/projects/{id}/chat` 在 LangGraph `ainvoke` 完整结束后才一次性返回 `ChatResponse` JSON，前端 `st.session_state.last_chat` 整段渲染。阶段二新增 `POST /api/projects/{id}/chat/stream`（`text/event-stream` 或 `StreamingResponse` + `astream_events`：阶段事件 meta/token/tool/done/error），每个事件带 `trace_id`；前端改用流式读取并逐段 `st.markdown` / placeholder 渲染；保留原 JSON 接口向后兼容。
2. 把阶段一 `user_profiles/assumption_sets/calculation_results/tool_calls` 与 v1.0 对话/场景/报告链路彻底统一，消除两套测算口径。
3. 接入真实云睿 MCP：按 `CAPABILITY_TOOL_MAP` 逐项实现 `tool_caller`、超时/重试/限流/缓存，并把 endpoint/token 仅放环境变量与鉴权头。
4. 引入 Alembic 迁移；补 `/api/projects/{id}/audit` / tool_calls 查询端点与分页。
5. 成本数据公开来源抓取与快照（URL/抓取时间/哈希），继续保留示例标注与人工确认门禁。
