"""Stand-in for Person 3's app/integrity.py. Development only."""
from pathlib import Path

from dev.stubs import audit, db


def integrity_gate(ids: list[int]) -> tuple[list[int], dict[int, str]]:
    from app.vault import sha256_file

    ok, blocked = [], {}
    for evidence_id in ids:
        with db.get_conn() as conn:
            row = conn.execute("SELECT path, sha256 FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if row and Path(row["path"]).is_file() and sha256_file(row["path"]) == row["sha256"]:
            ok.append(evidence_id)
        else:
            blocked[evidence_id] = "hash mismatch or file missing"
            audit.log_event("INTEGRITY_FAILED", "system", evidence_id, {"source": "integrity_gate"})
    return ok, blocked
