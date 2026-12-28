"""Everyday investigator tools that need no AI: read, verify all, and a case timeline."""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import audit, db, extract, integrity, rag, vault

router = APIRouter(prefix="/api")
STAMP = re.compile(r"^\[?(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})\]?\s+(.+)$")
reader = vault.require_role("investigator", "custodian")


def all_ids() -> list[int]:
    with db.get_conn() as conn:
        return [r["id"] for r in conn.execute("SELECT id FROM evidence ORDER BY id")]


@router.get("/evidence/{evidence_id}/content")
def content(evidence_id: int, user: dict = Depends(reader)):
    try:
        item = vault.get_evidence(evidence_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    reason = vault.integrity_problem(item)
    if reason:
        raise HTTPException(409, f"Not shown. Integrity check failed: {reason}")
    audit.log_event("EVIDENCE_VIEWED", user["name"], evidence_id, {})
    blocks = extract.read_blocks(Path(item["path"]))
    return {"filename": item["filename"], "text": "\n".join(b.text for b in blocks)}


@router.post("/verify-all")
def verify_all(user: dict = Depends(vault.current_user)):
    results = [(i, vault.verify_evidence(i, user["name"])["status"]) for i in all_ids()]
    return {"checked": len(results), "failed": [i for i, status in results if status != "MATCH"]}


@router.get("/timeline")
def timeline(user: dict = Depends(reader)):
    trusted, blocked = integrity.integrity_gate(all_ids())
    events = []
    for evidence_id in trusted:
        item = vault.get_evidence(evidence_id)
        for block in extract.read_blocks(Path(item["path"])):
            if match := STAMP.match(block.text.strip()):
                date, time, text = match.groups()
                events.append({"date": date, "time": time, "text": text,
                               "source": f"{item['filename']}, {block.location}"})
    events.sort(key=lambda e: (e["date"], e["time"]))
    return {"events": events, "excluded": len(blocked)}


class Removal(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.get("/evidence/{evidence_id}/download")
def download(evidence_id: int, user: dict = Depends(reader)):
    try:
        item = vault.get_evidence(evidence_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    if vault.integrity_problem(item):
        raise HTTPException(409, "Integrity check failed, so the file is not released")
    audit.log_event("EVIDENCE_DOWNLOADED", user["name"], evidence_id, {})
    return FileResponse(item["path"], filename=item["filename"])


@router.post("/evidence/{evidence_id}/delete")
def delete(evidence_id: int, body: Removal, user: dict = Depends(vault.require_role("investigator"))):
    """Remove the file and everything derived from it. The audit history is never removed."""
    reason = body.reason.strip()
    if len(reason) < 3:
        raise HTTPException(400, "Give a reason for deleting")
    with db.get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        item = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
        if not item:
            raise HTTPException(404, "Evidence not found")
        if item["holder"] != user["name"]:
            raise HTTPException(403, "Only the current holder can delete this file")
        if conn.execute("SELECT 1 FROM transfers WHERE evidence_id = ? AND status = 'PENDING'",
                        (evidence_id,)).fetchone():
            raise HTTPException(409, "Resolve the pending transfer first")
        facts = "SELECT id FROM facts WHERE evidence_id = ?"
        conn.execute(f"DELETE FROM flags WHERE fact_a IN ({facts}) OR fact_b IN ({facts})",
                     (evidence_id, evidence_id))
        for table in ("facts", "chunks"):
            conn.execute(f"DELETE FROM {table} WHERE evidence_id = ?", (evidence_id,))
        conn.execute("DELETE FROM evidence WHERE id = ?", (evidence_id,))
    audit.log_event("EVIDENCE_DELETED", user["name"], evidence_id,
                    {"filename": item["filename"], "sha256": item["sha256"], "reason": reason})
    Path(item["path"]).unlink(missing_ok=True)
    rag.rebuild_index()
    return {"deleted": item["filename"]}
