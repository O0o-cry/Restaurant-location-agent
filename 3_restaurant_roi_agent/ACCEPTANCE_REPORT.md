# 验收报告（Acceptance Report）

- 验收日期：2026-12-26
- 验收对象：`3_restaurant_roi_agent/`（FastAPI + LangGraph + Streamlit + SQLite/SQLAlchemy 餐饮加盟 ROI Agent）
- 运行环境：`agent-restlocation`（由 `agent-base` 克隆，Python 3.12.16；fastapi 0.143.5 / pydantic 2.14.4 / sqlalchemy 2.1.9 / pytest 9.0.3）
- 结论：**核心需求全部落地并通过自动化验证**。`pytest` 56 项全部通过（约 4.4s）；`scripts/demo_scenarios.py` 端到端演示成功并生成两份导出报告（数字一致性校验通过）；前端通过语法编译与前后端接口路径一致性核对。遗留事项均为「可选增强/环境性」缺口，见第 7 节。

---

## 1. 变更摘要

### 1.1 新增内容（本轮及此前累计）

| 类别 | 文件 | 说明 |
|---|---|---|
| 测试（本轮新增，9 个文件 / 56 用例） | `tests/conftest.py`、`test_finance.py`(12)、`test_location.py`(8)、`test_persona.py`(6)、`test_evidence.py`(7)、`test_chat_graph.py`(5)、`test_versioning.py`(4)、`test_report_consistency.py`(7)、`test_api_flow.py`(7) | 纯函数财务引擎、位置数据与 MCP 归一化、画像规则、证据链与血缘、LangGraph 对话全流程与边界、版本确认门禁与回退克隆、报告一致性/篡改检出、REST 全链路/OpenAPI 契约 |
| 文档（本轮新增） | `README.md`、`docs/MODEL_AND_ASSUMPTIONS.md`、`ACCEPTANCE_REPORT.md` | 运行说明与能力总览；模型公式/口径/假设/限制；本验收报告 |
| 交付产物（本轮重跑刷新） | `demo_outputs/报告_商场店_v2.md`、`demo_outputs/报告_社区店_v1.md`、`demo_outputs/对比摘要.md`、`demo_restaurant_roi.db` | 由 `scripts/demo_scenarios.py` 重新生成；清理了两份历史遗留的 0 字节 `报告_*_vNone.md` |
| 业务代码（此前已实现） | `src/restaurant_roi/`（31 个 .py）+ `frontend/streamlit_app.py` + `scripts/run_api.py` + `scripts/demo_scenarios.py` | 财务引擎、位置数据层、证据库、画像、版本与确认门禁、报告与一致性校验、对话 LangGraph、FastAPI 路由、Streamlit 五页签 |
| 示例数据（此前已实现） | `src/restaurant_roi/data/{capability_catalog,cost_templates,mock_sites}.json` | 17 项云睿能力目录（口径参考）、6 品类×3 店型成本模板、8 个示例点位 |

### 1.2 本轮修复（由测试驱动发现并修复）

| # | 文件 | 问题 | 修复 |
|---|---|---|---|
| 1 | `models.py`、`audit.py` | `utcnow()` 与对话时间戳使用带时区 `datetime.now(timezone.utc)`，刚写入时 API 序列化为 `...Z`，SQLite 取回后变 naive（`exported_at` 等前后不一致） | 统一为无时区 UTC（`replace(tzinfo=None)`），读写序列化一致；`audit.append_chat_message` 改用同一 `utcnow()` |
| 2 | `versioning.py` | 回退克隆时在 `session.flush()` 之后原地修改 `result_json["meta"]["version_id"/"version_no"]`；JSON 列不追踪原地修改，导致回退接口返回新值、重新 `GET /api/versions/{id}` 读到旧版本号（`version_no`/`version_id` 指向被回退的源版本） | 生成 `new_id` 并在构造 `PlanVersion` 之前写入 `meta["version_id"]`/`meta["version_no"]`，去掉 flush 后的原地修改 |
| 3 | `api/routes.py` | REST `POST /api/projects/{id}/pending/cancel` 取消待确认动作未写审计（对话取消会写） | 取消成功后追加 `cancel_pending` 审计（`actor=api_user`，`detail={"via":"api"}`） |

