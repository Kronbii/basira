"""SQLAlchemy engine/session plumbing (sync, SQLite-friendly)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Naive UTC timestamp — stored consistently in SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.DATABASE_URL
        connect_args = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
            db_path = url.removeprefix("sqlite:///")
            if db_path and db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False
        )
    return _session_factory


def get_db() -> Iterator[Session]:
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()


def _add_missing_columns(engine: Engine) -> None:
    """Add columns the mappers declare but an existing table lacks.

    There is no migration tool yet, and `create_all` never alters existing tables — so a
    dev SQLite database seeded before a new column existed would raise on every query.
    This walks the declared metadata and issues `ALTER TABLE ... ADD COLUMN` for the
    difference. SQLite only, additive only: nothing is dropped, renamed or retyped.
    """
    from sqlalchemy import inspect, text
    from sqlalchemy.schema import CreateColumn

    if not engine.url.get_backend_name().startswith("sqlite"):
        return
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            present = {col["name"] for col in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present or column.primary_key:
                    continue
                ddl = CreateColumn(column).compile(engine).string
                # A NOT NULL add needs a default SQLite can apply to existing rows.
                if not column.nullable and column.server_default is None:
                    if column.default is not None and not callable(column.default.arg):
                        literal = column.default.arg
                        rendered = (
                            f"'{literal}'" if isinstance(literal, str) else str(int(literal))
                        )
                        ddl = f"{ddl} DEFAULT {rendered}"
                    else:
                        ddl = ddl.replace(" NOT NULL", "")
                connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {ddl}"))


def init_db() -> None:
    """Create tables and the DATA_DIR layout. Safe to call repeatedly."""
    from app import models  # noqa: F401  (register all mappers)
    from app.services import storage

    storage.ensure_dirs()
    engine = get_engine()
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)
