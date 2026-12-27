"""Shared database connection helper.

Every script should use ``from db import connect`` (or ``from db import
connect, DB_PATH``) instead of calling ``sqlite3.connect`` directly.
This ensures WAL mode and a busy_timeout are always set, which allows
concurrent readers and queued writers.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "ichneumonidae.db"


def connect(db_path=None, timeout=60, busy_timeout_ms=30_000, row_factory=None):
    """Return a connection with WAL mode, busy_timeout, and foreign keys enabled.

    Parameters
    ----------
    db_path : str or Path, optional
        Override the default database path.
    timeout : int
        ``sqlite3.connect`` *timeout* parameter (seconds).
    busy_timeout_ms : int
        PRAGMA busy_timeout value (milliseconds).  The default 30 000 ms
        lets a second writer wait up to 30 s for the first to commit.
    row_factory : callable, optional
        E.g. ``sqlite3.Row``.
    """
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=timeout)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={busy_timeout_ms}")
    conn.execute("PRAGMA foreign_keys=ON")
    if row_factory is not None:
        conn.row_factory = row_factory
    return conn
