# CaseLedger

A tamper-evident evidence workspace with cited AI answers and human-reviewed contradiction flags.
All case data is fictional.

## Features
- Evidence vault: upload, SHA-256 seal, read, verify one or all files
- Custody transfers with acknowledgement or rejection
- Case timeline from dated log and chat lines
- Ask the Case: cited answers, abstention, closest passages if the AI is unavailable
- Contradiction review for time, date, quantity and place
- Hash-chained audit log and printable report

## Run

Requires Python 3.11 or 3.12.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
python -m dev.seed
uvicorn app.main:app
```

Open http://localhost:8000. The first upload downloads the search model.

## AI provider

Create `.env`, then start with `uvicorn app.main:app --env-file .env`.

```
LLM_PROVIDER=groq          # or gemini, ollama
GROQ_API_KEY=your-key      # GEMINI_API_KEY for gemini
```

## Limitations
- The demo user dropdown is not authentication. Do not host this publicly.
- Retrieval and answer accuracy have not been measured with real models.
- Scanned documents, images, audio and video are not supported.
- A matching hash shows a file is unchanged, not that it is true.
- Event-order contradictions are not detected.
## Contradiction Hunter
Facts (time, date, place, quantity) are extracted from statements and chat files.
Times, dates and numbers are compared in code, and differing places are judged by the AI.
A time difference of 10 minutes or less is not flagged. A person decides every flag.

## Transfers
Only the current holder can request a transfer. Custody changes only when the receiver
acknowledges it and the file passes its integrity check. A rejection needs a reason.

## Evaluation
Run `python -m eval.eval_contradictions`. Results with Groq (openai/gpt-oss-120b), 29 December 2026:

| Measure | Result |
|---|---|
| Recall (planted contradictions flagged) | 6/6 |
| Precision (flagged pairs that are real) | 6/6 |
| Consistent pairs with no flag | 6/6 |

## Contradiction limitations
- The test set is small: 12 pairs of single sentences. Longer statements may do worse.
- Matching depends on the AI giving the same event the same name, so some conflicts can be missed.
- A flag is a potential inconsistency, not proof that anyone is wrong.
- A tampered statement is left out, but the page does not say so.