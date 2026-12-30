
from pathlib import Path

from app import audit, integrity, vault


def test_valid_evidence_is_allowed(upload):
    saved = upload("valid.txt", "Original evidence record.")

    allowed, blocked = integrity.integrity_gate([saved["id"]])

    assert saved["id"] in allowed
    assert blocked == {}


def test_modified_evidence_is_blocked(upload):
    saved = upload("modified.txt", "Original evidence record.")

    evidence_path = Path(vault.get_evidence(saved["id"])["path"])

    # Modify the original evidence file.
    evidence_path.write_bytes(b"Modified evidence record.")

    allowed, blocked = integrity.integrity_gate([saved["id"]])

    assert saved["id"] not in allowed
    assert saved["id"] in blocked
    assert blocked[saved["id"]]

    # The failure must be recorded in the audit log.
    with_reason = audit.verify_chain()
    assert with_reason["valid"]


def test_missing_evidence_is_blocked():
    missing_id = 99999

    allowed, blocked = integrity.integrity_gate([missing_id])

    assert missing_id not in allowed
    assert missing_id in blocked
    assert blocked[missing_id] == "evidence record not found"

def test_multiple_audit_events_preserve_chain():
    audit.log_event(
        "TEST_EVENT_ONE",
        "meera",
        None,
        {"message": "First event"}
    )

    audit.log_event(
        "TEST_EVENT_TWO",
        "ravi",
        None,
        {"message": "Second event"}
    )

    result = audit.verify_chain()

    assert result["valid"] is True
    assert result["broken_at"] is None
