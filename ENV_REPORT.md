# ENV_REPORT.md — 环境与现有代码结构探测报告

> 探测时间：2026-12-26 ｜ 平台：Windows (win32) ｜ Shell：Bash (Git Bash)

## 1. 运行时与工具探测

| 项目 | 探测结果 |
|---|---|
| 系统 Python（受管运行时） | `C:\Users\Administrator\.office-raccoon\agent\box-agent-runtime\runtime\python\python`，Python 3.12.6 |
| Conda | 可用（conda 26.5.3，base 位于 `D:\softsoft_ware\Anaconda_app`） |
| 现有环境 `agent-base` | Python 3.12.16，`D:\softsoft_ware\Anaconda_app\envs\agent-base`，已安装 FastAPI/LangGraph/Streamlit/SQLAlchemy 等 |
| 新环境 `agent-restlocation` | **已通过 `conda create -n agent-restlocation --clone agent-base -y` 克隆成功**，未改动 `agent-base`；并在克隆环境中补装 `pytest` |
| SQLite | 3.54.1（Python 内置 sqlite3，可用） |
| Git | 当前目录**不是 Git 仓库**（`git status` 返回 128），因此无分支/提交操作 |
| 磁盘 | D: 可用约 120 GB，克隆环境空间充足 |
| 网络/付费服务 | 未配置任何 LLM API Key（OPENAI/DEEPSEEK/ANTHROPIC/… 均未设置）；未配置高德/云睿 MCP 凭据（AMAP_*/MCP_AMAP_URL 均未设置） |
| 浏览器/CLI | 浏览器工具可用；`dws/kdocs-cli/lark-cli/tmeet/wecom-cli` 未安装（本任务不需要） |

> 注意：宿主环境变量中存在 `PYTHONPATH` 指向技能工具目录，运行本项目时应置空 `PYTHONPATH` 或使用项目 `src` 布局，避免跨环境包污染。

## 2. `agent-base` / `agent-restlocation` 关键依赖

| 包 | 版本 | 用途 |
|---|---|---|
| fastapi | 0.143.5 | API 服务 |
| pydantic / pydantic-settings | 2.14.4 / 2.16.3 | 数据模型与配置 |
| langgraph | 1.2.25 | Agent 状态图编排 |
| langchain-core / langchain-openai | 1.6.13 / 1.7.2 | 可选 LLM 抽取/解释 |
| langchain-mcp-adapters / mcp | 0.3.2 / 1.30.0 | MCP 适配器（可选） |
| streamlit | 1.66.1 | 前端 |
| SQLAlchemy | 2.1.9 | 业务持久层 ORM |
| aiosqlite | 0.22.1 | 异步 SQLite 驱动 |
| httpx | 0.28.1 | 测试客户端 |
| uvicorn | 0.54.0 | ASGI Server |
| altair / pandas / numpy | 6.3.0 / 3.0.6 / 2.5.5 | 图表与表格 |
| pytest | 克隆环境已补装（`>=8,<10`） | 自动化测试 |

**缺失但非必需（未安装，采用零依赖替代）**：`structlog`（改用标准库 logging + JSON Formatter）、`plotly`（改用已安装的 Altair）、`pytest-asyncio`（同步测试 + `asyncio.run` 覆盖异步图）。

## 3. 现有仓库结构

```
D:\10_xiaohuanxiong\1_Restaurant_location\
├── 2_题目介绍.txt                                  # 赛题说明（五维评价标准）
├── 1_MCP_introduction\
│   └── 餐饮开店选址与投资测算 Agent-云睿MCP核心能力介绍.html   # 仅作能力目录/字段口径/示例数据参考
└── 2_agent-service-toolkit-main\                   # 现有通用 Agent 框架（FastAPI + LangGraph + Streamlit）
    ├── pyproject.toml                              # 依赖与 pytest/ruff 配置
    ├── langgraph.json
    ├── src\
    │   ├── core\settings.py, llm.py                # 平台配置（至少需 1 个 LLM Key 才能实例化 Settings）
    │   ├── agents\...                              # 10 个通用示例 Agent（chatbot/research/rag/...）
    │   ├── service\service.py, threads.py, agui.py # FastAPI 路由（/info,/invoke,/stream,/history,/threads）
    │   ├── memory\sqlite.py, postgres.py, mongodb.py  # 仅 LangGraph checkpointer 存储，无业务持久层
    │   ├── schema\...                              # ChatMessage / UserThreads 等通用模型
    │   ├── client\client.py                        # 通用 SSE 客户端
    │   └── streamlit_app.py                        # 通用聊天界面（645 行）
    └── tests\...                                   # 模板自带测试（依赖 OPENAI fake key 等）
```

