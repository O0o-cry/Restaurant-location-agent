# 数据库手动安装与初始化教程（SQLite / 可选 PostgreSQL）

本项目默认使用 **SQLite 文件数据库**（`data/app.db`），Python 标准库自带 `sqlite3`，无需安装数据库服务。若当前环境 `python -c "import sqlite3"` 失败，或需要使用 PostgreSQL，请按本文手动处理。**任何系统级安装前请先获得确认，不要无确认使用 sudo/管理员权限。**

---

## 1. 先做环境探测

```bash
python --version
python -c "import sqlite3; print('sqlite', sqlite3.sqlite_version)"
python -c "import sqlalchemy; print('sqlalchemy', sqlalchemy.__version__)"
# 检查 data 目录写权限
python -c "from pathlib import Path; p=Path('data'); p.mkdir(exist_ok=True); f=p/'write_test.tmp'; f.write_text('ok',encoding='utf-8'); print('data writable:', f.read_text(encoding='utf-8')); f.unlink()"
```

正常输出 `sqlite 3.x`、`sqlalchemy 2.x` 与 `data writable: ok` 即可直接使用默认 SQLite。

---

## 2. SQLite

### 2.1 Windows（推荐用 Python 自带 sqlite3）

1. 若 `import sqlite3` 失败，说明当前 Python 是精简/损坏发行版：重新运行官方 Python 安装包，选择 **Modify / Repair**，确保勾选 `tcl/tk and IDLE` 与标准库（sqlite3 属于标准库）。
2. 或在本项目受管 conda 环境中安装 sqlite（需先获得安装确认，不修改系统目录）：
   ```powershell
   conda install sqlite
   ```
3. 也可从 SQLite 官网下载预编译命令行工具（`sqlite-tools-win-x64-*.zip`），解压后将 `sqlite3.exe` 所在目录加入用户级 PATH（无需管理员权限）。
4. 验证：
   ```powershell
   python -c "import sqlite3; print(sqlite3.sqlite_version)"
   ```

### 2.2 macOS / Linux

- macOS 自带 `sqlite3`；Python 一般自带 sqlite3 模块。
- Debian/Ubuntu 如缺失，需要管理员权限安装（先获得确认）：
  ```bash
  sudo apt-get update && sudo apt-get install -y sqlite3 libsqlite3-dev
  ```
- 或使用 conda 用户级安装（无需 sudo）：
  ```bash
  conda install sqlite
  ```
- 验证：`sqlite3 --version` 与 `python -c "import sqlite3; print(sqlite3.sqlite_version)"`。

### 2.3 初始化本项目数据库

```bash
cd 3_restaurant_roi_agent
PYTHONPATH=src python scripts/init_db.py
```

预期输出包含：
```text
tables (13): agent_workflow_runs, assumption_sets, audit_logs, calculation_results, chat_messages,
evidence, plan_versions, projects, reports, scenarios, site_candidates, tool_calls, user_profiles
journal_mode: wal  foreign_keys: 1
```

如需重置（会清空全部数据，**先备份**，见 `RUNBOOK.md` 第 3 节）：
```bash
PYTHONPATH=src python scripts/init_db.py --reset
```

### 2.4 SQLite 常见问题

- `database is locked`：确认没有多个后端进程同时写同一个 `data/app.db`；WAL 与外键已由 `Database` 自动启用；停止占用进程后重试。
- 文件权限不足：把项目放在当前用户可写目录；`data/` 需可写。
- 迁移：原型期未使用 Alembic；新增表由 `create_all()` 幂等创建。任何结构升级/重置前先备份 `data/app.db`。

---

## 3. 可选：PostgreSQL（非默认，需手动安装）

> 当前项目与自动化测试以 SQLite 验证；PostgreSQL 为可选扩展。不要在未确认的情况下安装系统服务。

### 3.1 安装数据库服务

- **Windows**：从 PostgreSQL 官网下载安装包，安装时记住端口（默认 5432）、超级用户 `postgres` 密码；或将 `bin` 目录加入用户级 PATH。
- **macOS**：可用 Homebrew（需用户确认）：`brew install postgresql@16 && brew services start postgresql@16`；或使用 Postgres.app。
- **Ubuntu/Debian**（需确认）：`sudo apt-get install -y postgresql postgresql-contrib`，然后 `sudo systemctl start postgresql`。

### 3.2 创建数据库与用户

```sql
-- 以 postgres 超级用户登录后执行
CREATE USER restaurant_roi WITH PASSWORD 'change-me';
CREATE DATABASE restaurant_roi OWNER restaurant_roi;
GRANT ALL PRIVILEGES ON DATABASE restaurant_roi TO restaurant_roi;
```

### 3.3 安装 Python 驱动并配置

```bash
pip install "psycopg[binary]"
# 设置连接串（不要把密码提交到代码或日志）
export RESTAURANT_DB_URL="postgresql+psycopg://restaurant_roi:change-me@127.0.0.1:5432/restaurant_roi"
# Windows PowerShell: $env:RESTAURANT_DB_URL="postgresql+psycopg://..."
PYTHONPATH=src python scripts/init_db.py
```

说明：
- SQLAlchemy URL 使用 `postgresql+psycopg://`（psycopg 3）；如使用 psycopg2 则改为 `postgresql+psycopg2://`。
- `scripts/init_db.py` 的 PRAGMA 输出仅针对 SQLite；PostgreSQL 下会跳过 PRAGMA，建表由 SQLAlchemy 完成。
- 本项目的 `JSON` 字段在 SQLite/PostgreSQL 均可使用；如切 PostgreSQL 后遇到序列化或连接问题，优先回退 SQLite 并保留 `data/app.db`。

---

## 4. 不安装数据库时的兜底

- 若 `sqlite3` 无法恢复且暂不能安装 PostgreSQL：先停止开发，保留现有代码与数据；不要用其他文件格式伪装数据库。
- 可把 `RESTAURANT_DB_URL` 指向一个已有可写 SQLite 文件（例如临时目录）继续验证核心计算；但正式演示前应修复 Python 标准库环境。
