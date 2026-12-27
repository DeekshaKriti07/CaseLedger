"""CaseLedger trust layer."""
import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.getenv("CASELEDGER_DB", "caseledger.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT UNIQUE, role TEXT);
CREATE TABLE IF NOT EXISTS evidence (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, filename TEXT,
  doc_type TEXT, path TEXT, sha256 TEXT, holder TEXT, uploaded_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, action TEXT, user TEXT,
  evidence_id INTEGER, details_json TEXT, prev_hash TEXT, entry_hash TEXT);
CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY AUTOINCREMENT, evidence_id INTEGER,
  location TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY AUTOINCREMENT, evidence_id INTEGER, from_user TEXT,
  to_user TEXT, reason TEXT, status TEXT, created_at TEXT, resolved_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY AUTOINCREMENT, evidence_id INTEGER, subject TEXT,
  type TEXT, value TEXT, norm_value TEXT, excerpt TEXT);
CREATE TABLE IF NOT EXISTS flags (id INTEGER PRIMARY KEY AUTOINCREMENT, fact_a INTEGER, fact_b INTEGER,
  reason TEXT, decision TEXT, decided_by TEXT);
INSERT OR IGNORE INTO users (name, role) VALUES
  ('meera', 'investigator'), ('ravi', 'custodian'), ('anu', 'auditor');
"""


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)
