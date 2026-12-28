from fastapi.testclient import TestClient

from app import contradict, db
from app.main import app

LOG = "22:15 Door D2 Badge B-104 ENTRY"


def as_user(name):
    client = TestClient(app)
    client.cookies.set("user", name)
    return client


def test_custody_changes_only_on_acknowledgement(upload):
    item = upload("a.txt", LOG)
    meera, ravi = as_user("meera"), as_user("ravi")
    body = {"evidence_id": item["id"], "to_user": "ravi", "reason": "lab check"}
    assert meera.post("/api/transfers", json=body).status_code == 201
    assert meera.post("/api/transfers", json=body).status_code == 409
    assert meera.post("/api/transfers/1", json={"accept": True}).status_code == 403
    assert meera.get("/api/evidence").json()[0]["holder"] == "meera"
    assert ravi.post("/api/transfers/1", json={"accept": True}).status_code == 200
    assert ravi.get("/api/evidence").json()[0]["holder"] == "ravi"


def test_differing_times_are_flagged_once(upload):
    ids = [upload(f"{n}.txt", LOG, "report")["id"] for n in "ab"]
    with db.get_conn() as conn:
        for evidence_id, value in zip(ids, ("21:45", "22:30")):
            conn.execute("INSERT INTO facts (evidence_id, subject, type, value, norm_value, excerpt)"
                         " VALUES (?, 'arrival', 'time', ?, ?, ?)", (evidence_id, value, value, value))
    meera = as_user("meera")
    assert len(meera.post("/api/contradictions/run").json()) == 1
    assert len(meera.post("/api/contradictions/run").json()) == 1
    assert meera.post("/api/flags/1/Confirmed").status_code == 200
    assert not contradict.conflicts("time", "22:00", "22:05")


def test_pages_summary_and_report(upload):
    anu = as_user("anu")
    for path in ("/", "/transfers", "/contradictions", "/audit", "/vault", "/ask"):
        assert anu.get(path).status_code == 200
    assert anu.get("/api/summary").json()["Audit chain"] == "Valid"
    assert anu.get("/api/report").json()["chain"]["valid"]
    assert as_user("meera").get("/api/report").status_code == 403


def test_read_timeline_and_verify_all_respect_tampering(upload):
    good = upload("good.txt", "2026-03-12 22:15 Door D2 ENTRY")
    bad = upload("bad.txt", "2026-03-12 21:00 Door D1 ENTRY")
    meera = as_user("meera")
    assert [e["time"] for e in meera.get("/api/timeline").json()["events"]] == ["21:00", "22:15"]
    with db.get_conn() as conn:
        path = conn.execute("SELECT path FROM evidence WHERE id = ?", (bad["id"],)).fetchone()[0]
    open(path, "a").write("x")
    assert meera.get(f"/api/evidence/{bad['id']}/content").status_code == 409
    assert "D2" in meera.get(f"/api/evidence/{good['id']}/content").json()["text"]
    assert meera.post("/api/verify-all").json()["failed"] == [bad["id"]]
    assert meera.get("/api/timeline").json()["excluded"] == 1
    assert as_user("anu").get("/api/timeline").status_code == 403


def test_later_files_are_offered_earlier_subjects(upload, monkeypatch):
    prompts = []

    class Extractor:
        def structured(self, system, schema, text):
            prompts.append(system)
            return schema(facts=[{"subject": "lorry seen", "type": "time",
                                  "value": "22:30" if "22:30" in text else "21:45", "excerpt": text}])

    monkeypatch.setattr(contradict.llm, "create_model", Extractor)
    upload("a.txt", "Van came at 22:30.", "statement")
    upload("b.txt", "Van came at 21:45.", "statement")
    assert "lorry seen" not in prompts[0] and "lorry seen" in prompts[1]
    assert len(as_user("meera").post("/api/contradictions/run").json()) == 1


def test_delete_removes_content_but_keeps_history(upload):
    item = upload("a.txt", LOG)
    url = f"/api/evidence/{item['id']}"
    meera = as_user("meera")
    assert meera.get(url + "/download").text == LOG
    assert as_user("ravi").post(url + "/delete", json={"reason": "mistake"}).status_code == 403
    assert meera.post(url + "/delete", json={"reason": "   "}).status_code == 400
    assert meera.post(url + "/delete", json={"reason": "wrong upload"}).status_code == 200
    assert meera.get("/api/evidence").json() == []
    assert meera.get(url + "/content").status_code == 404
    with db.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
        actions = [r["action"] for r in conn.execute("SELECT action FROM audit_log")]
    assert {"EVIDENCE_UPLOADED", "EVIDENCE_DELETED"} <= set(actions)
    assert as_user("anu").get("/api/summary").json()["Audit chain"] == "Valid"
