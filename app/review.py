"""Everyday investigator tools that need no AI: read, verify all, and a case timeline."""
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app import audit, db, extract, integrity, vault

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
