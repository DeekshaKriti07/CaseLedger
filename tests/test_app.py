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
