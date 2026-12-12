"""SQLAlchemy initialization shared by the API, worker and migrations."""

from collections.abc import Iterator
import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def database_url() -> str:
    default_path = Path(__file__).resolve().parents[1] / "policylens.sqlite3"
    return os.getenv("POLICYLENS_DATABASE_URL") or os.getenv("DATABASE_URL") or f"sqlite:///{default_path}"


def build_engine(url: str):
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _record) -> None:
            connection.isolation_level = None
            connection.execute("PRAGMA foreign_keys=ON")

        @event.listens_for(engine, "begin")
        def begin_sqlite_transaction(connection) -> None:
            connection.exec_driver_sql("BEGIN")

    return engine


engine = build_engine(database_url())
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
