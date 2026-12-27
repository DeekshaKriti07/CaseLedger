"""Load the sample case: python -m dev.seed"""
import io
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

load_dotenv()

from app import db, vault

TYPES = {"cctv": "log", "chat": "chat", "statement": "statement", "incident": "report"}


def main() -> None:
    db.init_db()
    with db.get_conn() as conn:
        existing = {r["filename"] for r in conn.execute("SELECT filename FROM evidence")}
    for path in sorted((Path(__file__).parent / "sample_data").glob("*.txt")):
        if path.name in existing:
            continue
        upload = SimpleNamespace(filename=path.name, file=io.BytesIO(path.read_bytes()))
        saved = vault.save_evidence(upload, "meera", "CASE-001", TYPES[path.name.split("_")[0]])
        print(path.name, "added" if saved["indexed"] else saved["index_error"])


if __name__ == "__main__":
    main()
