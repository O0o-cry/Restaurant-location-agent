# 版本记录（CHANGELOG）

本项目采用语义化版本号（`MAJOR.MINOR.PATCH`），每个阶段存档对应一个 git 标签（annotated tag）。

## [v1.0.0] — 2026-12-26 · 首个完整原型存档

可演示、可审计、可解释的餐饮加盟选址与投资回报测算 Agent：FastAPI + LangGraph + Streamlit + SQLite/SQLAlchemy，默认使用示例/模拟位置数据与示例成本模板，离线可跑通全流程。

### 新增（Added）

- **确定性财务引擎** `src/restaurant_roi/finance.py`
  - 一次性投入（9 项，区分可回收/沉没）、月度固定现金成本与折旧、变动成本率与边际贡献、盈亏平衡（会计/现金口径）、中性回本周期、年化 ROI、坪效、24 个月现金流投影。
  - 三情景（乐观 ×1.18 / −1pp / ×0.98；悲观 ×0.80 / +3pp / ×1.05）与 7 因素单因素敏感性（龙卷风）。
  - 五维综合评分（回本 35% / 盈利 20% / 预算 15% / 位置 15% / 抗风险 15%）与按风险偏好的判定阈值（保守 80/60、稳健 75/55、进取 70/50）。
  - 14 类风险标记（预算缺口、薄缓冲、悲观亏损、回本过长/过短、房租占比、产能封顶、新手清单、店主机会成本、托管代理风险等），可回链证据编号。
- **位置数据层** `src/restaurant_roi/location/`
  - `LocationDataProvider` 接口；`MockProvider`（8 个示例点位：杭州/成都 × 商场/社区/街边，`as_of=2026-09`）；`MCPProvider` 云睿 MCP 适配器（工具归一化、未配置时显式报错/降级，不伪造数据）。
  - 17 项能力目录与口径（`data/capability_catalog.json`）；位置综合分与营收因子（客流^0.8、竞争、可达性、TGI、消费等级→客单价、产能上限）。
- **证据库与审计** `evidence.py`、`audit.py`
  - 每版本 159 条证据（user 9 / mock 17 / assumption 36 / computed 97），含来源、工具、参数、口径、时间、置信度、示例标记与血缘；支持按版本/来源/指标查询与逐层追溯。
  - 审计动作：创建项目/方案、更新、计算、应用、回退、取消待确认、预览/导出报告、对话留痕。
- **画像适配** `persona.py` + `calc_service.py`
  - 首次开店追加流动资金 +1 月、全职在店核减 1 名员工、纯投资型计入托管费 8% 与督导费 1,500 元/月、保守型追加预留并提高阈值；报告重点随画像变化；用户覆盖优先于画像规则。
- **版本与确认门禁** `versioning.py`
  - 草稿 → 已应用 → 作废状态机；参数哈希幂等计算；应用/回退/导出必须 `confirmed=true`；回退克隆生成新的已应用版本（证据重新编号并保持血缘闭包），历史不删除、不覆盖。
- **报告与数字一致性校验** `report.py`、`consistency.py`
  - 确定性 Markdown 报告（含示例数据声明、四项口径红线、假设清单、证据索引、免责声明）；数字注册表（动态数字 + 静态白名单 + 关键证据必现）；生成后校验与导出前复核；草稿版本禁止导出。
- **对话编排** `chat/`（LangGraph）
  - 规则槽位抽取与 20+ 意图（收集信息、改参、重算、应用/回退/导出确认、取消、对比、报告、帮助、点位、口径解释、新方案）；可选 LLM 增强（默认关闭，带数字守卫，失败自动回退）。
- **API 与前端**
  - FastAPI 25 个路径 / 26 个操作，统一错误码（404/409/422）；OpenAPI 文档与 `/docs`。
  - Streamlit 五页签前端（对话 / 参数与版本 / 多方案对比 / 报告与导出 / 证据与审计），与后端 26 个操作一一匹配。
