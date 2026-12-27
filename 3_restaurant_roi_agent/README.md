# 餐饮加盟选址与投资回报测算 Agent

面向首次开店加盟商（预算 10–150 万元）与小型连锁品牌拓展人员的对话式选址/投资回报测算原型：**Streamlit 产品页 + FastAPI + LangGraph 受控工作流 + SQLite/SQLAlchemy + 确定性财务引擎 + 可追溯证据链**。

> 赛事独立原型，默认使用 **示例/模拟数据（Mock）** 与显式示例成本模板；不接入真实经营系统，**不构成投资建议，不代替用户作出投资决策**。

---

## 1. 阶段三产品能力（当前主入口）

| 能力 | 说明 |
|---|---|
| 双入口画像收集 | 侧边栏结构化画像表单（城市/商圈/品类/品牌/店型/面积/预算/经验/在店程度/风险偏好）+ 自然语言入口；缺失槽位由受控工作流追问，最多 5 轮，不猜测后直接计算 |
| 候选点位对比 | 同一画像下后端分别运行商场店 vs 社区店（可改面积/点位），展示位置指标、三档营收区间、一次性投入、月净现金流、回本周期、盈亏平衡、评分与结论；差异由后端计算 |
| 投资测算表 | 一次性投入 10 项、月度固定/变动成本、月营收、月净现金流、回本周期、盈亏平衡、假设集来源与计算公式（全部来自后端，前端不计算） |
| 敏感性与风险 | 乐观/中性/悲观三情景财务 + 7 项单因子扰动 + 竞争密度下降反事实 + 动态风险提示 + 画像适配报告重点 |
| 画像个性化 | 预算有限新手突出总投入/回本/现金流安全垫；有经验经营者突出营收上限/盈亏平衡/点位差异；托管型突出人工/管理费/回报稳定性；保守型提高悲观情景权重（0.40）与推荐阈值 |
| 证据面板 | 点击关键数字展开 evidence_id、来源徽标、工具/来源名、参数、口径、时间、置信度、血缘；全部证据可筛选/搜索/查看 |
| 版本历史 | 参数覆盖重算生成新版本；版本列表/对比；确认应用（`confirmed=true`）后旧版本自动归档；回退生成新的已确认版本并保留历史；审计日志留痕 |
| 报告导出 | 后端导出 Markdown / HTML，含用户画像、假设口径、候选点位对比、投入表、月度成本、营收区间、回本/盈亏平衡、敏感性、动态风险、计算公式、证据附录与免责声明 |
| 数据来源徽标 | `[来源:user]` / `[来源:mock]` / `[来源:mcp]` / `[来源:assumption]` / `[来源:computed]` |
| 评测与可观测 | 10 个画像 golden set（期望投入/回本区间、必须触发风险、画像适配检查）+ 运行脚本输出通过率；JSON 结构化日志记录 trace_id、工具调用、耗时、token（如可得）与降级事件 |

阶段一/二能力（底座 API、SQLite 13 表、工具注册表、8 状态 LangGraph 工作流、证据链/一致性校验等）全部保留并通过回归测试。

---

## 2. 架构图

