# AI Recruitment Intelligence System

Recruiter-assist platform: resume parsing, job-specific explainable matching, ranking, analytics, reports.
AI output is advisory only - it never rejects a candidate or makes a hiring decision.

> **Status:** Phase 7 of 15 complete (candidate ranking & explainability). Phase 6 real embedding-model verification passed in WSL/Linux. Phase 8 has not started. Semantic calibration remains provisional. See `PROGRESS.md`.

## Quick start (Windows PowerShell)

```powershell
# 1. Prerequisites: Python 3.12 (py launcher), Docker Desktop, Git
.\scripts\setup.ps1                      # creates .env, venv, installs deps, runs tests
notepad .env                             # set POSTGRES_PASSWORD (and optionally JWT_SECRET_KEY)
docker compose up -d                     # Postgres, MongoDB, Qdrant
cd backend
.\.venv\Scripts\uvicorn app.main:app --reload
# API docs: http://localhost:8000/docs   Health: http://localhost:8000/api/v1/health/live
```

Run tests / lint:

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\ruff check .
.\.venv\Scripts\mypy app
```

## OCR on Windows (scanned PDFs)
Install Tesseract (UB Mannheim build), then make sure it is on `PATH`:

```powershell
winget install --id UB-Mannheim.TesseractOCR
tesseract --version        # open a NEW terminal first
```
Poppler is **not** required: pages are rendered by PyMuPDF. Without Tesseract, digital PDFs and DOCX still work;
scanned pages produce an explicit error/warning, never a silent blank resume.

## Resume parsing rules (Phase 4)
- Output is a `ParsedResume`. Anything not found is **unknown** (`None`/empty, listed in `unknown_fields`), never 0.
- Skills come from `backend/app/nlp/data/skills.json` (edit it to add skills/aliases). Matching is token-aware:
  `java` != `javascript`, `sql` != `mysql`, `git` != `github`; `C++`, `C#`, `.NET`, `Node.js` are kept.
  Ambiguous skills (`R`, `C`, `Go`, `Spring`...) only count inside a skills section or a comma/pipe list.
- Experience is computed from dated jobs (overlaps merged, month-precision end dates inclusive, year-only dates
  mid-year, "present" = today). The candidate's own claim ("6+ years") is stored separately.
- Phone numbers are validated with `phonenumbers`; `DEFAULT_PHONE_REGION` (default `IN`) resolves numbers without a country code.
- No age, gender, photo or other protected attribute is extracted or modelled.

## Jobs (Phase 5)
- A job has mandatory/preferred skills (canonicalised: `Postgres` = `postgresql`), experience range, minimum education,
  location/remote, employment type and **its own scoring weights**, which must total 100
  (default: skills 40, semantic 25, experience 20, education 10, certifications 5, title 0).
- Every edit creates a new version and keeps the previous one, so a past evaluation can be reproduced against the exact
  job it was scored on. Archived jobs are read-only; delete is a soft delete.
- `analyze_job_text()` *suggests* requirements from pasted descriptions. Nothing is applied until a recruiter confirms.
- Until Phase 8 jobs are stored in memory (`InMemoryJobRepository`); the SQLAlchemy repository replaces it behind the same interface.

## Configuration
All settings come from environment variables / `.env` (see `.env.example`). No secrets live in code.
In `production`, a JWT secret of 32+ characters is mandatory. `LLM_PROVIDER` is `none`, `ollama` or `groq`.

## Semantic embeddings (Phase 6)

The default embedding backend is `sentence-transformers`, using
`sentence-transformers/all-MiniLM-L6-v2`. Real pretrained-model verification passed
in WSL/Linux on CPU: related-description minimum similarity 0.532, unrelated-description
maximum similarity 0.068, separation margin 0.464.

On this machine, Windows native PyTorch loading is blocked by Application Control.
Use the verified WSL/Linux `.venv-linux` environment for real-model execution.
The lexical backend is a non-semantic alternative, not a substitute for neural embeddings.

The current semantic calibration range (0.15–0.65) is provisional and must be
validated against recruiter-labelled examples before production use.

## Layout
`backend/app/{api,core,db,models,schemas,repositories,services,resume,nlp,matching,ranking,agents,analytics,reports,security}`,
`backend/app/legacy` (original code, frozen), `frontend/`, `infrastructure/`, `docs/`, `scripts/`.

## Legacy application
The original Streamlit prototype is preserved in `backend/app/legacy/` until the React dashboard reaches parity.
Its hard-coded database password was removed; rotate it.