- **脚本、演示产物与测试**
  - `scripts/run_api.py`、`scripts/demo_scenarios.py`；`demo_outputs/` 三份演示产物（商场店 v2 报告、社区店 v1 报告、对比摘要）。
  - `tests/` 8 个测试文件 + `conftest.py`，共 56 个用例。
- **文档**
  - `README.md`、`docs/MODEL_AND_ASSUMPTIONS.md`、`ACCEPTANCE_REPORT.md`；上级目录 `TASK_UNDERSTANDING.md`、`ENV_REPORT.md`、`PLAN.md`。

### 修复（Fixed，测试驱动）

- 统一 `utcnow()` 与对话消息时间为无时区 UTC，修复「刚写入带 Z、SQLite 读回无 Z」的序列化不一致（`models.py`、`audit.py`）。
- 修复回退克隆在 `flush()` 后原地修改 `result_json.meta.version_id/version_no` 不落库的问题：改为构造 `PlanVersion` 前写入统一的新 `new_id`（`versioning.py`）。
- REST `POST /api/projects/{id}/pending/cancel` 取消待确认动作补充 `cancel_pending` 审计记录（`api/routes.py`）。

### 验证（Verification）

- `pytest`：**56 passed**（约 4.4s；0 failed / 0 skipped）。
- 编译：`src 31 + scripts 2 + frontend 1 + tests 9 = 43` 个 `.py` 全部通过。
- 演示：`python scripts/demo_scenarios.py` 端到端成功；`demo_restaurant_roi.db` 含 5 个版本、636 条证据、27 条审计、26 条消息、2 份导出报告。
- 报告一致性：商场店 v2（校验 248 个数字 token，required 23，unmatched=[]，passed=true）、社区店 v1（246 个 token，required 23，passed=true）；三类篡改（数字、证据编号、小数）均可检出。
- 前后端契约：前端 26 处 API 调用与后端 OpenAPI 26 个操作 26/26 匹配。
- 基准结果（示例数据）：商场店一次性投入 299,900 元、中性回本 6.04 月（悲观 7.52 / 乐观 5.85）、综合评分 93.8；社区店 232,600 元、21.06 月（悲观 48.43 / 乐观 14.60）、评分 74.0；商场店房租改 1.2 万后 329,300 元、回本 7.25 月、评分 90.0。

### 已知限制（Known Limitations）

- 位置与成本数据均为示例/模拟数据，不代表真实商圈或品牌报价；不构成投资建议。
- `MCPProvider` 未接入真实云睿 MCP 工具调用器、凭据与分类/品牌编码映射（已做适配器、归一化与 fake caller 单测）。
- LLM 增强默认关闭，未用真实 Key 端到端验证。
- Streamlit 仅完成编译与接口路径核对，未做浏览器级交互回归。
- 报告导出只落库 `exported` 标记并写审计，不直接生成 PDF/下载文件。
- 当前验证环境 `agent-restlocation` 未安装 pytest，测试通过 `PYTHONPATH` 注入既有纯 Python 包运行；标准方式为 `pip install -e ".[dev]"` 后 `python -m pytest tests`。
- 基准商场店需求（260.02 单/日）高于面积产能（225 单/日），客流类因素敏感性为 0，已在报告与模型文档说明。

### 复现命令

```bash
cd 3_restaurant_roi_agent
pip install -e ".[dev]"        # 安装运行与测试依赖
python scripts/demo_scenarios.py
python -m pytest tests
python scripts/run_api.py      # http://127.0.0.1:8080
streamlit run frontend/streamlit_app.py
```

### 存档说明

- 仓库根：工作区根目录（包含阶段文档与 `3_restaurant_roi_agent/` 工程）。
- `.gitignore` 排除：输入参考材料（`1_MCP_introduction/`、`2_agent-service-toolkit-main/`、`2_题目介绍.txt`）、探测/工具内部目录（`.probe/`、`.box-agent/`）、Python 与 pytest 缓存、`.env`、运行期 SQLite 数据库（可由演示脚本重建）。
