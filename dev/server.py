"""Run Person 1's pages before the team skeleton exists: uvicorn dev.server:app"""
from pathlib import Path

from dev.loader import load_missing_modules

load_missing_modules()

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from jinja2 import ChoiceLoader, FileSystemLoader

from app import db, rag, vault

db.init_db()
vault.templates.env.loader = ChoiceLoader(
    [vault.templates.env.loader, FileSystemLoader(Path(__file__).parent / "stubs" / "templates")]
)
app = FastAPI(title="CaseLedger (Person 1 development server)")
app.include_router(vault.router)
app.include_router(rag.router)
rag.rebuild_index()


@app.get("/")
def home():
    return RedirectResponse("/vault")
