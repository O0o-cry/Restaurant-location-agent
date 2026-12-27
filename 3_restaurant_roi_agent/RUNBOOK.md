# RUNBOOK（运维与故障排查手册）

适用目录：`3_restaurant_roi_agent/`。默认数据库 `data/app.db`（SQLite，WAL + 外键）；默认位置数据为 Mock 示例数据。

---

## 1. 常用命令

```bash
cd 3_restaurant_roi_agent

# 初始化/幂等建表（不会清空已有数据）
PYTHONPATH=src python scripts/init_db.py

# 启动后端（默认 127.0.0.1:8080）
PYTHONPATH=src python scripts/run_api.py --port 8080
# 健康检查
curl http://127.0.0.1:8080/health

# 启动 Streamlit 产品页（后端需先启动）
streamlit run frontend/streamlit_app.py
# 如后端不在 8080：设置 RESTAURANT_API_URL 或在侧边栏修改 API 地址

# 阶段三端到端演示（临时 SQLite，不污染 data/app.db）
PYTHONPATH=src python scripts/demo_stage3.py

# golden set 评测（10 个画像，离线 Mock）
PYTHONPATH=src python scripts/run_eval.py

# 全量测试（当前托管环境使用已有 .probe/pytest_libs 注入 pytest；已安装 pytest 时直接 pytest -o addopts="" -q）
PYTHONPATH="src;.probe/pytest_libs" python -m pytest -o addopts="" -q
```

Windows 下 `PYTHONPATH` 用分号 `;`，Linux/macOS 用冒号 `:`。

---

## 2. 故障速查表

| 现象 | 可能原因 | 排查与处理 |
|---|---|---|
| 前端提示“无法连接后端 http://127.0.0.1:8080” | 后端未启动；端口不一致；环境代理拦截本地地址 | 先访问 `/health`；确认 `RESTAURANT_API_URL` 与 `scripts/run_api.py --port` 一致；本机地址前端已设置 `trust_env=False` 直连，若仍失败检查防火墙/端口占用 |
| 启动报端口被占用 | 上一次 uvicorn 未退出 | 换端口 `python scripts/run_api.py --port 8081` 并同步前端 API 地址；或结束占用 8080 的进程 |
| `/health` 显示 `provider_requested=mcp` 但 `data_mode=mock` | 未配置 MCP 或 MCP 不可用，按设计显式降级 | 正常降级路径：响应 `data_source_degraded=true`，报告标注“数据来源降级”；配置真实端点/令牌后重启；不要静默当真实数据 |
| 接口返回 `409 confirmation_required` | 确认/归档/回退未带 `confirmed=true` | 前端二次确认按钮会自动带；curl/脚本调用需显式 `{"confirmed": true, "reason": "..."}` |
| 接口返回 `409 operation_error` 且提示“最大工具调用次数” | 单状态工具预算超限 | 检查 `engine_config.json → workflow.states.*.max_tool_calls`；一次测算正常使用 8 次工具调用、确认 9 次、归档 10 次（全局上限 12） |
| 接口返回 `422` | Pydantic 校验失败（字段缺失、类型/范围不合法、extra 字段） | 看响应 `detail`；画像字段城市仅支持配置范围（杭州/成都）；覆盖参数仅允许 `EngineAssumptions` 字段且必须为数值 |
| 报告一致性校验未通过 | 报告模板数字未在证据/计算图中；或证据被篡改 | 检查响应 `report.consistency.unmatched` 与 `invalid_evidence_ids`；不要手工修改证据表；用 `scripts/demo_stage3.py` 回归；若改动计算/报告逻辑，必须补证据并重跑全量测试 |
| 工作流停在 `COLLECTING` 且 `needs_user_input=true` | 必填槽位缺失或达到 5 轮追问上限 | 根据 `questions` 补充城市/品类/店型/面积/预算；系统不会猜测后计算；可重新 `workflow/start` 或更新画像 |
| 工作流停在 `LOCATING` / `CALCULATING` 并带 error | 候选点位不存在；MCP 未配置且未回退；覆盖参数非法 | 看 `error` 与后端日志 trace_id；Mock 模式检查 `mock_sites.json` 的 `site_id` 与城市/店型；覆盖参数不要传未知字段 |
| SQLite `database is locked` | 多进程同时写；未开启 WAL；测试/演示脚本未释放连接 | 确认只启动一个后端写 `data/app.db`；WAL 已默认开启；脚本使用临时库；停止占用进程后重试；必要时备份并重置（见第 3 节） |
| 报告导出无“候选点位对比” | 导出未带 `compare_project_id` | 在产品“版本与导出”页勾选附带候选对比，或 API 传 `compare_project_id=<对照项目ID>`；未传时报告会明确说明“本次导出未指定对照点位” |
| Streamlit 页面显示旧数据 | 浏览器/Streamlit session 缓存；当前项目未刷新 | 点击“刷新”或重新打开项目；前端每次请求后端 `/api/v2/...` 不直接读数据库 |
| 测试报缺少 pytest | 托管 conda 环境未安装 pytest（遵循不无确认安装约束） | 使用已有 `.probe/pytest_libs` 注入运行；获得安装许可后再 `pip install pytest` |
| 后端启动但测试报 `data/app.db` 被改动 | 测试应全部使用 `tmp_path` 临时库 | 检查是否误用默认 Settings；测试命令不要设置 `RESTAURANT_DB_URL` 指向真实库 |