**关键发现**：

1. 现有 toolkit 在 `agent-base` 中以 `OPENAI_API_KEY=sk-fake` 可成功 `import service.service` 并列出 10 个 Agent；但 `core/settings.py` 的 `model_post_init` 要求至少一个 LLM Key，否则无法启动服务。
2. 现有 toolkit **没有业务持久层**：SQLite 仅用于 LangGraph checkpoint（`checkpoints.db`），没有项目/方案/版本/证据/审计/报告等业务表。
3. 现有 toolkit 的 Agent 是通用演示型（research/rag 等），没有餐饮选址、财务测算、证据链、确认门禁、版本回退等能力。
4. `1_MCP_introduction` HTML 含 17 项云睿 MCP 能力、输入字段、返回结构、口径说明（如「指数不是人数」「TGI 不是百分比」「POI 含商场分区」「可达圈不按月统计」），以及杭州某商场的示例返回值。

## 4. 云睿 MCP 能力清单（来自 HTML，作为实现依据）

| 分类 | 能力（17 项） | 关键输入 | 返回/口径要点 |
|---|---|---|---|
| 常驻分析 | 行政区/商圈/自定义围栏（月级） | ds(YYYYMM), adcode/aoiId/circle/wkt, statsType(home/work/permanent/active), profile | 人口指数 + 属性分布（0–1 占比）；TGI=区域占比÷城市占比，非百分比；开启关联可返回点位明细 |
| 客流分析 | 行政区/商圈/自定义围栏（月均天级、月均小时级） | ds, 区域, dayType(allday/weekday/weekend/holiday), hours | 月均天级客流指数；小时级分时指数；不是精确人数 |
| 车流分析 | 自定义围栏（月均天级） | ds, 区域, locType | 车流指数，不解释为精确车辆数 |
| 热力 | 常驻热力（月级）/客流热力（月均天级、小时级）— 网格 | ds, 区域, scale(100/500/1000m), hours | 500m 网格热力指数与空间范围；指数不是人数或占比 |
| 点位 | 点位数量 / 点位明细（区域月级） | ds, 区域, brandOrCategory, code(2–6 位分类码/品牌码), fields | 数量/明细可能包含商场分区，不等同独立门店数；行政区不支持 category |
| 可达圈 | 步行（1–30 分钟）/ 驾车、自行车、电动车（等时/等距） | xy / x,y, mode(1/2/3), type(0–3), radius, timeType/interval/speed | 返回可达面积(km²)与边界 WKT；按中心点与出行条件查询，不按月统计 |

**可从 HTML 复用的示例数据（仅作 Mock 设计参照，均标注示例）**：
- 杭州某商场周末月均天级人口指数 130,159；周末小时级 17–19 点 24,951 / 25,223 / 23,069；
- 杭州某商场 500m 内购物中心类别点位 14 条（含商场分区）；
- 10 分钟步行可达面积 0.8185 km²；驾车 10 分钟 3.81 km²；自行车（12km/h）10 分钟 6.74 km²；
- 500m 网格热力指数样例：34.49 / 79.09 / 0 / 100（相对指数）。

## 5. 缺口与应对方案

