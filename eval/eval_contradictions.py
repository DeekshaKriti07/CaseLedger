"""Score the Contradiction Hunter: python -m eval.eval_contradictions"""
import hashlib
import json
import tempfile
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from app import contradict, db

USER = {"name": "meera", "role": "investigator"}


def run_case(case: dict, folder: Path) -> list[dict]:
    """Compare one pair in its own empty database, so your app data is not touched."""
    db.DB_PATH = str(folder / f"{case['id']}.db")
    db.init_db()
    for side in ("a", "b"):
        path = folder / f"{case['id']}_{side}.txt"
        path.write_bytes(case[side].encode())
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO evidence (filename, doc_type, path, sha256) VALUES (?, 'statement', ?, ?)",
                (path.name, str(path), hashlib.sha256(path.read_bytes()).hexdigest()))
    return contradict.run(USER)


def main() -> None:
    cases = json.loads((Path(__file__).parent / "contradiction_gold.json").read_text(encoding="utf-8"))
    caught = false_alarms = errors = planted = consistent = 0
    with tempfile.TemporaryDirectory() as folder:
        for case in cases:
            try:
                flags = run_case(case, Path(folder))
            except Exception as error:
                errors += 1
                print(f"{case['id']}  ERROR  {getattr(error, 'detail', error)}")
                continue
            reasons = [f["reason"] for f in flags]
            if case["expect"]:
                planted += 1
                ok = any(r.startswith(case["expect"] + " ") for r in reasons)
                caught += ok
            else:
                consistent += 1
                ok = not flags
                false_alarms += not ok
            print(f"{case['id']}  {'PASS' if ok else 'FAIL'}  {reasons}")
            time.sleep(3)  # stay under the provider's rate limit
    flagged = caught + false_alarms
    print(f"\nRecall (planted contradictions flagged): {caught}/{planted}")
    print(f"Consistent pairs with no flag: {consistent - false_alarms}/{consistent}")
    if flagged:
        print(f"Precision (flagged pairs that are real): {caught}/{flagged}")
    if errors:
        print(f"{errors} case(s) did not run. Run again before reporting results.")


if __name__ == "__main__":
    main()