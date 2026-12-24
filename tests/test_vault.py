import hashlib
from pathlib import Path

import pytest

from app import audit, db, extract, rag, vault

LOG = "22:15 Door D2 Badge B-104 ENTRY\n"


def path_of(evidence_id):
    return Path(vault.get_evidence(evidence_id)["path"])


def test_upload_seals_and_logs(upload):
    saved = upload("cctv.txt", LOG)
    assert saved["sha256"] == hashlib.sha256(LOG.encode()).hexdigest()
    assert saved["indexed"]
    assert vault.verify_evidence(saved["id"], "meera")["status"] == "MATCH"
    with db.get_conn() as conn:
        actions = [r["action"] for r in conn.execute("SELECT action FROM audit_log")]
    assert actions == ["EVIDENCE_UPLOADED", "INTEGRITY_VERIFIED"]


def test_one_byte_change_fails_and_restoring_matches(upload):
    saved = upload("cctv.txt", LOG)
    path = path_of(saved["id"])
    path.write_text(LOG.replace("22", "21"))
    assert vault.verify_evidence(saved["id"], "meera")["status"] == "FAILED"
    path.write_text(LOG)
    assert vault.verify_evidence(saved["id"], "meera")["status"] == "MATCH"


def test_missing_file_fails(upload):
    saved = upload("cctv.txt", LOG)
    path_of(saved["id"]).unlink()
    assert vault.verify_evidence(saved["id"], "meera")["reason"] == "file missing"


def test_rewritten_file_and_row_hash_are_caught_by_upload_log(upload):
    saved = upload("cctv.txt", LOG)
    path_of(saved["id"]).write_text("forged")
    with db.get_conn() as conn:
        conn.execute("UPDATE evidence SET sha256 = ?", (hashlib.sha256(b"forged").hexdigest(),))
    assert vault.verify_evidence(saved["id"], "meera")["reason"] == "upload log does not match"


def test_edited_audit_log_fails_verification(upload):
    saved = upload("cctv.txt", LOG)
    with db.get_conn() as conn:
        conn.execute("UPDATE audit_log SET user = 'someone'")
    assert not audit.verify_chain()["valid"]
    assert vault.verify_evidence(saved["id"], "meera")["status"] == "FAILED"


@pytest.mark.parametrize("name, content", [
    ("run.exe", "x"), ("empty.txt", ""), ("binary.txt", b"\x00\x01"),
    ("broken.pdf", "not a pdf"), ("broken.docx", "not a zip"),
])
def test_bad_uploads_are_rejected_and_leave_nothing(upload, name, content):
    with pytest.raises(vault.UploadRejected):
        upload(name, content)
    assert not list(vault.STORAGE_DIR.glob("*"))


def test_oversized_upload_is_rejected(upload, monkeypatch):
    monkeypatch.setattr(vault, "MAX_BYTES", 10)
    with pytest.raises(vault.UploadRejected):
        upload("big.txt", "a" * 11)


def test_client_path_is_never_used(upload):
    saved = upload("../../etc/passwd.txt", LOG)
    assert saved["filename"] == "passwd.txt"
    assert path_of(saved["id"]).parent == vault.STORAGE_DIR


def test_indexing_failure_keeps_original_and_can_retry(upload, monkeypatch):
    working = rag.embedder
    monkeypatch.setattr(rag, "embedder", None)
    saved = upload("cctv.txt", LOG)
    assert not saved["indexed"] and path_of(saved["id"]).is_file()
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    monkeypatch.setattr(rag, "embedder", working)
    assert vault.index_evidence(saved["id"])["indexed"]


def test_docx_tables_are_extracted(tmp_path):
    from docx import Document

    document = Document()
    document.add_table(rows=1, cols=2).rows[0].cells[0].text = "B-104"
    document.save(tmp_path / "t.docx")
    assert "B-104" in extract.read_blocks(tmp_path / "t.docx")[0].text


def test_chunks_respect_limits_and_overlap():
    blocks = [extract.Block(f"line {i}", " ".join([f"w{i}"] * 30) + ".") for i in range(20)]
    chunks = extract.chunk_blocks(blocks, "statement")
    assert all(len(c.text.split()) <= extract.MAX_WORDS for c in chunks)
    assert chunks[1].text.split(".")[0] in chunks[0].text
    assert extract.chunk_blocks(blocks, "log")[0].location == "line 0 to line 3"
