"""Ingestion, hybrid retrieval and cited answering."""
import hashlib
import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from app import audit, db, extract, integrity, llm, vault

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
CANDIDATES = 15
FUSED = 12
TOP_K = 5
RRF_K = 60
# A starting point for this reranker's raw scores. Calibrate with the gold set.
MIN_RERANK_SCORE = float(os.getenv("RAG_MIN_SCORE", "-4.0"))

router = APIRouter()


class LocalEmbedder:
    def __init__(self) -> None:
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding
            self._model = TextEmbedding(EMBEDDING_MODEL)
        return self._model

    def passages(self, texts: list[str]) -> list[np.ndarray]:
        return list(self._load().passage_embed(texts))

    def query(self, text: str) -> np.ndarray:
        return next(iter(self._load().query_embed(text)))


class LocalReranker:
    def __init__(self) -> None:
        self._model = None

    def scores(self, question: str, texts: list[str]) -> list[float]:
        if self._model is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            self._model = TextCrossEncoder(RERANK_MODEL)
        return list(self._model.rerank(question, texts))


embedder = LocalEmbedder()
reranker = LocalReranker()
model = llm.create_model()


@dataclass(frozen=True)
class Indexed:
    chunk_id: int
    evidence_id: int
    location: str
    text: str


@dataclass(frozen=True)
class Index:
    chunks: list[Indexed]
    matrix: np.ndarray
    bm25: BM25Okapi


_index: Index | None = None
_vectors: dict[str, np.ndarray] = {}
_answers: dict[str, dict] = {}
_index_lock = threading.Lock()


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[:\-][a-z0-9]+)*", text.lower())


def _searchable(doc_type: str, filename: str, text: str) -> str:
    return f"[{doc_type} | {filename}] {text}"


def _embed(searchable: list[str]) -> list[np.ndarray]:
    """Return one unit vector per text, embedding only those not seen before."""
    keys = [hashlib.sha256(t.encode()).hexdigest() for t in searchable]
    missing = {k: t for k, t in zip(keys, searchable) if k not in _vectors}
    if missing:
        for key, vector in zip(missing, embedder.passages(list(missing.values()))):
            _vectors[key] = vector / (np.linalg.norm(vector) or 1.0)
    return [_vectors[k] for k in keys]


def rebuild_index() -> None:
    """Build a new index aside and swap it in, so queries never see a partial one."""
    global _index
    with _index_lock:
        with db.get_conn() as conn:
            rows = conn.execute(
                "SELECT c.id, c.evidence_id, c.location, c.text, e.filename, e.doc_type"
                " FROM chunks c JOIN evidence e ON e.id = c.evidence_id ORDER BY c.id"
            ).fetchall()
        if not rows:
            _index = None
            return
        searchable = [_searchable(r["doc_type"], r["filename"], r["text"]) for r in rows]
        _index = Index(
            chunks=[Indexed(r["id"], r["evidence_id"], r["location"], r["text"]) for r in rows],
            matrix=np.array(_embed(searchable)),
            bm25=BM25Okapi([tokenize(t) for t in searchable]),
        )


def ingest(evidence_id: int, path: str) -> int:
    """Replace one file's chunks in a single transaction and refresh the index."""
    evidence = vault.get_evidence(evidence_id)
    chunks = extract.chunk_blocks(extract.read_blocks(Path(path)), evidence["doc_type"])
    # Embed before writing, so a model failure leaves no chunks behind.
    _embed([_searchable(evidence["doc_type"], evidence["filename"], c.text) for c in chunks])
    with db.get_conn() as conn:
        conn.execute("DELETE FROM chunks WHERE evidence_id = ?", (evidence_id,))
        conn.executemany(
            "INSERT INTO chunks (evidence_id, location, text) VALUES (?, ?, ?)",
            [(evidence_id, c.location, c.text) for c in chunks],
        )
    rebuild_index()
    return len(chunks)


def retrieve(question: str) -> list[Indexed]:
    """Dense and keyword search merged with reciprocal rank fusion."""
    index = _index
    if index is None:
        return []
    query = embedder.query(question)
    dense = np.argsort(-(index.matrix @ (query / (np.linalg.norm(query) or 1.0))))[:CANDIDATES]
    words = set(tokenize(question))
    keyword_scores = index.bm25.get_scores(list(words))
    # BM25 can score zero or below on tiny corpora, so require a shared word instead.
    sparse = [
        i for i in np.argsort(-keyword_scores)
        if words & set(tokenize(index.chunks[i].text))
    ][:CANDIDATES]
    fused: dict[int, float] = {}
    for ranking in (dense, sparse):
        for rank, position in enumerate(ranking, 1):
            fused[int(position)] = fused.get(int(position), 0.0) + 1 / (RRF_K + rank)
    return [index.chunks[i] for i in sorted(fused, key=fused.get, reverse=True)[:FUSED]]