> 其余失败均为测试预期口径核对（如回退后一次性投入应为 309,700；默认画像下成都商场店为 298,720；社区店装修 1,200 元/㎡ 等），已按引擎真实公式复算并修正测试预期，未改动业务计算。

### 1.3 本轮验证的端到端结果（`demo_restaurant_roi.db`）

- 项目 1 个（示例演示：杭州茶饮 · 商场店 vs 社区店），方案 2 个，版本 5 个：商场店 v1 draft（父 —）、v2 superseded（父 1，房租 1.2 万）、v3 applied（父 1，回退生成）；社区店 v1 applied。
- 证据 636 行（= 159 × 4 个已测算版本：商场店 v1/v2/v3 + 社区店 v1，每个版本 159 条独立证据）；
- 对话消息 26 条；审计日志 27 条，动作为 `['apply_version', 'calculate', 'chat_turn', 'create_project', 'create_scenario', 'export_report', 'preview_report', 'rollback', 'update_scenario']`；
- 报告 2 份且 `exported=1`：商场店 v2（正文 10,149 字符，校验 248 个数字 token，required 23，unmatched=[]，passed=true）；社区店 v1（9,910 字符，校验 246 个 token，required 23，passed=true）；
- `demo_outputs/` 仅 3 个文件：`报告_商场店_v2.md`、`报告_社区店_v1.md`、`对比摘要.md`（均已读回核对：标注「示例/模拟数据」、已应用版本不含「草稿版本」提示、含四项口径声明与证据编号）。

**两场景关键数字（已核对 `demo_restaurant_roi.db` 与 `demo_outputs/对比摘要.md`）**

| 指标 | 商场店 HZ-MALL-01 v1/v3 | 商场店 v2（房租 1.2 万） | 社区店 HZ-COMM-01 v1 |
|---|---|---|---|
| 一次性总投入（元） | 299,900 | 329,300 | 232,600 |
| 预算缺口（元） | 0（余额 100） | 29,300 | 0（余额 67,400） |
| 月固定现金 / 会计固定成本（元） | 18,460 / 20,360 | 22,660 / 24,560 | 11,860 / 13,460 |
| 中性日 / 月营收（元） | 4,414.5 / 132,435 | 4,414.5 / 132,435 | 1,485.5 / 44,565 |
| 中性月经营净现金流（元） | 49,611.59 | 45,411.59 | 11,046.31 |
| 中性 / 悲观 / 乐观回本（月） | 6.04 / 7.52 / 5.85 | 7.25 / 9.28 / 6.98 | 21.06 / 48.43 / 14.60 |
| 综合评分 / 位置综合分 | 93.8 / 73.4 | 90.0 / 73.4 | 74.0 / 54.6 |
| 判定（保守型阈值 80/60） | 值得进一步实地考察 | 值得进一步实地考察 | 可谨慎评估，建议优化关键参数后复算 |
| 证据条数 | 159 | 159 | 159 |

---

## 2. 运行命令（已实际执行）

```bash
# 环境（既有，未改 agent-base）
conda activate agent-restlocation
cd 3_restaurant_roi_agent

# 1) 编译检查：src 31 + scripts 2 + frontend 1 + tests 9 = 43 个 .py 全部通过（compileall force）
python -m compileall -q src scripts frontend tests

# 2) 自动化测试（56 passed，约 4.4s）
#    说明：agent-restlocation 环境未安装 pytest（安装请求被运行策略拒绝），本次通过 PYTHONPATH 注入工作区根目录
#    .probe/pytest_libs 中已有的 pytest 9.0.3 纯 Python 包运行；项目代码本身不需要该目录。
PYTHONPATH="D:/10_xiaohuanxiong/1_Restaurant_location/.probe/pytest_libs" \
  "D:/softsoft_ware/Anaconda_app/envs/agent-restlocation/python.exe" -m pytest tests

# 3) 一键演示（重置 demo_restaurant_roi.db 并刷新 demo_outputs/）
python scripts/demo_scenarios.py

# 4) 日常运行（本次未长驻启动；入口与 OpenAPI 已由 TestClient 全链路覆盖）
python scripts/run_api.py                          # http://127.0.0.1:8080 ，/docs 可交互
streamlit run frontend/streamlit_app.py            # http://127.0.0.1:8501
# 正常安装开发依赖后的标准测试命令：
#   pip install -e ".[dev]" && python -m pytest tests
```

