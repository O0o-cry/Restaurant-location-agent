"""初始化 SQLite 数据库（默认 data/app.db）：建目录、建表、输出 WAL/外键状态。

用法：
    python scripts/init_db.py                   # 幂等建表
    python scripts/init_db.py --reset           # 原型期重建（先删表再建表，会清空数据）
    python scripts/init_db.py --url sqlite:///D:/tmp/demo.db
"""

from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from restaurant_roi.config import get_settings  # noqa: E402
from restaurant_roi.db import _sqlite_path_from_url, init_db  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="初始化餐饮加盟投资测算 Agent 的 SQLite 数据库")
    parser.add_argument("--url", default=None, help="SQLAlchemy URL；默认使用 RESTAURANT_DB_URL 或 data/app.db")
    parser.add_argument("--reset", action="store_true", help="原型期迁移：先删表再重建（会清空全部数据）")
    args = parser.parse_args()

    url = args.url or get_settings().db_url
    db = init_db(url, reset=args.reset)
    path = _sqlite_path_from_url(url)
    tables = db.table_names()
    print(f"db_url: {url}")
    if path:
        print(f"db_file: {pathlib.Path(path).expanduser().resolve()}")
    print(f"reset: {bool(args.reset)}")
    print(f"tables ({len(tables)}): {', '.join(tables)}")
    print(f"journal_mode: {db.pragma('journal_mode')}  foreign_keys: {db.pragma('foreign_keys')}")
    db.dispose()


if __name__ == "__main__":
    main()
