# CaseLedger

**Tamper-evident evidence workspace with cited AI answers and human-reviewed inconsistency detection.**

> **Project status:** in development. This README describes the intended system. All case data is fictional.

## Contents
[Overview](#overview) · [Features](#features) · [Architecture](#architecture) · [Getting started](#getting-started) · [Usage](#usage) · [API](#api) · [Evaluation](#evaluation) · [Security](#security-and-limitations) · [Contributing](#contributing)

## Overview

CaseLedger manages the files of a fictional warehouse theft through four stages: **Submit → Seal → Transfer → Analyze**.

The rule connecting every part is the **integrity gate**: AI modules use a file only while its SHA-256 matches the stored value.

## Features

| Feature | Description |
|---|---|
| Evidence Vault | Upload, seal with SHA-256, verify, view custody history |
| Custody transfers | Request, then acknowledge or reject; holder changes only on acknowledgement |
| Ask the Case | Hybrid retrieval, cited answers, abstention |
| Contradiction Hunter | Side-by-side potential inconsistencies with reviewer decisions |
| Audit log | Hash-chained record of every action |
| Reports | Printable custody and audit report |
| Dashboard | Evidence, integrity, transfers, flags and chain status |

## Architecture

```mermaid
flowchart TD
    UI[Browser: HTML, Tailwind, Alpine.js] --> API[FastAPI]
    API --> V[Vault]
    API --> T[Transfers]
    API --> R[RAG]
    API --> C[Contradictions]
    R --> G[Integrity gate]
    C --> G
    V --> A[Audit log]
    T --> A
    R --> A
    C --> A
    G --> A
    V --> S[(SQLite and storage/)]
    R --> M[LLM API]
    C --> M
```

### Question pipeline

```
question → dense + BM25 → rank fusion → integrity gate → rerank (optional)
         → threshold → model → quote check → cited answer or abstention
```

### Contradiction pipeline

```
document → extract facts → verify excerpts → normalise → integrity gate
         → rules (time, date, quantity) + model judge (place, sequence) → review
```

## Tech stack

| Layer | Choice |
|---|---|
| Web | FastAPI, Jinja2, Tailwind, Alpine.js |
| Database | SQLite |
| Embeddings | fastembed, `BAAI/bge-small-en-v1.5` |
| Search | NumPy and `rank_bm25` |
| Validation | Pydantic |
| LLM | Gemini free tier (proposed; original plan uses Claude) |

## Getting started

### Prerequisites
- Python 3.10 or later
- An API key for the chosen LLM provider

### Installation

```bash
git clone <repository-url>
cd caseledger
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

### Configuration

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Model access; keep it out of version control |

### Run

```bash
uvicorn app.main:app --env-file .env
```

Open <http://localhost:8000>.

## Usage

1. Choose a demo user from the role switcher.
2. As investigator, upload files from `data/` and select each document type.
3. Verify a file, then request a transfer.
4. Switch to custodian and acknowledge it.
5. As investigator, ask a question and run the contradiction check.
6. As auditor, review the log and open the report.

## Roles

| Role | Access |
|---|---|
| Investigator | Upload, request transfers, ask, run contradictions, decide flags |
| Custodian | Acknowledge or reject, verify, ask |
| Auditor | Read-only log, verification and reports |

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Dashboard |
| GET | `/vault` | Vault page |
| POST | `/api/evidence` | Upload |
| GET | `/api/evidence/{id}/verify` | Verify a file |
| GET | `/ask` | Ask the Case page |
| POST | `/api/ask` | Submit a question |
| GET | `/transfers` | Transfers page |
| POST | `/api/transfers` | Request a transfer |
| POST | `/api/transfers/{id}/ack` | Acknowledge |
| GET | `/contradictions` | Contradictions page |
| POST | `/api/contradictions/run` | Run comparison |
| POST | `/api/flags/{id}/decision` | Record a decision |
| GET | `/api/report` | Custody and audit report |
| GET | `/audit` | Audit log page |
| GET | `/api/audit/verify` | Chain status |

A route for rejecting transfers still needs to be defined.

## Project structure

```
caseledger/
├── app/
│   ├── main.py          routes
│   ├── db.py            schema and helpers
│   ├── vault.py         upload, hash, verify
│   ├── audit.py         hash-chained log
│   ├── integrity.py     integrity gate
│   ├── transfers.py     custody handover
│   ├── rag.py           ingest, retrieve, answer
│   ├── contradict.py    extract, normalise, compare
│   └── templates/
├── data/                synthetic case and answer key
├── eval/                gold sets and run_eval.py
├── storage/             uploaded files
├── .env.example
└── requirements.txt
```

## Sample data

Three witness statements, a CCTV log, a chat export and an incident report, with six planted contradictions: arrival time, quantity, location, sequence, statement versus chat, and date.

## Evaluation

```bash
python eval/run_eval.py
```

| Check | Target | Result |
|---|---|---|
| Correct source in top 5 | ≥ 85% | Not yet measured |
| Citation quotes valid | 100% | Not yet measured |
| Unanswerable questions abstained | ≥ 80% | Not yet measured |
| Tampered files blocked | 3 of 3 | Not yet measured |
| Contradiction recall | ≥ 5 of 6 | Not yet measured |
| Consistent pairs not flagged | ≥ 5 of 6 | Not yet measured |
| Tampered log detected | Pass | Not yet measured |

## Security and limitations

- A hash shows a file is unchanged, not that its content is true.
- A hash chain makes edits detectable, not impossible. Someone who can rewrite the whole chain could hide them.
- A verified quote may still not support the answer fully.
- The role dropdown is not real authentication. Do not expose this app publicly.
- Scanned PDFs, images, audio and video are not supported.
- Free-tier prompts may be used by the provider. Never upload real data.

## Responsible AI

Flags are labelled "Potential inconsistency, needs human review." The system makes no accusations, and a person makes every decision.

## Contributing

| Branch | Owner | Area |
|---|---|---|
| `p1-rag` | Person 1 | Vault and RAG |
| `p2-contradict` | Person 2 | Contradictions, transfers, reports |
| `p3-platform` | Person 3 | Database, trust layer, data, evaluation |

Merge into `main` at the end of each phase. Edit only your own modules, agree interface changes first, and never commit keys.