---

## 3. 数据库初始化、备份、重置

### 3.1 初始化（幂等，不清空）

```bash
PYTHONPATH=src python scripts/init_db.py
```

会创建 `data/` 与全部表（当前 13 张：`projects / user_profiles / site_candidates / assumption_sets / plan_versions / evidence / tool_calls / calculation_results / audit_logs / scenarios / reports / chat_messages / agent_workflow_runs`），并输出 `journal_mode=wal`、`foreign_keys=1`。

### 3.2 备份（任何结构升级或重置前必须执行）

```bash
# Linux/macOS
cp data/app.db "data/app.db.bak-$(date +%Y%m%d-%H%M%S)"
# Windows PowerShell
Copy-Item data\app.db "data\app.db.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
# 通用 Python（推荐，跨平台）
python -c "import shutil,datetime; shutil.copy2('data/app.db', 'data/app.db.bak-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))"
```

备份文件 `data/app.db.bak-*` 不应提交到 Git 或对外分发；确认服务已停止后再复制，避免复制到写入中的不一致状态。

### 3.3 重置数据（破坏性，仅原型/演示环境使用）

> 重置会清空全部项目、版本、证据、审计与对话记录；**必须先备份并停止后端**。

```bash
# 方式 A：脚本重建表（先删表再建表）
PYTHONPATH=src python scripts/init_db.py --reset

# 方式 B：停止后端后直接删除数据库文件再初始化
python -c "from pathlib import Path; [p.unlink() for p in [Path('data/app.db'), Path('data/app.db-wal'), Path('data/app.db-shm')] if p.exists()]"
PYTHONPATH=src python scripts/init_db.py
```

恢复备份：停止后端 → 用对应 `data/app.db.bak-*` 覆盖 `data/app.db`（同时删除旧 `-wal/-shm`）→ 重新启动并访问 `/health`。

### 3.4 结构升级（原型期）

未引入 Alembic；新增表通过 SQLAlchemy `create_all()` 幂等创建（`Database.__init__` 与 `scripts/init_db.py` 都会执行）。涉及改列/删列时不要直接在生产式数据上操作：先备份，必要时 `--reset` 重建或手工 `ALTER TABLE`，并记录到变更说明。

---

## 4. 结构化日志与可观测

- 日志为 JSON 行（`logging_conf.py`），字段：`ts / level / logger / message / event` + 事件字段。
- 请求级 `trace_id`（`tr_` + 16 位十六进制）通过中间件写入 ContextVar，响应头与响应体带 `trace_id`，并关联 `audit_logs / tool_calls / calculation_results`。
- 关键事件：
  - `tool_call`：`trace_id / tool / state / project_id / status / source / provider / degraded / cost / latency_ms / error`
  - `workflow_run_completed`：`trace_id / run_id / project_id / state / version_no / tool_calls_used / duration_ms / llm_enabled / token_usage / token_usage_available / data_source / data_source_degraded / error`
  - `data_source_degraded`：`trace_id / run_id / project_id / requested_mode / active_mode / reason`
- Token 用量：当前 LLM 抽取默认关闭，日志字段 `token_usage_available=false`、`token_usage=null`（如后续接入可返回 usage 的模型调用，再填入实际值）。
- 排查时先在错误响应/日志中取 `trace_id`，再查数据库：
  ```sql
  SELECT * FROM tool_calls WHERE trace_id = 'tr_xxx';
  SELECT * FROM audit_logs WHERE trace_id = 'tr_xxx';
  ```

---

## 5. 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `RESTAURANT_DB_URL` | `sqlite:///.../data/app.db` | SQLAlchemy URL；测试用临时 SQLite |
| `RESTAURANT_LOCATION_PROVIDER` | `mock` | `mock` 或 `mcp` |
| `RESTAURANT_MCP_ENDPOINT` / `RESTAURANT_MCP_TOKEN` | 空 | 真实 MCP 适配器配置；为空且 provider=mcp 时显式降级 Mock |
| `RESTAURANT_LLM_ENABLED` | `false` | 可选 LLM 槽位抽取开关 |
| `RESTAURANT_LLM_API_KEY` / `RESTAURANT_LLM_BASE_URL` / `RESTAURANT_LLM_MODEL` | 空 / 空 / `gpt-4o-mini` | 仅启用 LLM 时需要；不得写入代码或日志 |
| `RESTAURANT_LOG_LEVEL` | `INFO` | 日志级别 |
| `RESTAURANT_API_URL` | `http://127.0.0.1:8080` | 仅 Streamlit 前端读取 |

---

## 6. 演示/评测失败时

1. 先跑 `PYTHONPATH=src python scripts/demo_stage3.py`：它使用临时 SQLite，不依赖现有数据；若失败看最后异常与 trace_id。
2. 再跑 `PYTHONPATH=src python scripts/run_eval.py`：10 个 golden case 应全部 PASS；失败项会打印具体区间/风险关键词/权重差异。
3. 最后跑全量 pytest；若只有前端相关失败，检查 `frontend/streamlit_app.py` 是否仍只调用 `/api/v2`（禁止直接访问数据库或自行计算财务数字）。
