"""Custody handover: the holder changes only when the receiver acknowledges."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import audit, db, vault

router = APIRouter(prefix="/api/transfers")


class Request(BaseModel):
    evidence_id: int
    to_user: str
    reason: str = Field(min_length=3, max_length=300)


class Decision(BaseModel):
    accept: bool
    note: str = Field("", max_length=300)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("")
def listing(user: dict = Depends(vault.current_user)) -> list[dict]:
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t.*, e.filename FROM transfers t JOIN evidence e ON e.id = t.evidence_id ORDER BY t.id DESC")]


@router.post("", status_code=201)
def request(body: Request, user: dict = Depends(vault.require_role("investigator", "custodian"))):
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        item = conn.execute("SELECT holder FROM evidence WHERE id = ?", (body.evidence_id,)).fetchone()
        if not item or item["holder"] != user["name"]:
            raise HTTPException(403, "Only the current holder can transfer this file")
        target = conn.execute("SELECT role FROM users WHERE name = ?", (body.to_user,)).fetchone()
        if not target or target["role"] == "auditor" or body.to_user == user["name"]:
            raise HTTPException(400, "Choose another investigator or custodian")
        if conn.execute("SELECT 1 FROM transfers WHERE evidence_id = ? AND status = 'PENDING'",
                        (body.evidence_id,)).fetchone():
            raise HTTPException(409, "A transfer is already pending")
        conn.execute(
            "INSERT INTO transfers (evidence_id, from_user, to_user, reason, status, created_at)"
            " VALUES (?, ?, ?, ?, 'PENDING', ?)",
            (body.evidence_id, user["name"], body.to_user, body.reason, now()))
    audit.log_event("TRANSFER_REQUESTED", user["name"], body.evidence_id, {"to": body.to_user})
    return {"ok": True}


@router.post("/{transfer_id}")
def resolve(transfer_id: int, body: Decision, user: dict = Depends(vault.current_user)):
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM transfers WHERE id = ? AND status = 'PENDING'", (transfer_id,)).fetchone()
    if not row or row["to_user"] != user["name"]:
        raise HTTPException(403, "Only the receiver can respond to a pending transfer")
    if body.accept and vault.verify_evidence(row["evidence_id"], user["name"])["status"] != "MATCH":
        raise HTTPException(409, "Integrity check failed, so custody cannot be accepted")
    if not body.accept and not body.note.strip():
        raise HTTPException(400, "Give a reason for rejecting")
    status = "ACKNOWLEDGED" if body.accept else "REJECTED"
    with db.get_conn() as conn:
        changed = conn.execute(
            "UPDATE transfers SET status = ?, resolved_at = ?, note = ? WHERE id = ? AND status = 'PENDING'",
            (status, now(), body.note, transfer_id)).rowcount
        if changed and body.accept:
            conn.execute("UPDATE evidence SET holder = ? WHERE id = ?", (user["name"], row["evidence_id"]))
    if changed:
        audit.log_event(f"TRANSFER_{status}", user["name"], row["evidence_id"], {"note": body.note})
    return {"status": status}