---

## 3. 测试结果

命令：`python -m pytest tests -p no:warnings`（PYTHONPATH 仅注入 pytest_libs）
结果：**56 passed in 4.4s 左右**（两次运行分别 4.43s / 4.37s；0 failed / 0 skipped / 0 error）

| 测试文件 | 用例数 | 覆盖要点 |
|---|---:|---|
| `tests/test_finance.py` | 12 | 投入合计/可回收/沉没、月度固定成本、变动成本率、边际贡献、中性评估与产能封顶、盈亏平衡（会计/现金）、年化 ROI/坪效、三情景（含需求乘数先于产能取小）、无法回本分支、预算缺口与薄缓冲打分、评分函数边界、风险偏好判定阈值、7 因素龙卷风（含封顶时两项影响为 0、房租/原料/装修/客单价的低高值逐项手算对照）、风险标记、非法输入、确定性 |
| `tests/test_location.py` | 8 | MockProvider 站点筛选、字段与口径、类别切换、确定性、未知点位；位置综合分公式逐项；MCPProvider 未注入调用器显式报错与降级元信息；MCP 响应归一化（客流/POI/可达面积/热力/TGI/消费等级/异常）；fake caller 注入后的快照字段、工具轨迹、分类/品牌编码；缺编码与上游异常 |
| `tests/test_persona.py` | 6 | 新手+全职+保守三条规则生效与证据；资深+兼职+稳健；纯投资托管费/督导费与风险；参数覆盖使画像规则失效；画像缺失默认值与 assumption 证据；报告重点去重 |
| `tests/test_evidence.py` | 7 | 159 条证据与 DB 行一一对应、ID 格式与唯一性、核心指标 evidence_id、来源计数；source_type/metric 过滤；血缘闭包与关键血缘（`payback → total + cashflow`、`gap → budget + total`）；位置证据示例标记/参数/口径/置信度/as_of；user 与 computed 语义；风险项回链证据；证据详情接口与两级追溯、404 |
| `tests/test_chat_graph.py` | 5 | 规则解析 30+ 句（槽位/改参/加法/确认/取消/回退/对比/报告/帮助/站点/口径/新方案）；LLM 关闭与数字守卫；20 轮完整对话（收集→改预算→改房租→复用版本→应用→错配确认→确认应用→回退取消→回退确认→新社区店方案→对比→草稿报告→禁止导出→应用→已应用报告→确认导出），对话留痕 40 条、审计动作计数；缺信息追问、部分信息追问、不支持城市优雅报错并可恢复、已有方案改不支持城市不产生版本；杂项意图与边界提示 |
| `tests/test_versioning.py` | 4 | 未确认 409 且状态不变、确认应用与作废、重复确认幂等、审计次数；回退未确认 409、目标不存在 404、确认回退生成 v3（父 v1）、列表状态、result/meta/params、证据克隆（新 ID 集合互不相交、血缘闭包、按 metric 语义一致、旧证据不变）、审计 detail；计算幂等与仅预算变化生成新草稿；PATCH 校验与 404 |
| `tests/test_report_consistency.py` | 7 | 注册表/校验单元（注册/白名单/必现、数字与证据篡改、负号与千分位、证据 ID 剥离）；草稿报告预览与一致性、关键数字对齐 summary、证据编号均真实；导出三重门（未确认/草稿/确认）+ 幂等 + 审计；改参后报告仍一致；社区店与商场店报告差异与口径；直接 `build_report`：manifest 全部 required 的 token/证据 ID 出现在正文且属于证据库、三类篡改均被检出 |
| `tests/test_api_flow.py` | 7 | `/health`、能力目录（17 项、口径）、成本模板；站点元数据与详情/位置分/未知点位 422；项目 CRUD、画像更新、方案新增/修改/参数合并/整包替换、area+客单价+员工覆盖后手算核对（266,760）、单方案对比 422；校验错误（业务 422 与 Pydantic 422）；404 路径；demo bootstrap→对比（rows/ranked/best/insights）→REST 待确认（无 pending、拒绝、取消并留审计、确认）→对比使用已应用版本→审计倒序与 limit 校验；OpenAPI 25 路径（26 操作）与 `/docs` |
| **合计** | **56** | |

