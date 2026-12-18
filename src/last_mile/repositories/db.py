"""Database engine, session management, and schema initialization helpers."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry

from last_mile.repositories.models import Base


def _enable_sqlite_foreign_keys(
    dbapi_connection: DBAPIConnection,
    connection_record: ConnectionPoolEntry,
) -> None:
    """Ensure SQLite enforces foreign key constraints on every new connection."""
    del connection_record
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


def create_db_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite or PostgreSQL."""
    is_sqlite = database_url.startswith("sqlite")
    connect_args: dict[str, bool] = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        database_url,
        echo=echo,
        future=True,
        connect_args=connect_args,
    )
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy 2.0 sessionmaker bound to the given engine."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create all schema tables directly (useful for in-memory or ephemeral test DBs)."""
    Base.metadata.create_all(bind=engine)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Yield a transactional database session that rolls back on error."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def managed_session(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Context manager wrapper around ``session_scope`` for scripts and jobs."""
    yield from session_scope(factory)