```mermaid
flowchart TB
    subgraph UI["Streamlit 产品页 frontend/streamlit_app.py"]
        F1["结构化画像表单"]
        F2["自然语言入口"]
        F3["候选对比 / 投资测算 / 敏感性"]
        F4["证据面板 / 版本与导出"]
    end

    subgraph API["FastAPI 后端 src/restaurant_roi/api"]
        R1["/api/v2 项目 / 画像 / 工作流 / 版本 / 报告 / 对比 / 导出"]
        R2["阶段一兼容路由 /health /api/projects ..."]
        MW["trace_id 中间件 + 统一错误"]
    end

    subgraph WF["LangGraph 受控状态机 workflow_v2.py"]
        S1["COLLECTING → VALIDATING → LOCATING"]
        S2["ESTIMATING → CALCULATING → REVIEWING"]
        S3["REVIEWING → CONFIRMED → ARCHIVED"]
    end

    subgraph CORE["确定性核心（不依赖 LLM/网络）"]
        C1["revenue_estimator.py 三档营收区间"]
        C2["finance_v2.py 投入/成本/现金流/回本/盈亏平衡"]
        C3["scoring_v2.py 可加性评分"]
        C4["sensitivity_v2.py 单因子扰动/反事实"]
        C5["calculation_graph.py 证据链/报告/一致性"]
        C6["report_export.py Markdown/HTML + 证据附录"]
        C7["comparison_v2.py 候选对比"]
    end

    subgraph DATA["数据与治理"]
        D1["MockProvider（默认示例数据）"]
        D2["MCPProvider 适配器（未配置时显式降级 Mock）"]
        D3["工具注册表 tool_registry.json + tool_calls/audit_logs"]
        D4["SQLite data/app.db（WAL/外键，13 表）"]
        D5["engine_config.json 版本化权重/阈值/画像规则"]
    end

    UI -->|"只调 FastAPI，不直连数据库/不做财务计算"| API
    API --> WF
    WF --> CORE
    WF --> D3
    WF --> D1
    WF --> D2
    CORE --> D5
    API --> D4
    D3 --> D4
```

---

## 3. 快速开始

### 3.1 环境

```bash
conda activate agent-restlocation   # 由 agent-base 克隆的独立环境（未修改 agent-base）
cd 3_restaurant_roi_agent
pip install -e .                    # FastAPI / LangGraph / Streamlit / SQLAlchemy / httpx / pandas ...
pip install -e ".[dev]"             # 可选：pytest
```

> 当前托管环境未在 conda 内安装 pytest（遵守不无确认安装约束），测试通过已有 `.probe/pytest_libs` 注入运行。

### 3.2 初始化数据库（幂等）

```bash
PYTHONPATH=src python scripts/init_db.py
# 预期：13 张表；journal_mode=wal；foreign_keys=1
```

### 3.3 启动

```bash
# 终端 1：后端（默认 127.0.0.1:8080，数据库 data/app.db）
PYTHONPATH=src python scripts/run_api.py --port 8080
# 健康检查：http://127.0.0.1:8080/health ，OpenAPI：http://127.0.0.1:8080/docs

# 终端 2：Streamlit 产品页（默认 8501）
streamlit run frontend/streamlit_app.py
# 后端不在 8080 时：设置 RESTAURANT_API_URL，或在侧边栏修改 API 地址
```

### 3.4 演示与评测

```bash
# 阶段三端到端演示（临时 SQLite；输出报告/摘要到 demo_outputs/）
PYTHONPATH=src python scripts/demo_stage3.py

# golden set 评测（10 个画像，离线 Mock，输出通过率与 demo_outputs/eval_results.json）
PYTHONPATH=src python scripts/run_eval.py

# 全量测试
PYTHONPATH="src;.probe/pytest_libs" python -m pytest -o addopts="" -q
```

Windows `PYTHONPATH` 用 `;`，Linux/macOS 用 `:`。

---

## 4. 环境变量

配置前缀 `RESTAURANT_`（见 `.env.example`；不要把密钥提交到代码或日志）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `RESTAURANT_DB_URL` | `sqlite:///.../data/app.db` | SQLAlchemy 数据库 URL；测试使用临时 SQLite |
| `RESTAURANT_LOCATION_PROVIDER` | `mock` | `mock`（默认）或 `mcp` |
| `RESTAURANT_MCP_ENDPOINT` | 空 | 真实 MCP 服务端点（适配器配置项） |
| `RESTAURANT_MCP_TOKEN` | 空 | 真实 MCP 鉴权令牌（不要写入代码/日志） |
| `RESTAURANT_LLM_ENABLED` | `false` | 可选 LLM 槽位抽取开关（默认关闭，失败回退规则解析） |
| `RESTAURANT_LLM_API_KEY` | 空 | 可选 LLM 密钥 |
| `RESTAURANT_LLM_BASE_URL` | 空 | 可选 LLM 兼容端点 |
| `RESTAURANT_LLM_MODEL` | `gpt-4o-mini` | 可选 LLM 模型 |
| `RESTAURANT_LOG_LEVEL` | `INFO` | 日志级别（JSON 结构化输出） |
| `RESTAURANT_API_URL` | `http://127.0.0.1:8080` | 仅 Streamlit 前端读取的后端地址 |