| 缺口 | 应对 |
|---|---|
| 无业务持久层（项目/方案/版本/证据/审计/报告） | 新增 SQLAlchemy 2.x + SQLite 业务库（默认 `restaurant_roi.db`），表：projects / scenarios / plan_versions / evidence / reports / audit_logs / chat_messages |
| 无位置数据接入 | 定义 `LocationDataProvider` 接口；实现 `MockProvider`（默认，6+ 候选点位、跨 2 城市/3 店型）与 `MCPProvider`（可注入工具调用器的云睿 MCP 适配器 + 响应归一化，无凭据时明确报错不伪造） |
| 无财务模型 | 新增 `finance.py` 纯函数引擎：一次性投入、月度固定/变动成本、营收预估、产能约束、盈亏平衡、回本、三情景、单因素敏感性、评分、风险标记 |
| 无证据链与口径 | 新增 `evidence.py`（SQLite 证据库，source_type ∈ user/mock/mcp/assumption/computed，含 tool/params/caliber/as_of/confidence/lineage/is_sample） |
| 无确认门禁与版本 | 新增 `versioning.py`：计算生成 draft；apply/rollback/export 必须 `confirmed=true`；回退=克隆旧版为新版本；全量审计日志 |
| 无报告与校验 | 新增 `report.py`（确定性模板）+ `consistency.py`（数字注册表 + 全文扫描比对） |
| 无对话编排 | 新增 LangGraph 状态图 + 确定性规则槽位抽取 + 可选 LLM 抽取/润色（失败自动回退） |
| 无 LLM Key / 高德凭据 | 默认 `LocationDataProvider=mock`、`LLM_ENABLED=false`；全链路离线可演示；在 `.env.example` 给出可选配置项 |
| 现有 toolkit 代码冗余且依赖 LLM Key | 保留 `2_agent-service-toolkit-main` 作为参考与来源，不修改其代码；在 `3_restaurant_roi_agent/` 内新建聚焦、可独立运行的业务工程，复用其 FastAPI/LangGraph/Streamlit 技术栈与约定 |

## 6. 运行环境准备命令（已执行）

```bash
conda create -n agent-restlocation --clone agent-base -y
conda run -n agent-restlocation python -m pip install "pytest>=8,<10"
```

> 未执行任何 `sudo` 或系统级安装；原 `agent-base` 未被修改。

## 7. 阶段一（可运行底座）探测增量（2026-12-26 复核）

| 检查项 | 复核结果 |
|---|---|
| 运行解释器 | `D:\softsoft_ware\Anaconda_app\envs\agent-restlocation\python.exe`（Python 3.12.16）；关键依赖 fastapi 0.143.5 / pydantic 2.14.4 / pydantic-settings 2.16.3 / SQLAlchemy 2.1.9 / uvicorn 0.54.0 / httpx 0.28.1 / pytest 9.2.0 均可导入 |
| SQLite | 标准库 `sqlite3` 可用（3.54.1），无需额外安装或 `docs/manual_db_setup.md` |
| `data/` 写权限 | `3_restaurant_roi_agent/data/` 可创建并可写；`scripts/init_db.py` 已生成 `data/app.db`（12 张表；WAL；foreign_keys=1） |
| 新增数据文件 | `src/restaurant_roi/data/mock_location_fixtures.json`（17 项能力 fixtures，20,848 bytes，显式示例/模拟口径） |
| 数据库文件 | 默认 `3_restaurant_roi_agent/data/app.db`（`RESTAURANT_DB_URL` 可覆盖）；`*.db` 已由 `.gitignore` 忽略 |
| 测试运行方式 | `cd 3_restaurant_roi_agent && "D:\softsoft_ware\Anaconda_app\envs\agent-restlocation\python.exe" -m pytest -q` → 64 passed；`compileall src scripts tests` 通过 |
| 本机代理提示 | 环境存在 HTTP 代理变量时，`httpx` 访问 `127.0.0.1` 需 `trust_env=False` 或设置 `NO_PROXY=127.0.0.1`（真实 uvicorn 冒烟已用 `trust_env=False` 通过） |
| 未配置项（不影响底座） | 无 LLM Key、无云睿 MCP endpoint/token；默认 `location_provider=mock`、`llm_enabled=false`；`MCPProvider.query` 为显式占位 |

### 阶段一新增/修改文件（`3_restaurant_roi_agent/`）

- 新增：`src/restaurant_roi/trace.py`、`src/restaurant_roi/domain.py`、`src/restaurant_roi/foundation_service.py`、`src/restaurant_roi/data/mock_location_fixtures.json`、`scripts/init_db.py`、`tests/test_phase1_foundation.py`、`docs/PHASE1_FOUNDATION.md`
- 修改：`config.py`、`db.py`、`models.py`、`audit.py`、`evidence.py`、`versioning.py`、`assumptions.py`、`project_service.py`、`schemas.py`、`location/base.py`、`location/mock_provider.py`、`location/mcp_provider.py`、`location/service.py`、`api/routes.py`、`api/app.py`
- 数据表（12）：必需 9 表 `projects`、`user_profiles`、`site_candidates`、`assumption_sets`、`plan_versions`、`evidence`、`tool_calls`、`calculation_results`、`audit_logs`；v1.0 兼容 3 表 `scenarios`、`reports`、`chat_messages`