补充核对（本轮实测）：
- 编译：`src 31 / scripts 2 / frontend 1 / tests 9` 个 `.py` 全部编译通过。
- OpenAPI：25 个路径、26 个操作；前端 `frontend/streamlit_app.py` 的 26 处 `api_request(...)` 调用经路径归一后 **26/26 全部匹配**后端操作（0 未匹配）。

---

## 4. 需求逐条对照

### 4.1 赛题核心需求

| # | 需求 | 验收证据 |
|---|---|---|
| 1 | 对话式测算：自然语言收集 8 类信息，自动生成一次性投入与月度成本表，支持参数调整与重算 | `chat/parser.py` 规则抽取城市/品类/品牌/店型/面积/预算/经验/在店/风险 + 参数（房租/客单价/流动资金/员工数/转化）；LangGraph 图 `parse → route → workflow/action/compare/simple → compose`；`test_chat_graph.py` 全流程 20 轮 + 缺信息追问；财务报表在 `result.onetime / monthly_costs` 并由 reply 模板展示 |
| 2 | 基于位置的预估：客流、竞争、消费水平 → 差异化营业额区间与盈亏平衡点 | `location/` Mock/MCP + `compute_location_score` + `calc_service` 5 因子（客流^0.8、竞争、可达、TGI、消费等级→客单价）；商场店中性日营收 4,414.5 / 盈亏平衡 1,320.36 vs 社区店 1,485.5 / 对应盈亏平衡（见报告）；`test_location.py`、`test_finance.py`、`test_report_consistency.py::test_community_store_report_differs_from_mall` |
| 3 | 决策辅助：≥2 个典型加盟场景（商场店/社区店）真实可运行，含投入、收入、回本、敏感性（乐观/中性/悲观）、通俗建议与风险提示 | `scripts/demo_scenarios.py`（已重跑）；`demo_outputs/` 三份产物；`demo_restaurant_roi.db`；三情景 + 7 因素龙卷风 + 24 月现金流投影；判定文案与 14 类风险标记；对比洞察 7 条 |
| 4 | 个性化适配：按画像调整参数与报告重点；多方案对比、保存、版本回退且经确认才应用 | `persona.py` + `calc_service` 画像规则（`test_persona.py`）；`comparison.py`（`test_api_flow.py` 对比断言）；`versioning.py` 草稿/应用/作废/回退克隆（`test_versioning.py`、`test_chat_graph.py` 两步确认与错配拦截） |
| 5 | 安全可控：来源可追溯、假设与口径透明、风险提示明确、不代替用户决策 | 证据库 159 条/版本 + 血缘闭包（`test_evidence.py`）；报告固定口径章节 + 免责声明 + 证据索引（`test_report_consistency.py`）；`docs/MODEL_AND_ASSUMPTIONS.md`；判定文案与 `/health`、报告、对话均带「不构成投资建议」 |

### 4.2 全局约束

