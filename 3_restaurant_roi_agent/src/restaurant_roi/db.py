from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from restaurant_roi.config import get_settings
from restaurant_roi.models import Base


def _sqlite_path_from_url(url: str) -> str | None:
    """从 sqlite URL 中解析文件路径；内存库返回 None。"""

    if not url.startswith("sqlite"):
        return None
    if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
        return None
    raw = url.split("?", 1)[0]
    path = raw[len("sqlite:///") :] if raw.startswith("sqlite:///") else raw
    return path or None


def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # pragma: no cover - 驱动回调
    """每个 SQLite 连接启用外键、WAL 与忙等待。"""

    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


class Database:
    """SQLAlchemy 2.x + SQLite 轻量封装。

    - 文件型 SQLite 自动创建父目录（默认 `<项目根>/data/app.db`）；
    - 连接级 PRAGMA：`foreign_keys=ON`、`journal_mode=WAL`、`synchronous=NORMAL`、`busy_timeout=5000`；
    - 构造时 `create_all()` 幂等建表（启动即建表）；结构升级见 docs/PHASE1_FOUNDATION.md「迁移说明」。
    """

    def __init__(self, url: str, *, create_tables: bool = True) -> None:
        self.url = url
        path = _sqlite_path_from_url(url)
        if path:
            from pathlib import Path

            Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        kwargs: dict = {"future": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            event.listen(self.engine, "connect", _set_sqlite_pragmas)
        self.SessionLocal = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False, class_=Session
        )
        if create_tables:
            self.create_all()

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    def drop_all(self) -> None:
        Base.metadata.drop_all(self.engine)

    def table_names(self) -> list[str]:
        return sorted(inspect(self.engine).get_table_names())

    def pragma(self, name: str) -> str | int | None:
        with self.engine.connect() as conn:
            return conn.exec_driver_sql(f"PRAGMA {name}").scalar()

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()


def init_db(url: str | None = None, *, reset: bool = False) -> Database:
    """初始化数据库：创建 data 目录、建齐所有表；`reset=True` 时先删表再重建（原型期迁移）。"""

    db = Database(url or get_settings().db_url)
    if reset:
        db.drop_all()
        db.create_all()
    return db
