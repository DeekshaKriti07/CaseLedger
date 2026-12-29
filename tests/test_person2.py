"""Person 2: contradiction and transfer checks. No API key needed."""
import pytest

from app import contradict, db
from tests.test_app import LOG, as_user


@pytest.mark.parametrize("kind, a, b", [
    ("time", "10:15 pm", "22:15"),
    ("date", "13 March 2026", "2026-03-13"),
    ("quantity", "three", "3"),
    ("quantity", "12 cartons", "twelve"),
    ("place", "the loading bay", "Loading Bay"),
])
def test_same_fact_written_differently(kind, a, b):
    assert not contradict.conflicts(kind, a, b)


def test_real_differences_are_kept():
    assert contradict.conflicts("time", "9:45 pm", "22:30")
    assert contradict.conflicts("quantity", "8", "twelve")


def test_places_are_judged_once(upload, monkeypatch):
    calls = []

    class Judge:
        def structured(self, system, schema, prompt):
            calls.append(prompt)
            return schema(verdicts=[{"pair": 0, "inconsistent": False}])

    ids = [upload(f"{n}.txt", LOG, "report")["id"] for n in "ab"]
    with db.get_conn() as conn:
        for evidence_id, value in zip(ids, ("loading bay", "bay by door D2")):
            conn.execute("INSERT INTO facts (evidence_id, subject, type, value, norm_value, excerpt)"
                         " VALUES (?, 'van', 'place', ?, ?, ?)", (evidence_id, value, value, value))
    monkeypatch.setattr(contradict.llm, "create_model", Judge)
    meera = as_user("meera")
    for _ in range(2):
        assert meera.post("/api/contradictions/run").json() == []
    assert len(calls) == 1


def test_file_without_facts_is_read_once(upload, monkeypatch):
    calls = []

    class Extractor:
        def structured(self, system, schema, text):
            calls.append(text)
            return schema(facts=[])

    monkeypatch.setattr(contradict.llm, "create_model", Extractor)
    upload("a.txt", "Nothing to report.", "statement")
    as_user("meera").post("/api/contradictions/run")
    assert len(calls) == 1


def test_only_receiver_can_reject_and_holder_stays(upload):
    item = upload("a.txt", LOG)
    meera, ravi = as_user("meera"), as_user("ravi")
    meera.post("/api/transfers", json={"evidence_id": item["id"], "to_user": "ravi", "reason": "lab check"})
    reject = {"accept": False, "note": "wrong file"}
    assert as_user("anu").post("/api/transfers/1", json=reject).status_code == 403
    assert ravi.post("/api/transfers/1", json=reject).json()["status"] == "REJECTED"
    assert meera.get("/api/evidence").json()[0]["holder"] == "meera"