def _gate(candidates: list[Indexed]) -> tuple[dict[int, dict], dict[int, str]]:
    """Return trusted evidence rows and the reasons others were blocked."""
    ids = list(dict.fromkeys(c.evidence_id for c in candidates))
    if not ids:
        return {}, {}
    ok, blocked = integrity.integrity_gate(ids)
    trusted: dict[int, dict] = {}
    for evidence_id in ok:
        row = vault.get_evidence(evidence_id)
        reason = vault.integrity_problem(row)
        if reason:
            blocked[evidence_id] = reason
        else:
            trusted[evidence_id] = row
    return trusted, blocked


def _cache_key(question: str, chunks: list[Indexed], trusted: dict[int, dict]) -> str:
    parts = [" ".join(question.lower().split()), llm.model_name(), llm.PROMPT_VERSION]
    parts += [f"{c.chunk_id}:{trusted[c.evidence_id]['sha256']}:{trusted[c.evidence_id]['holder']}:{c.location}:{c.text}" for c in chunks]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _result(**values) -> dict:
    base = {"answerable": False, "answer": None, "citations": [], "blocked": [],
            "abstain_reason": None, "error": None, "passages": []}
    return {**base, **values}


def ask(question: str, user: str) -> dict:
    candidates = retrieve(question)
    trusted, blocked = _gate(candidates)
    blocked_list = [{"evidence_id": i, "reason": r} for i, r in blocked.items()]
    allowed = [c for c in candidates if c.evidence_id in trusted]

    def abstain(reason: str) -> dict:
        audit.log_event("AI_ABSTAINED", user, None, {"question": question, "reason": reason})
        return _result(abstain_reason=reason, blocked=blocked_list)

    def answered(payload: dict) -> dict:
        audit.log_event("AI_QUERY", user, None, {
            "question": question,
            "evidence_ids": sorted({c["evidence_id"] for c in payload["citations"]}),
        })
        return _result(**payload, blocked=blocked_list)

    if not allowed:
        return abstain("No trusted source matches the question")
    scores = reranker.scores(question, [c.text for c in allowed])
    ranked = sorted(zip(scores, allowed), key=lambda pair: pair[0], reverse=True)[:TOP_K]
    if ranked[0][0] < MIN_RERANK_SCORE:
        return abstain("The retrieved passages are not relevant enough")
    chunks = [chunk for _, chunk in ranked]

    key = _cache_key(question, chunks, trusted)
    if key in _answers:
        return answered(_answers[key])
    try:
        reply = model.answer(question, [(c.chunk_id, c.text) for c in chunks])
    except llm.ModelUnavailable as error:
        logger.warning("Model unavailable: %s", error)
        audit.log_event("AI_QUERY", user, None, {"question": question, "error": str(error)})
        passages = [{"filename": trusted[c.evidence_id]["filename"], "location": c.location, "text": c.text}
                    for c in chunks[:3]]
        return _result(error="The AI is unavailable. These are the closest passages from trusted files.",
                       passages=passages,
                       blocked=blocked_list)
    if reply is None:
        return abstain("The model did not return a valid answer")
    if not reply.answerable or not reply.answer.strip():
        return abstain("The documents do not answer this question")

    sent = {c.chunk_id: c for c in chunks}
    citations = []
    for citation in reply.citations:
        chunk = sent.get(citation.chunk_id)
        quote = citation.quote.strip()
        if chunk is None or len(quote) < 3 or quote not in chunk.text:
            continue
        evidence = trusted[chunk.evidence_id]
        citations.append({
            "evidence_id": chunk.evidence_id, "chunk_id": chunk.chunk_id,
            "filename": evidence["filename"], "location": chunk.location,
            "quote": quote, "excerpt": chunk.text,
            "sha256": evidence["sha256"], "holder": evidence["holder"],
        })
    if not citations:
        return abstain("No citation could be verified against the source")

    # A file may have changed while the model was responding.
    if any(vault.integrity_problem(vault.get_evidence(i)) for i in {c.evidence_id for c in chunks}):
        return abstain("A source changed while the answer was being prepared")

    payload = {"answerable": True, "answer": reply.answer.strip(), "citations": citations}
    _answers[key] = payload
    return answered(payload)


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


@router.get("/ask", response_class=HTMLResponse)
def ask_page(request: Request):
    return vault.templates.TemplateResponse(request, "ask.html", {})


@router.post("/api/ask")
def ask_route(body: Question, user: dict = Depends(vault.require_role("investigator", "custodian"))) -> dict:
    try:
        return ask(body.question.strip(), user["name"])
    except LookupError as error:
        raise HTTPException(409, "Evidence changed during the request") from error