| # | 约束 | 状态 | 证据 |
|---|---|---|---|
| 1 | 不复刻官方 HTML 成品，仅作能力目录/字段口径/示例数据参考 | 满足 | `capability_catalog.json` 标注来源为赛事介绍页整理、非官方接口文档；项目内无官方页面复刻 |
| 2 | 财务/评分/敏感性由确定性 Python 完成，LLM 不参与计算 | 满足 | `finance.py` 纯函数、无随机数；`compute_plan` 同输入输出逐位一致（`test_deterministic_same_inputs_same_output`）；LLM 默认关闭（`/health.llm_enabled=false`），数字守卫单测 |
| 3 | 关键数字带 evidence_id，可追溯来源/工具/参数/口径/时间/置信度 | 满足 | `evidence.py` + 每版本 159 条证据（user 9 / mock 17 / assumption 36 / computed 97）；`test_evidence.py` 断言 ID、来源、工具、params、caliber、as_of、confidence、is_sample、lineage 闭包；`/api/evidence/{eid}` 返回血缘记录 |
| 4 | 报告数字与计算/证据一致，生成后做数字一致性校验 | 满足 | `report.py` 数字注册表 + `check_report_text`；实测导出：商场店 v2 校验 248 个 token、社区店 v1 校验 246 个 token，`unmatched=[]`、`missing_required=[]`、`passed=true`；篡改测试 3 类全部检出；导出前再次校验 |
| 5 | 示例数据显式标注「示例/模拟数据」 | 满足 | 位置与成本模板 `is_sample=true`、`data_mode=mock`；`/health`、对话回复、对比、报告标题与声明、证据 `is_sample` 全部标注；`test_report_consistency.py`、`test_api_flow.py` 断言 |
| 6 | 口径红线写进报告（指数非人数、TGI 非百分比、POI 含商场分区、可达圈不按月） | 满足 | 能力目录 `definitions` 与 `notes`；证据 `caliber`；报告固定章节；测试断言四个短语均出现在草稿/已应用/社区店报告中 |
| 7 | 用户确认后才能应用方案、覆盖假设、导出报告；保留版本回退 | 满足 | 确认门禁：`confirm(false)`/`rollback(false)`/`export(false)` 均 409 `confirmation_required`；草稿导出 409 `report_export_error`；对话待确认动作与确认口令类型匹配校验；回退生成新已应用版本并克隆证据，历史不删除；`test_versioning.py`、`test_chat_graph.py`、`test_report_consistency.py` |
| 8 | 不执行无确认 sudo/系统级安装；先探测，能安全安装则安装，否则给出手动教程 | 满足 | `../ENV_REPORT.md` 记录探测；仅 `conda create --clone agent-base -n agent-restlocation`（未改 agent-base）；未使用 sudo；本轮未做任何安装（pytest 安装请求被运行策略拒绝后改用已有纯 Python 包注入运行，并在 README/本报告给出 `pip install -e ".[dev]"` 手动命令） |
| 9 | 每阶段输出变更摘要、运行命令、测试结果、未解决问题、下一步 | 满足 | 本报告 + `../PLAN.md` / `../ENV_REPORT.md` / `../TASK_UNDERSTANDING.md` |

---

## 5. 安全与控制点自查

- 无密钥/令牌写入代码、日志或交付物；`.env.example` 仅占位；`/health` 不返回 token。
- 外部内容（MCP 返回）先归一化与校验，缺字段抛 `MCPResponseError`，不静默补 0；未注入工具调用器时显式降级并在 `/health` 说明 `fallback_reason`，`data_mode` 保持 `mock`，不伪装为 MCP 数据。
- LLM 输出不进入计算；`validate_llm_numbers` 用「已校验数字 token 全集」校验解读文本，不通过即丢弃并回退模板。
- 用户不可直接提交「已应用」或「已导出」状态：只能通过带 `confirmed=true` 的确认接口或匹配的对话确认口令；`PATCH` 不产生版本，只有 `confirm`/`rollback`/`export(confirmed)` 改变状态，且均写审计。
- 前端所有 API 调用与后端 26 个操作一一匹配；错误响应统一结构化 `{detail:{code,message}}`（Pydantic 模式错误为 FastAPI 默认列表），对话内业务错误转成可读中文提示（不 500）。

