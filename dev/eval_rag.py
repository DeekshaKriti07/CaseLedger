"""Measure retrieval, citations, abstention and tamper blocking with the real models.

Usage: python -m dev.eval_rag   (uses a temporary database and storage folder)
"""
import io
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
workdir = Path(tempfile.mkdtemp())
os.environ["CASELEDGER_DB"] = str(workdir / "eval.db")

from dev.loader import load_missing_modules

load_missing_modules()

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from app import db, rag, vault

DOC_TYPES = {"cctv": "log", "chat": "chat", "statement": "statement", "incident": "report"}
TAMPER = ("cctv_log.txt", "statement_arun.txt", "chat_export.txt")


def main() -> None:
    db.init_db()
    vault.STORAGE_DIR = workdir / "storage"
    ids = {}
    for path in sorted((ROOT / "dev" / "sample_data").glob("*.txt")):
        upload = SimpleNamespace(filename=path.name, file=io.BytesIO(path.read_bytes()))
        saved = vault.save_evidence(upload, "meera", "CASE-001", DOC_TYPES[path.name.split("_")[0]])
        if not saved["indexed"]:
            raise SystemExit(saved["index_error"])
        ids[path.name] = saved["id"]

    gold = json.loads((ROOT / "eval" / "rag_gold.json").read_text())
    answerable = [g for g in gold if g["answerable"]]
    unanswerable = [g for g in gold if not g["answerable"]]

    hits = 0
    for item in answerable:
        found = rag.retrieve(item["q"])
        if found:
            scores = rag.reranker.scores(item["q"], [c.text for c in found])
            top = sorted(zip(scores, found), key=lambda p: p[0], reverse=True)[:rag.TOP_K]
            hits += any(c.evidence_id == ids[item["doc"]] for _, c in top)
    print(f"Correct document in top {rag.TOP_K}: {hits}/{len(answerable)}")

    results = [(g, rag.ask(g["q"], "meera")) for g in gold]
    errors = sum(1 for _, r in results if r["error"])
    if errors:
        raise SystemExit(f"{errors} questions failed with a model error; other metrics not reported")
    cites = [c for _, r in results for c in r["citations"]]
    print(f"Citations verbatim: {sum(c['quote'] in c['excerpt'] for c in cites)}/{len(cites)}")
    print(f"Answered when answerable: {sum(r['answerable'] for g, r in results if g['answerable'])}/{len(answerable)}")
    print(f"Abstained when unanswerable: {sum(not r['answerable'] for g, r in results if not g['answerable'])}/{len(unanswerable)}")

    blocked = 0
    for name in TAMPER:
        with open(vault.get_evidence(ids[name])["path"], "a") as handle:
            handle.write("x")
    for item in (g for g in answerable if g["doc"] in TAMPER):
        result = rag.ask(item["q"], "meera")
        blocked_ids = {c["evidence_id"] for c in result["citations"]}
        blocked += not blocked_ids & {ids[n] for n in TAMPER}
    total = sum(g["doc"] in TAMPER for g in answerable)
    print(f"Questions citing no tampered file: {blocked}/{total}")


if __name__ == "__main__":
    main()
