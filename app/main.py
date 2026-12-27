"""CaseLedger web application."""
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app import audit, contradict, db, rag, review, transfers, vault

db.init_db()
app = FastAPI(title="CaseLedger")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
for module in (vault, rag, transfers, contradict, review):
    app.include_router(module.router)
rag.rebuild_index()

PAGES = {"/": "dashboard", "/transfers": "transfers", "/contradictions": "contradictions", "/audit": "audit", "/timeline": "timeline"}


def add_page(path: str, name: str) -> None:
    def page(request: Request):
        return vault.templates.TemplateResponse(request, f"{name}.html", {})

    app.get(path, include_in_schema=False)(page)


for path, name in PAGES.items():
    add_page(path, name)


@app.get("/api/summary")
def summary(user: dict = Depends(vault.current_user)):
    with db.get_conn() as conn:
        count = lambda sql: conn.execute(sql).fetchone()[0]
        return {
            "Evidence files": count("SELECT COUNT(*) FROM evidence"),
            "Pending transfers": count("SELECT COUNT(*) FROM transfers WHERE status = 'PENDING'"),
            "Open flags": count("SELECT COUNT(*) FROM flags WHERE decision IS NULL"),
            "Audit chain": "Valid" if audit.verify_chain()["valid"] else "BROKEN",
        }


@app.get("/api/report")
def report(user: dict = Depends(vault.require_role("auditor"))):
    audit.log_event("REPORT_GENERATED", user["name"], None, {})
    with db.get_conn() as conn:
        rows = lambda sql: [dict(r) for r in conn.execute(sql)]
        return {
            "chain": audit.verify_chain(),
            "evidence": rows("SELECT id, filename, holder, sha256 FROM evidence"),
            "transfers": rows("SELECT evidence_id, from_user, to_user, reason, status, created_at FROM transfers"),
            "log": rows("SELECT ts, action, user, evidence_id FROM audit_log ORDER BY id DESC"),
        }
