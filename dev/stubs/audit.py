"""Stand-in for Person 3's app/audit.py. Development only."""
import hashlib
import json
import threading
from datetime import datetime, timezone

from dev.stubs import db

_lock = threading.Lock()


def _digest(prev: str, fields: list) -> str:
    return hashlib.sha256((prev + json.dumps(fields, separators=(",", ":"))).encode()).hexdigest()


def log_event(action: str, user: str, evidence_id: int | None, details: dict) -> None:
    fields = [datetime.now(timezone.utc).isoformat(), action, user, evidence_id,
              json.dumps(details, sort_keys=True)]
    with _lock, db.get_conn() as conn:
        last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["entry_hash"] if last else "GENESIS"
        conn.execute(
            "INSERT INTO audit_log (ts, action, user, evidence_id, details_json, prev_hash, entry_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*fields, prev, _digest(prev, fields)),
        )


def verify_chain() -> dict:
    prev = "GENESIS"
    with db.get_conn() as conn:
        for row in conn.execute("SELECT * FROM audit_log ORDER BY id"):
            fields = [row[k] for k in ("ts", "action", "user", "evidence_id", "details_json")]
            if row["prev_hash"] != prev or row["entry_hash"] != _digest(prev, fields):
                return {"valid": False, "broken_at": row["id"]}
            prev = row["entry_hash"]
    return {"valid": True, "broken_at": None}