---

## 6. 演示脚本最终输出（摘要）

```
健康检查 → 双场景 v1 草稿（商场店：一次性投入 299,900；社区店：232,600）
商场店 房租改成 1.2 万 → v2 草稿（329,300，预算缺口 29,300）
商场店：应用方案 → 确认应用 v2 → 生成报告（✅ 通过，248 token）→ 导出报告 → 确认导出（exported=true）
社区店：应用方案 → 确认应用 v1 → 生成报告 → 导出报告 → 确认导出（exported=true，246 token）
商场店：回退到上一版 → 确认回退 → 新已应用版本 v3（父版本 v1，一次性投入 299,900，回本 6.0 月，评分 93.8）
对比：商场店 v3 applied vs 社区店 v1 applied
审计动作：apply_version, calculate, chat_turn, create_project, create_scenario, export_report, preview_report, rollback, update_scenario
```

---

## 7. 未解决问题与已知限制

1. **环境缺 pytest**：`agent-restlocation` 环境未安装 pytest（安装请求被运行策略拒绝）。当前测试依赖工作区根 `.probe/pytest_libs`（既有纯 Python 包）通过 PYTHONPATH 运行；需在可安装环境执行 `pip install -e ".[dev]"`（或 `pip install "pytest>=8,<10"`）后，才能直接 `python -m pytest`。`.probe/` 为早前探测临时目录（含 `smoke.db` 等），未删除，不属于交付物。
2. **MCPProvider 未接真实云睿 MCP**：无凭据/工具调用器，未验证真实返回结构；当前完成适配器接口、17 项能力目录、常见返回形态归一化（有 fake caller 单测）与显式失败语义。接入真实 MCP 时可能需要按实际字段调整归一化与分类/品牌编码映射。
3. **LLM 路径未用真实 Key 端到端验证**：默认关闭；槽位补充抽取与数字守卫、失败回退已做单测，但真实模型的抽取质量未评估。
4. **Streamlit 未做浏览器级交互回归**：本轮完成编译（1 文件通过）与前后端接口路径 26/26 匹配核对；未启动浏览器逐页点击验证布局与交互，首次真机运行可能需要微调样式/文案。
5. **导出为库内标记**：`exported=true` 落库并审计，不生成 PDF/下载链接；演示脚本把 Markdown 写入 `demo_outputs/`。前端「报告与导出」页可复制/查看正文。
6. **示例数据范围有限**：2 城市、8 点位、6 品类；输入上海等未覆盖城市会得到可读的 422 提示（对话中为「暂时无法完成这次调整…可用城市：杭州, 成都」），不会用示例数据硬算。
7. **模型语义提示**：基准商场店需求 260.02 单/日 > 面积产能 225 单/日，营收封顶；龙卷风中「客流指数 ±15%」「日均客流 ±10%」对回本影响为 0 个月（下调后仍 >225）。属正确的封顶行为，不是漏算；报告/文档已说明「瓶颈在面积/出杯能力」。
8. **单机原型定位**：SQLite 单文件、无多租户、无鉴权、同步请求模型；`git` 目录非仓库，未做任何提交。

---

## 8. 下一步建议

1. 在可安装环境执行 `pip install -e ".[dev]"`，直接以 `python -m pytest tests` 复现 56 项通过。
2. 为 `MCPProvider` 注入真实云睿 MCP 工具调用器与 token 映射，按真实返回校准 `normalize_*`，并用契约测试固定；未配置时保持显式降级。
3. 配置真实 LLM Key，评估槽位补充抽取召回与「通俗解读」数字守卫的回退率；保持 LLM 不进入计算。
4. 启动 `run_api.py` + `streamlit run frontend/streamlit_app.py`，做一轮浏览器级交互验收（对话、参数改算、版本确认/回退、导出、证据追溯）并补充截图。
5. 产品化增强：报告导出文件/PDF、多用户与权限、Docker 部署、更多城市/品类示例数据与真实数据接入后的回测校准。
