"""SQLAlchemy 2.x engine and session management (SQLite WAL + FK enforcement)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from .models import Base


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine configured cleanly for SQLite or other RDBMS."""
    url = make_url(database_url)
    connect_args: dict[str, Any] = {}
    is_sqlite = url.drivername.startswith("sqlite")

    if is_sqlite:
        connect_args["check_same_thread"] = False
        if url.database and url.database != ":memory:":
            db_path = Path(url.database)
            db_path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        database_url,
        connect_args=connect_args,
        future=True,
    )

    if is_sqlite:
        is_memory = (url.database in {None, "", ":memory:"})

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a thread-safe sessionmaker bound to engine."""
    return sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )


def init_db(engine: Engine) -> None:
    """Non-destructively create missing tables without overwriting existing data."""
    Base.metadata.create_all(bind=engine)


def get_db_session(
    session_factory: sessionmaker[Session],
) -> Generator[Session, None, None]:
    """Yield a database session and close it reliably after request completion."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
