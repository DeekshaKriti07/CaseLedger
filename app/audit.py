"""CaseLedger tamper-evident audit logging."""

import hashlib
import json
import threading
from datetime import datetime, timezone

from app import db

_lock = threading.Lock()


def _digest(prev: str, fields: list) -> str:
    """Generate SHA-256 hash for an audit entry."""

    content = prev + json.dumps(fields, separators=(",", ":"))

    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def log_event(
    action: str,
    user: str,
    evidence_id: int | None,
    details: dict
) -> None:
    """Append a new event to the audit log."""

    timestamp = datetime.now(timezone.utc).isoformat()

    details_json = json.dumps(
        details,
        sort_keys=True,
        separators=(",", ":")
    )

    fields = [
        timestamp,
        action,
        user,
        evidence_id,
        details_json
    ]

    with _lock:
        with db.get_conn() as conn:

            last = conn.execute(
                "SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1"
            ).fetchone()

            previous_hash = (
                last["entry_hash"] if last else "GENESIS"
            )

            entry_hash = _digest(previous_hash, fields)

            conn.execute(
                """
                INSERT INTO audit_log
                (ts, action, user, evidence_id, details_json,
                 prev_hash, entry_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    action,
                    user,
                    evidence_id,
                    details_json,
                    previous_hash,
                    entry_hash
                )
            )


def verify_chain() -> dict:
    """Verify every entry in the audit hash chain."""

    previous_hash = "GENESIS"

    with _lock:
        with db.get_conn() as conn:

            rows = conn.execute(
                "SELECT * FROM audit_log ORDER BY id"
            ).fetchall()

            for row in rows:

                fields = [
                    row["ts"],
                    row["action"],
                    row["user"],
                    row["evidence_id"],
                    row["details_json"]
                ]

                expected_hash = _digest(previous_hash, fields)

                if (
                    row["prev_hash"] != previous_hash
                    or row["entry_hash"] != expected_hash
                ):
                    return {
                        "valid": False,
                        "broken_at": row["id"]
                    }

                previous_hash = row["entry_hash"]

    return {
        "valid": True,
        "broken_at": None
    }