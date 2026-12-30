
"""CaseLedger database connection and schema."""

import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

DB_PATH = os.getenv("CASELEDGER_DB", "caseledger.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT,
    filename TEXT,
    doc_type TEXT,
    path TEXT,
    sha256 TEXT,
    holder TEXT,
    uploaded_by TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    action TEXT NOT NULL,
    user TEXT NOT NULL,
    evidence_id INTEGER,
    details_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_id INTEGER NOT NULL,
    location TEXT,
    text TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_id INTEGER NOT NULL,
    from_user TEXT NOT NULL,
    to_user TEXT NOT NULL,
    reason TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TEXT,
    resolved_at TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_id INTEGER NOT NULL,
    subject TEXT,
    type TEXT,
    value TEXT,
    norm_value TEXT,
    excerpt TEXT
);

CREATE TABLE IF NOT EXISTS flags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fact_a INTEGER,
    fact_b INTEGER,
    reason TEXT,
    severity TEXT,
    source TEXT,
    decision TEXT,
    decided_by TEXT
);

INSERT OR IGNORE INTO users (name, role) VALUES
    ('meera', 'investigator'),
    ('ravi', 'custodian'),
    ('anu', 'auditor');
"""


@contextmanager
def get_conn():
    """Open a database connection and manage its transaction."""

    if DB_PATH != ":memory:":
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Create tables and apply compatible schema updates."""

    with get_conn() as conn:
        conn.executescript(SCHEMA)

        # Add optional columns to existing databases.
        flag_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(flags)")
        }

        if "severity" not in flag_columns:
            conn.execute("ALTER TABLE flags ADD COLUMN severity TEXT")

        if "source" not in flag_columns:
            conn.execute("ALTER TABLE flags ADD COLUMN source TEXT")
