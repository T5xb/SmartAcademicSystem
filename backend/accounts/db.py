"""
The accounts tables. They live in the same Supabase Postgres database as the
document index (SUPABASE_DB_URL); ACCOUNTS_DB_URL overrides that, which the
tests use to run on a throwaway SQLite database.

The SQL is kept to what both databases understand: text columns, JSON stored
as text, ISO-8601 UTC timestamps (which sort correctly as strings).
"""

import functools
import logging
import os
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

TABLES = (
    "sas_users", "sas_sessions", "sas_chats", "sas_profiles", "sas_meta",
    "sas_tickets", "sas_ticket_messages",
)

_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS sas_users (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        role TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 1,
        must_change_password INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        advisor_id TEXT,
        gender TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sas_sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sas_chats (
        user_id TEXT NOT NULL,
        id TEXT NOT NULL,
        data TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sas_profiles (
        user_id TEXT PRIMARY KEY,
        data TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sas_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    # Advising tickets (backend/accounts/tickets.py). `number` is the short
    # number people quote (TK-4001); status is new, in_progress or closed.
    """
    CREATE TABLE IF NOT EXISTS sas_tickets (
        id TEXT PRIMARY KEY,
        number INTEGER NOT NULL UNIQUE,
        student_id TEXT NOT NULL,
        full_name TEXT NOT NULL,
        university_id TEXT NOT NULL,
        title TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        closed_at TEXT,
        closed_by TEXT,
        last_staff_reply_at TEXT,
        student_seen_at TEXT,
        advisor_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sas_ticket_messages (
        id TEXT PRIMARY KEY,
        ticket_id TEXT NOT NULL,
        sender_id TEXT NOT NULL,
        sender_role TEXT NOT NULL,
        sender_name TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS sas_tickets_student ON sas_tickets (student_id)",
    "CREATE INDEX IF NOT EXISTS sas_ticket_messages_ticket ON sas_ticket_messages (ticket_id, created_at)",
]

# Columns added after the first release: (table, column, type). A database
# made before them gets them through ALTER TABLE (see _add_missing_columns).
# advisor_id: a student's academic advisor, and the advisor a ticket is
# assigned to (NULL = the shared pool every advisor sees).
_ADDED_COLUMNS = [
    ("sas_users", "advisor_id", "TEXT"),
    # "male" or "female" (NULL = not given). Students are advised by an
    # advisor of the same gender, as the college separates them.
    ("sas_users", "gender", "TEXT"),
    ("sas_tickets", "advisor_id", "TEXT"),
]

# Indexes on added columns, created after the columns exist.
_LATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS sas_users_advisor ON sas_users (advisor_id)",
    "CREATE INDEX IF NOT EXISTS sas_tickets_advisor ON sas_tickets (advisor_id)",
]

logger = logging.getLogger("gp2-accounts")

_engine: Engine | None = None
_lock = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _database_url() -> str:
    url = os.getenv("ACCOUNTS_DB_URL", "").strip()
    if url:
        return url
    # Imported here: backend.chatbot.vector_store pulls in the whole retrieval stack.
    from backend.chatbot.vector_store import sqlalchemy_urls

    return sqlalchemy_urls()[0]


def _create_engine(url: str) -> Engine:
    if url in ("sqlite://", "sqlite:///:memory:"):
        # One shared connection, so an in-memory database outlives a request.
        return create_engine(
            url, connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    if url.startswith("sqlite"):
        return create_engine(url)
    # Small pool: the Supabase session pooler caps connections per project,
    # and the index uses some of them too.
    # No pre-ping: the database is far away, and a ping before every query
    # tripled its time. A connection the pooler dropped is retried instead
    # (retry_once), and idle ones are replaced after four minutes.
    return create_engine(url, pool_size=3, max_overflow=2, pool_recycle=240)


def init_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        for statement in _SCHEMA:
            conn.execute(text(statement))
        _add_missing_columns(conn)
        for statement in _LATE_INDEXES:
            conn.execute(text(statement))
        if engine.dialect.name == "postgresql":
            # Supabase exposes every table in `public` through its REST API.
            # Row-level security with no policy shuts that door; this server
            # connects as the table owner, which RLS does not restrict.
            for table in TABLES:
                conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))


def _add_missing_columns(conn) -> None:
    inspector = inspect(conn)
    for table, column, kind in _ADDED_COLUMNS:
        existing = {c["name"] for c in inspector.get_columns(table)}
        if column not in existing:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {kind}"))


def _init_with_retry(engine: Engine, attempts: int = 4) -> None:
    # The Supabase pooler now and then drops a new connection (seen right
    # after a restart, while the old process's connections are still closing).
    for attempt in range(1, attempts + 1):
        try:
            init_schema(engine)
            return
        except OperationalError:
            if attempt == attempts:
                raise
            logger.warning("Accounts database not reachable (try %d of %d)", attempt, attempts)
            time.sleep(2 * attempt)


def get_engine() -> Engine:
    """The accounts database, created (with its tables) on first use."""
    global _engine
    if _engine is None:
        with _lock:
            if _engine is None:
                engine = _create_engine(_database_url())
                _init_with_retry(engine)
                _engine = engine
    return _engine


def retry_once(fn):
    """Run again once when the connection was lost (the pooler closes idle
    ones). Only for a function that is one transaction, so nothing is half done."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except OperationalError:
            return fn(*args, **kwargs)

    return wrapper


@retry_once
def fetch_all(query: str, params: dict | None = None) -> list:
    # Autocommit: a read needs no transaction, which saves two round trips
    # (BEGIN and ROLLBACK) to a database on another continent.
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        return conn.execute(text(query), params or {}).all()


def fetch_one(query: str, params: dict | None = None):
    rows = fetch_all(query, params)
    return rows[0] if rows else None


def reset_engine() -> None:
    """Forget the engine, so the next call reconnects (used by the tests)."""
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
