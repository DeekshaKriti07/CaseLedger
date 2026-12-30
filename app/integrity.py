"""CaseLedger evidence integrity gate."""

from app import db, audit
from app.vault import integrity_problem


def integrity_gate(
    ids: list[int]
) -> tuple[list[int], dict[int, str]]:
    """Allow only evidence that passes all integrity checks."""

    allowed = []
    blocked = {}

    for evidence_id in ids:

        with db.get_conn() as conn:
            row = conn.execute(
                """
                SELECT id, path, sha256
                FROM evidence
                WHERE id = ?
                """,
                (evidence_id,)
            ).fetchone()

        if row is None:
            reason = "evidence record not found"

        else:
            reason = integrity_problem(dict(row))

        if reason is None:
            allowed.append(evidence_id)

        else:
            blocked[evidence_id] = reason

            audit.log_event(
                "INTEGRITY_FAILED",
                "system",
                evidence_id,
                {"reason": reason}
            )

    return allowed, blocked