---

## 5. Mock / 真实 MCP 切换

- **默认 Mock（离线可跑）**：`RESTAURANT_LOCATION_PROVIDER=mock`（或不设置）。`MockProvider` 从 `src/restaurant_roi/data/mock_location_fixtures.json` 与 `mock_sites.json` 返回示例点位数据，统一结构 `source=mock / tool / params / data / caliber / retrieved_at / confidence`；所有界面与报告标注“示例/模拟数据”。
- **切换到真实 MCP**：设置 `RESTAURANT_LOCATION_PROVIDER=mcp`，并按适配器要求配置 `RESTAURANT_MCP_ENDPOINT` / `RESTAURANT_MCP_TOKEN`（由外部注入，不硬编码）。`MCPProvider` 负责把云睿/高德能力结果归一化为统一结构。
- **显式降级**：当 provider 请求 `mcp` 但未配置或调用失败时，`LocationService` 自动回退 `MockProvider`；工作流响应 `data_source=mock`、`data_source_degraded=true`、带 `degradation_reason`；报告写入“数据来源降级”并使用 `[来源:mock]`；日志记录 `data_source_degraded` 事件。不会把降级数据伪装成真实 MCP 结果。
- 真实 MCP 尚未在本次验收中联网联调；上线前需补充鉴权、超时重试、响应字段映射与脱敏，并复核租户隔离与限流。

---

## 6. 目录与文档

```text
3_restaurant_roi_agent/
├─ frontend/streamlit_app.py       # 阶段三 Streamlit 产品页（主入口）
├─ frontend/phase2_debug.py        # 阶段二最小调试页（保留）
├─ src/restaurant_roi/
│  ├─ api/                         # FastAPI 应用、/api/v2 路由、阶段一兼容路由
│  ├─ workflow_v2.py               # 8 状态 LangGraph 受控工作流
│  ├─ finance_v2.py / revenue_estimator.py / scoring_v2.py / sensitivity_v2.py
│  ├─ calculation_graph.py         # 证据链、报告、一致性校验
│  ├─ report_export.py             # Markdown/HTML 导出 + 证据附录
│  ├─ comparison_v2.py             # 候选点位对比汇总
│  ├─ evaluation.py                # golden set 评测逻辑
│  ├─ tool_registry.py / agent_security.py / stage2_config.py
│  ├─ location/                    # MockProvider / MCPProvider 适配器
│  ├─ data/                        # engine_config.json / tool_registry.json / mock fixtures
│  └─ models.py / db.py / evidence.py / audit.py / trace.py / logging_conf.py
├─ evaluation/golden_set.json      # 10 个画像 golden set
├─ scripts/
│  ├─ run_api.py                   # 启动后端
│  ├─ init_db.py                   # 初始化/重置 data/app.db
│  ├─ demo_stage3.py               # 阶段三端到端演示
│  ├─ run_eval.py                  # golden set 评测（输出通过率）
│  ├─ demo_stage2.py / demo_scenarios.py
├─ tests/                          # pytest 全量测试（阶段一/二/三）
├─ demo_outputs/                   # 演示报告、摘要、评测结果
├─ docs/
│  ├─ PHASE1_FOUNDATION.md
│  ├─ PHASE2_ACCEPTANCE.md
│  ├─ PHASE3_ACCEPTANCE.md         # 阶段三最终验收报告
│  ├─ MODEL_AND_ASSUMPTIONS.md
│  └─ manual_db_setup.md           # SQLite / 可选 PostgreSQL 手动安装教程
├─ README.md
├─ RUNBOOK.md                      # 常见故障、数据库初始化/重置
├─ DEMO_SCRIPT.md                  # 3–5 分钟演示脚本
├─ SECURITY.md                     # 数据来源、权限、提示注入防护、决策声明
└─ pyproject.toml
```

