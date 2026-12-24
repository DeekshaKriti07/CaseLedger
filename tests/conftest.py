import io
import re
import zlib
from types import SimpleNamespace

import numpy as np
import pytest

from dev.loader import load_missing_modules

load_missing_modules()

from app import db, llm, rag, vault


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


class FakeEmbedder:
    def passages(self, texts):
        return [self.query(t) for t in texts]

    def query(self, text):
        vector = np.zeros(256)
        for word in words(text):
            vector[zlib.crc32(word.encode()) % 256] += 1
        return vector


class FakeReranker:
    def scores(self, question, texts):
        return [float(len(words(question) & words(t))) - 5.0 for t in texts]


class FakeModel:
    """Quotes the first excerpt unless a test supplies its own behaviour."""

    def __init__(self):
        self.calls = []
        self.behaviour = None

    def answer(self, question, excerpts):
        self.calls.append(excerpts)
        if self.behaviour:
            return self.behaviour(question, excerpts)
        chunk_id, text = excerpts[0]
        return llm.ModelAnswer(answerable=True, answer="See the source.",
                               citations=[llm.Citation(chunk_id=chunk_id, quote=text.splitlines()[0][:40])])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    if not hasattr(db, "DB_PATH"):
        pytest.skip("Point this fixture at the team database before running")
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(vault, "STORAGE_DIR", tmp_path / "storage")
    monkeypatch.setattr(rag, "embedder", FakeEmbedder())
    monkeypatch.setattr(rag, "reranker", FakeReranker())
    monkeypatch.setattr(rag, "model", FakeModel())
    rag._vectors.clear()
    rag._answers.clear()
    db.init_db()
    rag.rebuild_index()


@pytest.fixture
def fake_model():
    return rag.model


@pytest.fixture
def upload():
    def _upload(name, content, doc_type="log"):
        data = content.encode() if isinstance(content, str) else content
        file = SimpleNamespace(filename=name, file=io.BytesIO(data))
        return vault.save_evidence(file, "meera", "CASE-001", doc_type)

    return _upload
