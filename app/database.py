"""Database setup and request-scoped sessions."""

from collections.abc import Generator

from fastapi import Request
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    if database_url in {"sqlite://", "sqlite:///:memory:"}:
        return create_engine(database_url, connect_args=connect_args, poolclass=StaticPool)
    return create_engine(database_url, connect_args=connect_args)


def upgrade_resume_slot_counter(engine: Engine) -> None:
    """Add the version counter to existing SQLite databases and seed it from history."""
    if engine.dialect.name != "sqlite" or not inspect(engine).has_table("resume_slots"):
        return
    columns = {column["name"] for column in inspect(engine).get_columns("resume_slots")}
    if "version_counter" in columns:
        return
    with engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE resume_slots ADD COLUMN version_counter INTEGER NOT NULL DEFAULT 0")
        )
        if inspect(connection).has_table("resume_versions"):
            connection.execute(text("""
                UPDATE resume_slots
                SET version_counter = COALESCE(
                    (SELECT MAX(version_number) FROM resume_versions
                     WHERE resume_versions.slot_id = resume_slots.id), 0
                )
            """))


def get_session(request: Request) -> Generator[Session, None, None]:
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    with session_factory() as session:
        yield session