### 文档入口

- 阶段三最终验收：[`docs/PHASE3_ACCEPTANCE.md`](docs/PHASE3_ACCEPTANCE.md)
- 阶段二验收：[`docs/PHASE2_ACCEPTANCE.md`](docs/PHASE2_ACCEPTANCE.md)
- 运维排障：[`RUNBOOK.md`](RUNBOOK.md)
- 演示脚本：[`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)
- 安全说明：[`SECURITY.md`](SECURITY.md)
- 数据库手动安装：[`docs/manual_db_setup.md`](docs/manual_db_setup.md)

---

## 7. 主要 API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查、数据源/降级状态、表数量 |
| POST | `/api/v2/projects` | 创建项目（结构化画像） |
| POST | `/api/v2/projects/{id}/profile` | 更新画像（不覆盖已确认版本） |
| POST | `/api/v2/projects/{id}/workflow/start` | 启动/重新运行工作流；可传 `site_id`、`assumptions_override` |
| POST | `/api/v2/projects/{id}/workflow/message` | COLLECTING 阶段补充自然语言信息 |
| GET | `/api/v2/projects/{id}/workflow` | 当前工作流完整结果（营收区间/财务/评分/敏感性/报告） |
| POST | `/api/v2/compare` | 同一画像下 2–4 个候选点位对比（默认商场店 vs 社区店） |
| GET | `/api/v2/projects/{id}/versions` | 版本历史 |
| GET | `/api/v2/projects/{id}/reports/{version}` | 报告 + 证据（含 tool/params/retrieved_at/lineage） |
| GET | `/api/v2/projects/{id}/reports/{version}/export?format=markdown\|html&compare_project_id=...` | 后端导出 Markdown/HTML（含候选对比与证据附录） |
| POST | `/api/v2/projects/{id}/confirm` | 确认应用（必须 `confirmed=true`） |
| POST | `/api/v2/projects/{id}/archive` | 归档（必须 `confirmed=true`） |
| POST | `/api/v2/projects/{id}/rollback` | 回退到已确认/已归档历史版本并生成新版本（必须 `confirmed=true`） |

阶段一兼容端点（`/api/projects`、`/api/projects/{id}/calculate` 等）继续保留；完整 OpenAPI 见运行后的 `/docs`。

---

## 8. 测试与评测

- 全量 pytest：共 **83 passed**（阶段一 64 项 + 阶段二 14 项 + 阶段三 5 项：对比、导出、证据字段、HTML 转义、golden set 评测、结构化日志）；命令见 3.4。
- golden set：`evaluation/golden_set.json`，10 个画像覆盖杭州/成都、商场/社区/街边店、预算 15 万–120 万、经验/在店程度/风险偏好全组合；每个 case 校验投入区间、回本区间、必须触发的风险提示、结论、悲观情景权重、画像报告重点与报告一致性。
- 评测结果输出：`demo_outputs/eval_results.json`（通过率、逐项检查、关键指标、耗时）。

---

## 9. 约束与声明

- 所有财务/评分/敏感性计算由确定性 Python 纯函数完成；计算引擎不依赖 LLM、不依赖网络；LLM 仅可选做文本槽位抽取，且输出经 Pydantic 白名单校验，禁止财务字段。
- 前端不直接访问数据库、不做财务计算；报告数字必须来自后端计算结果与证据库，并在生成后做数字一致性校验。
- Mock 数据显式标注来源；位置指数/TGI/POI/可达圈口径红线写入界面与报告。
- 不执行无确认的系统级安装；不执行破坏性数据库迁移（升级/重置前备份 `data/app.db`）；不允许无确认覆盖已确认版本。
- 本原型不构成投资建议，不代替用户作出投资决策。
