"""Evidence vault: sealed storage, verification and custody history."""
import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app import audit, db, extract

logger = logging.getLogger(__name__)

STORAGE_DIR = Path("storage")
MAX_BYTES = 10 * 1024 * 1024
BLOCK_SIZE = 1024 * 1024
ALLOWED_SUFFIXES = {".txt", ".pdf", ".docx"}
DOC_TYPES = {"statement", "log", "chat", "report"}
USER_COOKIE = "user"

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


class UploadRejected(ValueError):
    pass


def current_user(request: Request) -> dict:
    name = request.cookies.get(USER_COOKIE, "")
    with db.get_conn() as conn:
        row = conn.execute("SELECT name, role FROM users WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise HTTPException(401, "Choose a demo user first")
    return dict(row)


def require_role(*roles: str):
    def check(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, f"Not permitted for the {user['role']} role")
        return user

    return check


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(BLOCK_SIZE):
            digest.update(block)
    return digest.hexdigest()


def _copy_limited(source: BinaryIO, target: Path) -> None:
    size = 0
    with open(target, "xb") as handle:
        while block := source.read(BLOCK_SIZE):
            size += len(block)
            if size > MAX_BYTES:
                raise UploadRejected(f"File is larger than {MAX_BYTES // (1024 * 1024)} MB")
            handle.write(block)
    if size == 0:
        raise UploadRejected("File is empty")


def save_evidence(file, user: str, case_id: str, doc_type: str) -> dict:
    """Seal an upload, record it, then index it. Indexing failure keeps the sealed original."""
    name = Path((file.filename or "").replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise UploadRejected("Only .txt, .pdf and .docx files are supported")
    if doc_type not in DOC_TYPES:
        raise UploadRejected("Unknown document type")

    STORAGE_DIR.mkdir(exist_ok=True)
    path = STORAGE_DIR / f"{uuid.uuid4().hex}{suffix}"
    try:
        _copy_limited(file.file, path)
        extract.read_blocks(path)
    except (UploadRejected, extract.ExtractionError) as error:
        path.unlink(missing_ok=True)
        raise UploadRejected(str(error)) from error

    digest = sha256_file(path)
    with db.get_conn() as conn:
        evidence_id = conn.execute(
            "INSERT INTO evidence (case_id, filename, doc_type, path, sha256, holder, uploaded_by, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (case_id, name, doc_type, str(path), digest, user, user,
             datetime.now(timezone.utc).isoformat()),
        ).lastrowid
    audit.log_event("EVIDENCE_UPLOADED", user, evidence_id, {"sha256": digest, "filename": name})

    return {"id": evidence_id, "filename": name, "sha256": digest, **index_evidence(evidence_id)}


def index_evidence(evidence_id: int) -> dict:
    """Index a sealed file for search and fact extraction. Safe to repeat."""
    from app import rag

    row = get_evidence(evidence_id)
    reason = integrity_problem(row)
    if reason:
        return {"indexed": False, "index_error": f"Source failed integrity check: {reason}"}
    result = {"indexed": True, "index_error": None, "facts_error": None}
    try:
        rag.ingest(evidence_id, row["path"])
    except Exception as error:  # boundary: model loading can fail in many ways
        logger.exception("Indexing failed for evidence %s", evidence_id)
        return {"indexed": False, "index_error": f"Indexing failed: {type(error).__name__}"}
    if row["doc_type"] == "statement":
        try:
            from app import contradict
            contradict.extract_facts(evidence_id)
        except Exception as error:  # boundary: teammate module
            logger.warning("Fact extraction skipped for evidence %s: %s", evidence_id, error)
            result["facts_error"] = f"Fact extraction failed: {type(error).__name__}"
    return result


def get_evidence(evidence_id: int) -> dict:
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    if row is None:
        raise LookupError("Evidence not found")
    return dict(row)


def _sealed_hash(evidence_id: int) -> str | None:
    """The hash written to the audit log at upload time."""
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT details_json FROM audit_log WHERE action = 'EVIDENCE_UPLOADED'"
            " AND evidence_id = ? ORDER BY id LIMIT 1",
            (evidence_id,),
        ).fetchone()
    return json.loads(row["details_json"]).get("sha256") if row else None


def integrity_problem(row: dict, current: str | None = None) -> str | None:
    """Return why a file cannot be trusted, or None when every record agrees."""
    path = Path(row["path"])
    if current is None:
        if not path.is_file():
            return "file missing"
        current = sha256_file(path)
    if current != row["sha256"]:
        return "hash mismatch"
    if current != _sealed_hash(row["id"]):
        return "upload log does not match"
    if not audit.verify_chain()["valid"]:
        return "audit chain is invalid"
    return None


def verify_evidence(evidence_id: int, user: str) -> dict:
    row = get_evidence(evidence_id)
    path = Path(row["path"])
    current = sha256_file(path) if path.is_file() else ""
    reason = integrity_problem(row, current) if current else "file missing"
    status = "FAILED" if reason else "MATCH"
    action = "INTEGRITY_FAILED" if reason else "INTEGRITY_VERIFIED"
    audit.log_event(action, user, evidence_id, {"current": current, "reason": reason})
    return {"status": status, "stored": row["sha256"], "current": current, "reason": reason}


@router.get("/vault", response_class=HTMLResponse)
def vault_page(request: Request):
    return templates.TemplateResponse(request, "vault.html", {})


@router.get("/api/evidence")
def list_evidence(user: dict = Depends(current_user)) -> list[dict]:
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT e.id, e.filename, e.doc_type, e.holder, e.sha256,"
            " EXISTS(SELECT 1 FROM chunks c WHERE c.evidence_id = e.id) AS indexed"
            " FROM evidence e ORDER BY e.id"
        ).fetchall()
    return [dict(row) for row in rows]


@router.post("/api/evidence", status_code=201)
def upload_evidence(
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    case_id: str = Form("CASE-001"),
    user: dict = Depends(require_role("investigator")),
) -> dict:
    try:
        return save_evidence(file, user["name"], case_id, doc_type)
    except UploadRejected as error:
        raise HTTPException(400, str(error)) from error


@router.get("/api/evidence/{evidence_id}/verify")
def verify_route(evidence_id: int, user: dict = Depends(current_user)) -> dict:
    try:
        return verify_evidence(evidence_id, user["name"])
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


@router.post("/api/evidence/{evidence_id}/reindex")
def reindex_route(evidence_id: int, user: dict = Depends(require_role("investigator"))) -> dict:
    try:
        return index_evidence(evidence_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


@router.get("/api/evidence/{evidence_id}/timeline")
def timeline_route(evidence_id: int, user: dict = Depends(current_user)) -> list[dict]:
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT ts, action, user FROM audit_log WHERE evidence_id = ? ORDER BY id",
            (evidence_id,),
        ).fetchall()
    return [dict(row) for row in rows]
