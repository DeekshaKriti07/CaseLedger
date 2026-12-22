# Product Requirements Document: CaseLedger

| Field | Value |
|---|---|
| Version | 2.0 (draft) |
| Date | 22 December 2026 |
| Status | For team review |
| Team | 3 contributors |
| Effort | 20 days, 2 hours per person per day (about 120 hours) |

## 1. Overview

CaseLedger is a web workspace for one fictional case, a warehouse theft. Each file moves through **Submit → Seal → Transfer → Analyze**. It combines four problem statements:

| Problem statement | Capability |
|---|---|
| EvidenceChain | Tamper-evident vault and audit log |
| ProofTrack | Role-based custody handover and report |
| ForensicQuery | Question answering with citations and abstention |
| Contradiction Hunter | Inconsistency detection with human review |

## 2. Problem statement

Files can be altered without notice, handovers can go unrecorded, facts are slow to find across documents, and conflicting accounts are easy to miss.

## 3. Goals and non-goals

**Goals**
1. Detect changes to any uploaded file.
2. Record every custody change with sender, receiver, reason and time.
3. Answer questions only from case documents, with verifiable quotes.
4. Surface potential inconsistencies for a person to decide.
5. Keep tampered files out of all AI processing.

**Non-goals:** real case data, legal admissibility, deciding guilt, production authentication, multi-case management, deployment at scale.

## 4. Users and permissions

| Action | Investigator | Custodian | Auditor |
|---|:-:|:-:|:-:|
| Upload evidence | Yes | No | No |
| Verify a file | Yes | Yes | Yes |
| Request a transfer (as current holder) | Yes | No | No |
| Acknowledge or reject a transfer | No | Yes | No |
| Ask the case | Yes | Yes | No |
| Run contradictions and decide flags | Yes | No | No |
| View audit log and reports | No | No | Yes |

Permissions are enforced on the server, not only hidden in the interface.

## 5. User stories

- As an investigator, I want each upload sealed with a hash so that later changes are visible.
- As an investigator, I want cited answers so that I can check them against the source.
- As a custodian, I want to acknowledge a handover so that custody is never assumed.
- As an auditor, I want an unbroken history so that I can review who did what.

## 6. Functional requirements

Priority: M = must, S = should, C = could.

### 6.1 Evidence Vault (Person 1)
| ID | Requirement | P |
|---|---|:-:|
| V1 | Accept `.txt`, `.pdf`, `.docx` with type `statement`, `log`, `chat` or `report`; reject others | M |
| V2 | Stream SHA-256 and store it with holder, uploader and time | M |
| V3 | Verify on demand and report MATCH or FAILED | M |
| V4 | Also compare against the hash in the upload log entry | S |
| V5 | Show a custody timeline per file | S |

### 6.2 Custody transfers (Person 2)
| ID | Requirement | P |
|---|---|:-:|
| T1 | Only the current holder can request | M |
| T2 | A request is PENDING and does not change the holder | M |
| T3 | Only the receiver can acknowledge; the hash is verified on receipt | M |
| T4 | The receiver can reject with a reason | M |
| T5 | One pending request per file | M |
| T6 | Printable custody and audit report | S |

### 6.3 Ask the Case (Person 1)
| ID | Requirement | P |
|---|---|:-:|
| Q1 | Chunk logs and chats by lines; statements and reports by about 200 words, 40 overlap | M |
| Q2 | Hybrid retrieval: dense and BM25 merged with reciprocal rank fusion | M |
| Q3 | Run the integrity gate before any model call | M |
| Q4 | Validate structured output; retry once | M |
| Q5 | Accept only quotes found word for word in the cited chunk | M |
| Q6 | Abstain on weak retrieval, unanswerable result or no valid quote | M |
| Q7 | Show document, location, excerpt, hash and holder | M |
| Q8 | Cross-encoder reranking | C |

### 6.4 Contradiction Hunter (Person 2)
| ID | Requirement | P |
|---|---|:-:|
| C1 | Extract facts (time, date, place, quantity, sequence) with exact excerpts | M |
| C2 | Extract from statements and the chat export | M |
| C3 | Normalise values in code | M |
| C4 | Compare time (10-minute tolerance), date and quantity by rule | M |
| C5 | Judge place in one batched model call | M |
| C6 | Judge sequence in the same call | S |
| C7 | Show both excerpts; reviewer chooses Dismiss, Confirm or Follow-up | M |

### 6.5 Trust layer and platform (Person 3)
| ID | Requirement | P |
|---|---|:-:|
| P1 | Append-only, hash-chained audit log with chain verification | M |
| P2 | Integrity gate used by both AI modules | M |
| P3 | Synthetic case with six planted contradictions and an answer key | M |
| P4 | One-command evaluation harness | M |
| P5 | Tamper demo script and seeded database | M |
| P6 | Dashboard | C |

