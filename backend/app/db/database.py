"""SQLAlchemy SQLite engine configuration, PRAGMA safeguards, and session helpers."""

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """Declarative base class for NeuroRoute SQLite ORM models."""


def _is_memory_sqlite(database_url: str) -> bool:
    return database_url in {"sqlite://", "sqlite:///:memory:"} or ":memory:" in database_url


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    if not database_url.startswith("sqlite:///") or _is_memory_sqlite(database_url):
        return
    raw_path = database_url.removeprefix("sqlite:///")
    db_path = Path(raw_path)
    if db_path.parent and str(db_path.parent) not in {".", ""}:
        db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str) -> Engine:
    """Create a SQLite-safe SQLAlchemy Engine with WAL and busy_timeout safeguards."""
    _ensure_sqlite_parent_dir(database_url)
    is_memory = _is_memory_sqlite(database_url)

    kwargs: dict[str, Any] = {"future": True}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
        if is_memory:
            kwargs["poolclass"] = StaticPool

    engine = create_engine(database_url, **kwargs)

    if database_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured SQLAlchemy Session factory bound to the given engine."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(engine: Engine, *, include_benchmark_tables: bool = True) -> None:
    """Create project tables idempotently, optionally isolating benchmark tables."""
    from app.db import models  # noqa: F401  # Ensure ORM models register on Base.metadata

    tables = list(Base.metadata.sorted_tables)
    if not include_benchmark_tables:
        tables = [
            table
            for table in tables
            if table.name not in {"benchmark_sessions", "benchmark_results"}
        ]
    Base.metadata.create_all(bind=engine, tables=tables)
    if engine.dialect.name == "sqlite":
        with engine.begin() as connection:
            table_names = {
                row[0]
                for row in connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "inference_feedback" in table_names:
                connection.exec_driver_sql(
                    """
                    DELETE FROM inference_feedback
                    WHERE rowid NOT IN (
                        SELECT MIN(rowid)
                        FROM inference_feedback
                        GROUP BY run_id
                    )
                    """
                )
                connection.exec_driver_sql(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_inference_feedback_run_id
                    ON inference_feedback(run_id)
                    """
                )
            if "component_executions" in table_names:
                columns = {
                    row[1]
                    for row in connection.exec_driver_sql(
                        "PRAGMA table_info(component_executions)"
                    ).fetchall()
                }
                if "http_attempts" not in columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE component_executions ADD COLUMN http_attempts INTEGER NOT NULL DEFAULT 1"
                    )
            if "routing_feedback_stats" in table_names:
                connection.exec_driver_sql(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_routing_feedback_capability_component
                    ON routing_feedback_stats(capability_key, component_id)
                    """
                )
            if "benchmark_sessions" in table_names:
                benchmark_session_columns = {
                    row[1]
                    for row in connection.exec_driver_sql(
                        "PRAGMA table_info(benchmark_sessions)"
                    ).fetchall()
                }
                if "elapsed_execution_ms" not in benchmark_session_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE benchmark_sessions ADD COLUMN elapsed_execution_ms FLOAT NOT NULL DEFAULT 0"
                    )
                if "current_case_id" not in benchmark_session_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE benchmark_sessions ADD COLUMN current_case_id VARCHAR(64)"
                    )
                if "current_pipeline" not in benchmark_session_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE benchmark_sessions ADD COLUMN current_pipeline VARCHAR(32)"
                    )
                if "reserved_model_calls" not in benchmark_session_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE benchmark_sessions ADD COLUMN reserved_model_calls INTEGER NOT NULL DEFAULT 0"
                    )
            if "benchmark_results" in table_names:
                benchmark_result_columns = {
                    row[1]
                    for row in connection.exec_driver_sql(
                        "PRAGMA table_info(benchmark_results)"
                    ).fetchall()
                }
                if "budget_model_calls" not in benchmark_result_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE benchmark_results ADD COLUMN budget_model_calls INTEGER NOT NULL DEFAULT 0"
                    )
                for column_name in (
                    "input_tokens",
                    "output_tokens",
                    "thinking_tokens",
                    "escalations",
                ):
                    if column_name not in benchmark_result_columns:
                        connection.exec_driver_sql(
                            f"ALTER TABLE benchmark_results ADD COLUMN {column_name} INTEGER"
                        )


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Provide a transactional SQLAlchemy session scope with automatic rollback."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