## 7. Acceptance criteria

| Ref | Criterion |
|---|---|
| V3 | Changing one byte gives FAILED; restoring the content gives MATCH |
| T2 | The holder is unchanged until acknowledgement |
| T3 | A user other than the receiver cannot acknowledge |
| Q5 | Every displayed quote is a substring of its source chunk |
| Q6 | An uncovered question returns "Insufficient evidence" |
| C3 | "10:15 pm" and "22:15" are treated as equal |
| C7 | Every flag reads "Potential inconsistency, needs human review." |
| P1 | Editing any log row makes chain verification fail |
| P2 | A tampered file is never cited or compared, and the reason is shown |

## 8. Data model

| Table | Columns |
|---|---|
| `users` | id, name, role |
| `evidence` | id, case_id, filename, doc_type, path, sha256, holder, uploaded_by, created_at |
| `audit_log` | id, ts, action, user, evidence_id, details_json, prev_hash, entry_hash |
| `transfers` | id, evidence_id, from_user, to_user, reason, status, created_at, resolved_at |
| `chunks` | id, evidence_id, location, text |
| `facts` | id, evidence_id, subject, type, value, norm_value, excerpt |
| `flags` | id, fact_a, fact_b, reason, severity, source, decision, decided_by |

`entry_hash = SHA256(prev_hash + canonical_json(entry_fields))`; the first `prev_hash` is `GENESIS`.

**Audit actions:** `EVIDENCE_UPLOADED`, `INTEGRITY_VERIFIED`, `INTEGRITY_FAILED`, `TRANSFER_REQUESTED`, `TRANSFER_ACKNOWLEDGED`, `TRANSFER_REJECTED`, `AI_QUERY`, `AI_ABSTAINED`, `CONTRADICTIONS_RUN`, `FLAG_DECISION`, `REPORT_GENERATED`.

## 9. Non-functional requirements

| Area | Requirement |
|---|---|
| Simplicity | Python, no build step, no vector database |
| Hardware | Runs on a CPU-only laptop |
| Security | Keys in `.env`; parameterised SQL; document text treated as untrusted |
| Reliability | Model failures show an error, not a false abstention |
| Cost | Free tiers; cache model results |
| Accessibility | Keyboard usable; status shown in text as well as colour |
| Reproducibility | Time and quantity comparisons are deterministic |

## 10. Responsible AI

- A matching hash shows a file is unchanged since upload, not that it is true.
- The interface never calls anyone lying, guilty or a suspect.
- AI output is advisory; a person decides.
- AI queries and reviewer decisions are logged.
- Only synthetic data is used.

## 11. Success metrics

| Metric | Target |
|---|---|
| Correct source in top 5 (15 questions) | ≥ 85% |
| Valid citation quotes | 100% |
| Abstention (10 unanswerable) | ≥ 80% |
| Tampered files blocked (3) | 100% |
| Contradiction recall (6 planted) | ≥ 5 of 6 |
| Consistent pairs not flagged (6) | ≥ 5 of 6 |
| Tampered audit log detected | Pass |

## 12. Milestones

| Days | Phase | Exit criterion |
|---|---|---|
| 1–5 | Foundations | Upload, verify, chunk, retrieve and extract work independently |
| 6–10 | Core features | Citations, abstention, contradictions, transfers and audit chain work |
| 11–15 | Integration | Full demo runs; evaluation numbers produced |
| 16–20 | Hardening | Feature freeze on day 17; rehearsal and submission |

## 13. Risks

| Risk | Mitigation |
|---|---|
| Free-tier limits | Cache; keep a backup provider |
| Skeleton or data late | Stubs on day 1, data on day 2 |
| Model returns invalid output | Schema validation and one retry |
| Inconsistent subject names cause false flags | Tune extraction wording first |
| Schedule slip | Cut in order: dashboard, report styling, sequence judge, excerpt styling |

**Never cut:** hashing, verification, audit chain, abstention, citation check, integrity gate, tamper demo.

## 14. Demo scenario

1. Upload the case files; hashes appear.
2. Transfer a file to the custodian, who acknowledges.
3. Ask "Who entered the warehouse after 10 PM?" and get a cited answer.
4. Ask an uncovered question; the system abstains.
5. Review two different arrival times side by side.
6. Edit a file: Verify turns red and the AI refuses it. Then edit a log row to show the broken chain.

## 15. Proposed changes to the original plan

These need team approval: Gemini free tier instead of Claude; reranking (Q8); upload-log check (V4); fact extraction from chat (C2); the second tamper step in the demo.

## 16. Future work

OCR, audio and video ingestion; signed audit entries and an external anchor; real authentication; multiple cases.
