
# AI Recruitment Intelligence System — Development Progress

_Last updated: 2026-12-20 · Current phase: **9 — Analytics complete; awaiting go-ahead for Phase 10. Open item from Phase 6 still unresolved (real embedding model unverified).**_

### Phase 9 log (done)

- Added `analytics/{common,pandas_engine,spark_engine,service,loaders}.py`, `schemas/analytics.py`, repo methods `analytics_rows()` / `latest_scores()`, settings `SPARK_MASTER`, `ANALYTICS_TOP_SKILLS`, `pandas` + `pyspark` requirements, CI Java 17 step, `docs/architecture/analytics.md`.
- Reports: candidate pool (top skills, experience buckets, education, status) and per job version (score distribution, confidence mix, mandatory/preferred skill coverage). Unknown experience/score is its own bucket and excluded from statistics (never 0); failed/erased candidates excluded; no identifiers or protected attributes in outputs.
- Engines: `auto` = pandas below `SPARK_ROW_THRESHOLD`, Spark at/above; Spark missing -> pandas result plus visible `warnings`; forced `spark` raises instead of falling back. One Spark session, created lazily and reused; `PYSPARK_PYTHON` forced to the running interpreter (this sandbox hit `PYTHON_VERSION_MISMATCH` with two Pythons installed - the fix is built in).
- Verified: 386 tests pass, ruff + mypy --strict clean. **Spark really ran** (PySpark 4.0.5, Java 21, local mode). Hand-calculated expected numbers (6 rows) match both engines; 1 500 random rows with boundary values and missing data give identical reports from pandas and Spark. Five mutation checks (Spark bucket boundary inclusive, unknown experience as 0, skill duplicates counted, median replaced by mean, unscored shown as 0) are each caught.
- Mistake caught in my own test: a substring check for "age" matched "cover*age*" (same class of error as Phase 4); now compares whole key names. A second test bug (hash collision between fixtures) was also mine.
- **NOT verified:** Spark on Windows (needs Java 17+; `winutils` not needed for these in-memory ops but I could not test it); any real cluster; no JDBC/Mongo read connector (rows are loaded by the app, Spark only aggregates) - at the sizes this app will see, pandas is faster and Spark is mainly the scalable path the brief asked for.
- **Limits:** skill counts cover only taxonomy skills; "coverage" means listed on the resume, not "has the skill"; no HTTP endpoints yet (Phase 11); no time-series/trend reports.

### Phase 8 log (done, with unverified external services)

- **Part A (database layer):** `db/{base,session}.py`, `models/tables.py` (10 tables: roles, users, candidates, jobs, job_versions, candidate_job_matches, evaluation_records, recruitment_events, reports, audit_logs), Alembic (`alembic.ini`, `env.py`, migration `0001`), `repositories/sql_job_repository.py`, `repositories/sql_candidates.py` (candidate, match, audit repos), `stores/mongo_store.py`, `stores/vector_store.py`.
- **Part B (orchestration):** `services/candidate_service.py` (upload → parse → Mongo/Postgres/Qdrant, same-person flagging, retry of failed files, scoring persistence, erasure, retention sweep), real readiness probes (`core/probes.py`, `create_app(settings, probes=None)`; `/health/ready` returns 503 when a service is down and never leaks error text), `ResumeIngestService(is_known=...)` replaces the in-memory `_seen` seam, `engine.candidate_text()` made public so indexing embeds exactly what scoring embeds.
- Rules enforced: identical bytes = one candidate (unique hash, race-safe); same email/phone in another file is **flagged, never merged**; match rows are immutable and idempotent on (candidate, job, job version, embedder, engine version, profile hash); job saves are version-guarded (stale writer gets a conflict); Qdrant payload and audit rows contain ids only (test asserts no name/e-mail/filename); erasure cleans file, Mongo, Qdrant, match evidence first and anonymises the Postgres row **last**, so a partial failure is reported as incomplete and the retention sweep retries; erased matches keep numeric scores only.
- Verified: 370 tests pass, 97% coverage, ruff + mypy --strict clean. The Alembic migration was run on **real PostgreSQL** (embedded `pgserver`) and SQLite: upgrade, zero drift vs the models, downgrade, re-upgrade. The job-service suite and repository contract tests run on in-memory, SQLite and real PostgreSQL. Mutation checks caught: version guard removed, match evidence not cleared, Postgres anonymised before other stores, PII added to audit details, vector erasure skipped. One mutation (DB duplicate lookup disabled) survived because a second guard (`add_if_new`) gives the same result — equivalent, left as defence in depth.
- Bugs found by tests and fixed: a foreign-key violation was being swallowed as a "concurrent duplicate" race; in-memory job repository lacked the version guard (parity); my test compared Mongo timestamps at microsecond precision (Mongo stores milliseconds).
- **NOT verified:** (1) real MongoDB — tested with `mongomock` only, so TTL expiry and index enforcement are unproven; (2) real Qdrant server — tested in local in-process mode; (3) `docker compose` containers never started (no daemon here); (4) migrations/Postgres were tested on embedded PostgreSQL, not the compose `postgres:16` image; (5) no Mongo schema validators (shape enforced by Pydantic only).
- **Limits:** no RBAC on any of this yet (Phase 13); erasure requires the caller to be authorised — nothing enforces that until then; the retention sweep must be scheduled (Phase 11/15) — it does not run by itself; the original resume file is deleted on erasure but backups/logs outside the app are the operator's responsibility; `users`/`roles`/`reports`/`evaluation_records` tables exist but have no repositories until Phases 11–13.

### Phase 7 log (done)

- Added `schemas/ranking.py`, `ranking/{service,explain,compare,export}.py`, `llm/{base,guard}.py` (Ollama + Groq clients, config-driven, keys from env only), `openpyxl` dependency; CI now installs Tesseract + the spaCy model.
- Ranking: standard competition ranks over the whole pool (ties share a rank); filters (score range, skills all/any with alias canonicalisation, min experience/education, confidence, all-mandatory, text search over name/email/skills/titles), sorting (score/name/experience/completeness/mandatory coverage; unknown values always last), pagination. Filters never change ranks and `hidden_by_filters` is always reported. Unscorable resumes get `rank=None`, `needs_review=True` and are not dropped. Stale results (different job id/version) are refused.
- Explanations: deterministic from score evidence (strengths / gaps / unknowns / caution). Optional LLM narrative: at most 10 calls per page, prompt contains only sanitised facts (test proves no name/e-mail), output must pass a guard (no new numbers, no hiring verdicts, no gendered/personal-characteristic words, bounded length, no markup) else the template text is kept and `llm_status` says why; LLM errors never break ranking.
- Comparison (2–5 candidates): rows with best markers, skill matrix (yes/no/unknown), differences. Exports CSV/JSON/XLSX: e-mail omitted by default, formula injection neutralised, job version + embedder + data-limitations included.
- Verified: 264 tests pass (76 new), 97% coverage, ruff + mypy --strict clean. Five mutation checks (formula injection off, contact always exported, tied ranks split, guard ignores invented numbers, unknown experience filtered out) are each caught.
- Self-review findings fixed: two hollow tests of mine (one asserted nothing, one ended in `or True`) hid a real guard gap — "rejecting/rejects" was not blocked; guard regex rewritten and tests now assert. Fixture bug (identical summaries inflating semantic scores) corrected.
- **NOT verified:** the Groq and Ollama clients were tested only against mock HTTP transports (request shape, parsing, error handling, key not leaked) — never against a live service (no access here). The real embedding model from Phase 6 is still unverified (see Phase 6 log; I did not receive the `verify_embeddings.py` output).
- **Limits:** the guard is a keyword/number safety net, not proof of faithfulness; PDF report export is part of the Reports module (Phase 11/14) and is not done; exports and rankings contain personal data and are not yet access-controlled (RBAC arrives in Phase 13); candidates/rankings are in memory until Phase 8.

### Phase 6 log (done, with one open verification item)

- Added `matching/embeddings.py` (Embedder protocol; `SentenceTransformerEmbedder`; deterministic `LexicalEmbedder`; explicit backend choice, no silent fallback), `matching/engine.py` (`HybridMatcher`), `schemas/matching.py` (`MatchResult`/`ComponentResult`), `requirements-ml.txt`, `scripts/verify_embeddings.py`, `docs/architecture/matching.md`, settings `EMBEDDING_BACKEND`.
- Score = weighted average (0–100) over components that have data; unknown/not-applicable components are excluded and weights re-normalised; `completeness`/`confidence`/`unknown_components`/warnings exposed; `total_score=None` when nothing can be scored. Each component has an explanation and resume evidence; results record job id+version, embedder and engine version; `score_many` embeds the job once (cached by job id+version) and candidates in batches.
- Fairness: name, contact details, institution names and demographic lines (gender, DOB, marital status, nationality, …) are never part of candidate text; a test swaps name + gender + DOB lines and asserts identical scores; scores ignore contact/location fields; a property test checks that adding a matching skill never lowers the score.
- Verified: 188 tests pass (45 new), 96% coverage, ruff + mypy --strict clean; four mutation checks (demographics not stripped, unknown scored as 0, zero-match certificates scored 0, name leaking into text) are each caught.
- Design decision found by reading outputs: a candidate listing an irrelevant certificate scored lower than one listing none; certifications are now bonus-only (zero matches = excluded).
- Three of my own test assumptions were wrong and corrected (renormalisation legitimately lowers a total when a perfect component becomes unknown; rounding tolerance; cache-call counting).
- **NOT verified:** this environment blocks Hugging Face and the PyTorch index, so the real `all-MiniLM-L6-v2` model was never loaded. The sentence-transformers wrapper is tested against a fake model (shape, normalisation, batching, error paths) only. Semantic calibration (0.15–0.65) is an untested starting value. **Action for you:** `.\scripts\setup.ps1 -WithML` then `cd backend; .\.venv\Scripts\python ..\scripts\verify_embeddings.py` and send me the output. (The lexical backend correctly FAILS that script's margin check — it only measures shared words.)
- **Other limits:** experience is years vs minimum (no per-skill years yet); title similarity depends on the embedder; weights/formulas are reasonable defaults, not validated against recruiter judgements; Qdrant storage of vectors arrives in Phase 8.

### Phase 5 log (done)

- Added `schemas/job.py` (Job, JobCreate/Update, ScoringWeights, JobSuggestions), `repositories/job_repository.py` (protocol + thread-safe in-memory implementation), `services/job_service.py`, `matching/jd_analysis.py`, `Taxonomy.canonical()`.
- Rules enforced: weights total 100 (default 40/25/20/10/5, plus optional `title` weight at 0); skill names canonicalised via the taxonomy; a skill cannot be both mandatory and preferred; min ≤ max experience; every edit bumps `version` and stores the previous version (`history`, `get_version`) so Phase 6 can record which job version a match used; optimistic concurrency via `expected_version`; archived jobs are read-only; delete is a soft delete that keeps history; list filters (status, text, type, skill) with bounded pagination. No auto-reject threshold exists in the model.
- Description analysis only *suggests* mandatory/preferred skills, experience (incl. ranges), education level, employment type and remote flag; skills whose status is unclear come back as `unclassified_skills` instead of being guessed; benefits/perks sections are ignored; "hybrid" is not treated as remote.
- Verified: 143 tests pass (38 new), 96% coverage, ruff + mypy --strict clean. Mutation checks (weights unchecked; history dropped) are caught.
- Bugs found by my own tests/inspection and fixed: partial update stored `weights` as a raw dict; short bullets such as "- Strong Python and SQL" were mistaken for headings (dropping required skills); one "preferred" cue coloured a whole paragraph; "Docker-themed mugs" in Benefits was suggested as a skill.
- **Limits:** jobs are in memory until Phase 8 (restart loses them); no HTTP endpoints until Phase 11; description analysis is rule-based, English-only, and was tuned on 2–3 synthetic job posts — treat its output as a starting point. Embeddings for job descriptions arrive with Qdrant in Phase 6/8.

### Phase 4 log (done)

- Added `schemas/parsed_resume.py` (unknown-aware profile; no protected-attribute fields), `nlp/{normalizer,sections,taxonomy,contact,experience,education,entities,parser}.py`, `nlp/data/skills.json` (≈115 skills with aliases and categories incl. soft skills), `DEFAULT_PHONE_REGION` setting.
- Fixes to legacy behaviour: token-boundary skill matching (no more `java`⊂`javascript`, `sql`⊂`mysql`, `git`⊂`github`); `C++`/`C#`/`.NET`/`Node.js` preserved; ambiguous skills (`R`, `C`, `Go`, `Spring`…) need list/skills-section context; experience from dated jobs (union, overlaps once) with the candidate's own "N years" claim kept separately; unknown experience/education is `None`, not 0/"Unknown"; education short forms (`MS`, `BE`…) only accepted inside an education section; phone numbers validated (`phonenumbers`), invalid ones are not turned into E.164; name from header rules first, spaCy PERSON only as flagged fallback.
- Every skill carries evidence (first line, mention count, whether it was in the skills section) for later explainability.
- Verified: 105 tests pass (39 new), 95% coverage of non-legacy code, ruff + mypy --strict clean. Six differently formatted synthetic resumes (standard, ALL-CAPS/table, free-form, minimal, fresher with overlapping/future dates, look-alike skills) checked field by field; PDF, DOCX and scanned-PDF → profile pipeline tested. Mutation checks re-introducing two legacy bugs (substring matching; unknown experience = 0) are caught by tests.
- A test of mine found its own expected value wrong, and checking it exposed a real under-count (month-precision end dates were exclusive); fixed by making them inclusive.
- **Limits (be aware):** accuracy was measured on 6 synthetic layouts I wrote, not on real resumes — expect misses on unusual formats (multi-column PDFs read in the wrong order, titles/companies in non-English or unusual orderings, projects without clear titles). Company/title splitting is heuristic. Skill coverage is only what is in `skills.json`. English only. An annotated sample of real (consented, anonymised) resumes would let me measure precision/recall properly. LLM-based extraction fallback is deliberately deferred to the agent phase (Phase 10) and will only ever *suggest* values.

### Phase 3 log (done)

- Added `resume/validation.py` (extension allow-list, size cap, magic bytes, DOCX structure + zip-bomb/executable checks, safe filenames), `resume/storage.py` (content-addressed `<sha256[:2]>/<sha256>.<ext>`, atomic writes, 0600 perms, delete for retention), `resume/extractors.py` (per-page PyMuPDF → pdfplumber → Tesseract OCR; DOCX body, tables and headers), `resume/service.py` (validate → hash → dedupe → extract → store; bulk upload continues past bad files), `schemas/resume.py`.
- Behaviour changes vs legacy: failures raise/return explicit errors instead of an empty string; OCR is per page (mixed digital/scanned PDFs work); OCR confidence is recorded and low confidence flags `needs_review`; Poppler is no longer needed (PyMuPDF renders pages); file names never touch the filesystem path; duplicates are by SHA-256, not filename.
- Verified: 66 tests pass (47 new, incl. real Tesseract OCR on synthetic scanned/mixed PDFs); 95% coverage of non-legacy code; ruff and mypy --strict clean. Mutation checks (removing the PDF magic check; disabling sparse-page detection) made tests fail as expected.
- **Limits:** OCR tested on clean synthetic images only; real-world scans, rotated pages and multi-column layouts are not yet covered. Dedupe state is in memory + on disk until the DB arrives in Phase 8 (`ResumeIngestService._seen` is the seam). No HTTP upload endpoint yet (Phase 11). `.doc`/images are not supported.

### Phase 2 log (done)

- Defaults assumed because the open decisions were not answered: Docker Desktop, `LLM_PROVIDER=none` by default (Ollama/Groq selectable), English-only, Streamlit kept as legacy. **Please confirm or correct.**
- Added: Pydantic Settings (no secrets in code; production demands a 32+ char JWT secret), JSON/plain logging, typed errors + one error envelope, `/api/v1/health/live|ready`, CORS, pytest/ruff/mypy config, `docker-compose.yml` (Postgres 16, Mongo 7, Qdrant), `.env.example`, CI workflow, `scripts/setup.ps1`, Dockerfile, README.
- Legacy code copied unchanged to `backend/app/legacy/` except the hard-coded DB password (removed).
- Verified: 19 tests pass on Python 3.12; ruff and mypy --strict clean; uvicorn boots and serves `/health/ready` and `/docs`; `docker compose config` validates and refuses to start without `POSTGRES_PASSWORD`.
- **Not verified:** containers were not started (no Docker daemon in this environment) and `setup.ps1` was not run on Windows. `/health/ready` reports services as `not_configured` until Phase 8.

## Phase status

| #  | Phase                                        | Status                                                                |
| -- | -------------------------------------------- | --------------------------------------------------------------------- |
| 1  | Existing project audit & architecture design | **Done — awaiting approval**                                   |
| 2  | Project setup & environment configuration    | **Done** (see log above)                                        |
| 3  | Resume upload & document extraction          | **Done** (see log above)                                        |
| 4  | Resume parsing & NLP                         | **Done** (see log above)                                        |
| 5  | Job description management                   | **Done** (see log above)                                        |
| 6  | AI-based candidate matching                  | **Done** except real-model verification (see log)               |
| 7  | Candidate ranking & explainability           | **Done** (see log; LLM clients mock-tested only)                |
| 8  | MongoDB + PostgreSQL (+ Qdrant) integration  | **Done** except real Mongo/Qdrant/Docker verification (see log) |
| 9  | Apache Spark analytics                       | **Done** (Spark verified on Linux only)                         |
| 10 | Multi-agent system (LangGraph)               | Not started                                                           |
| 11 | FastAPI integration                          | Not started                                                           |
| 12 | React dashboard                              | Not started                                                           |
| 13 | Authentication & security                    | Not started                                                           |
| 14 | Testing, optimization, QA                    | Not started                                                           |
| 15 | Docker deployment & final docs               | Not started                                                           |

---

## 1. Inventory of `Recruitment_AI-main.zip` (919 lines of Python, 11 files)

```
Recruitment_AI-main/
├── .gitignore                  8 lines
├── config.py                  34   settings + skill list + score constants
├── dashboard/app.py          279   Streamlit UI that also runs the whole pipeline
└── modules/
    ├── __init__.py             0
    ├── pdf_extractor.py       87   pdfplumber → PyPDF2 → OCR; regex email/phone
    ├── data_cleaner.py        76   text cleaning, experience years, education level
    ├── nlp_processor.py       65   spaCy NER name/orgs, keyword skill match
    ├── candidate_ranker.py    89   additive score: skills + experience + education
    ├── mongo_handler.py       57   pymongo upsert/fetch
    ├── sql_handler.py        119   psycopg2 tables + rankings + skill frequency
    └── spark_analyzer.py     105   PySpark skill/experience aggregation
```

**Not in the ZIP:** `main.py` (the dashboard refers to it), `requirements.txt`, README, tests, `.env`/`.env.example`, sample data, Docker files, CI.

## 2. Existing architecture

Linear batch pipeline, driven from the Streamlit sidebar:

```
PDF upload → temp_resumes/ → pdf_extractor → data_cleaner → nlp_processor
          → mongo_handler (upsert by filename)
          → spark_analyzer (skill frequency)
          → candidate_ranker (one global score)
          → sql_handler (DELETE all, re-insert) → Streamlit reads Postgres
```

Single job-less ranking, single process, synchronous, no API layer, no auth.

## 3. What works (by reading the code — nothing was executed in this audit)

- Extraction cascade pdfplumber → PyPDF2 → Tesseract OCR is sound and is the right shape to keep.
- Mongo upsert-by-key idea; Postgres schema creation; explicit Spark schema to survive None values; skill explode + groupBy.
- Dashboard UX ideas worth keeping: skill multiselect filter, min-experience slider, card/table toggle, score bars, matched/missing skill badges, scatter and bar charts.

## 4. Problems found

**Security / compliance**

1. `config.py` contains a hard-coded Postgres password (`PG_PASSWORD`). `load_dotenv()` is called but nothing reads the environment. **That password should be treated as exposed and rotated.**
2. `file.name` from the uploader is joined into a path without sanitising (path-traversal risk); no size/type/magic-byte validation; `.endswith(".pdf")` is case-sensitive.
3. Full raw resume text (PII) is stored with no access control, retention or deletion.
4. No authentication, roles, audit log, or rate limiting.

**Correctness / fairness**
5. Missing data is scored as negative: experience defaults to `0`, education to `Unknown` (scored 5). Violates "unknown ≠ negative".
6. Ranker adds 5 points for every skill the job did not ask for, so keyword-stuffed resumes win. Score is unbounded; the dashboard assumes a maximum of 200.
7. Ranking is not per job. Weights are a module constant; there is no job entity at all.
8. Skill matching is substring-based: `java` matches `javascript`, `sql` matches `mysql`/`postgresql`, `git` matches `github`. Only 36 hard-coded skills, no aliases, no soft skills.
9. `clean_text` strips `+ # .` so `C++`, `C#`, `.NET`, `Node.js` are destroyed before skill matching.
10. Education detection is substring-based (`mba`, `msc`, `b.e` match inside other words) and only returns the first tier found.
11. Experience is only read from the phrase "N years of experience"; real employment dates are ignored. No parsing of titles, employers, projects, certifications, languages, location.
12. Name extraction takes the first spaCy PERSON in the first 500 chars (often a reference or a company), falling back to the first line, which may be an address or heading.
13. Phone regex is India-only; email regex is loose.

**Data / architecture**
14. `insert_rankings` and `insert_skill_frequency` run `DELETE FROM …` on every run, so history is destroyed.
15. Duplicate detection is by filename only (same person, different filename → duplicate; different person, same filename → overwrite).
16. New `MongoClient`/psycopg2 connection per call; no pooling; no migrations or indexes; skills stored as JSON in a TEXT column.
17. Spark is started (≈15 s) inside a Streamlit button click to count skills over a handful of resumes — overkill for that size; the configured Mongo connector URI is never used because data is passed in as a Python list. Requires a local JVM.
18. `filter_candidates` uses "any skill", while the dashboard filter uses "all".
19. `sys.path.insert` hacks, `print()` instead of logging, bare `except Exception` that returns empty strings (a failed parse looks like a blank resume), `datetime.utcnow()` deprecated, PyPDF2 is deprecated (successor: `pypdf`), spaCy model loaded at import time.
20. No DOCX support, no tests, no dependency pinning.

## 5. Reuse decision per existing module

| Module                  | Decision                                | What happens to it                                                                                                                                                                                               |
| ----------------------- | --------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pdf_extractor.py`    | **Refactor & keep**               | Cascade logic kept; becomes `resume/extractors/` (PyMuPDF primary, pdfplumber for tables, OCR fallback, add DOCX). Failures raise typed errors instead of returning `""`.                                    |
| `data_cleaner.py`     | **Refactor & keep**               | Split into `nlp/normalizer.py` (keeps `C++`, `C#`, `.NET`) and `nlp/experience.py` (date-range parsing; `None` when unknown).                                                                        |
| `nlp_processor.py`    | **Refactor & keep**               | Skill extraction becomes a taxonomy with aliases and word-boundary matching; spaCy NER kept for name/org with validation and confidence.                                                                         |
| `candidate_ranker.py` | **Replace logic, keep idea**      | Becomes the hybrid matching engine (0–100, weights per job, unknown handled explicitly, evidence per component). Old scorer is kept behind a `legacy_score()` function for comparison until Phase 7 sign-off. |
| `mongo_handler.py`    | **Refactor & keep**               | Becomes a repository with one pooled client, content-hash unique index, TTL/retention fields.                                                                                                                    |
| `sql_handler.py`      | **Replace**                       | SQLAlchemy 2 models + Alembic. Old three tables map to `candidate_job_matches` / analytics queries. No more DELETE-on-run.                                                                                     |
| `spark_analyzer.py`   | **Keep & extend**                 | Becomes `analytics/spark/` jobs; a pandas path is used below a row threshold, Spark above it.                                                                                                                  |
| `config.py`           | **Replace**                       | Pydantic Settings from env; skill list moves into a data file.                                                                                                                                                   |
| `dashboard/app.py`    | **Keep as legacy until Phase 12** | Retired once React reaches parity. Its UX is the checklist for parity.                                                                                                                                           |

**Migration plan:** (a) `scripts/migrate_legacy.py` reads existing Mongo `resumes` and Postgres `candidate_rank`, writes into the new schemas, marks `source="legacy"`, never deletes the old data; (b) old modules stay importable under `legacy/` until Phase 14; (c) parity test: same synthetic resumes through old and new pipelines, differences reported and explained.

## 6. Target architecture

```
React (Vite, TS, Tailwind, Recharts)
        │  REST /api/v1, JWT
FastAPI ── services ── repositories ──► PostgreSQL (jobs, matches, users, audit, evaluations)
   │          │                    ├──► MongoDB    (resume docs, extracted profiles)
   │          │                    └──► Qdrant     (resume + job embeddings)
   │          ├─ resume/   extraction, OCR, validation, dedupe
   │          ├─ nlp/      normalise, entities, skills taxonomy
   │          ├─ matching/ hybrid scorer (exact + semantic + exp + edu + cert + title)
   │          ├─ ranking/  per-job ordering, filters, comparison, explanations
   │          ├─ agents/   LangGraph orchestrator + 8 agents, Pydantic I/O
   │          ├─ analytics/ pandas for small data, PySpark for large
   │          ├─ reports/  PDF / XLSX / CSV / JSON
   │          └─ security/ JWT, RBAC, rate limit, audit, retention
   └── LLM provider interface: Groq | Ollama (config-selected; no keys in code)
Long jobs (bulk upload, Spark, agent runs) run as background tasks with status polling.
```

Design rules applied everywhere: LLM output is validated against Pydantic schemas and never overwrites verified candidate fields (stored as separate `suggested_*`); AI never auto-rejects; matching ignores protected attributes (name, photo, age, gender etc. are never features); unknown fields are excluded from the weighted denominator and shown as "unknown".

## 7. Phase-by-phase plan

Every phase: state objective → list files → implement complete code → run tests → fix → update this file and the README → stop at a checkpoint.

| Phase | Deliverables                                                                                                                                                                               | Exit criteria                                                                       |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------- |
| 2     | Repo skeleton, `pyproject`/requirements (Py 3.12), Pydantic Settings, `.env.example`, logging, docker-compose for Postgres/Mongo/Qdrant, pytest + CI skeleton, PowerShell setup script | `pytest` green; app config loads; services start                                  |
| 3     | PDF/DOCX/OCR extraction, upload validation (type, magic bytes, size, safe names), SHA-256 dedupe, secure storage, status model                                                             | Tests on synthetic PDFs/DOCX/scanned image                                          |
| 4     | Normaliser, skills taxonomy + aliases, entities (name/contact/edu/cert/employment/projects/languages), unknown-aware schema                                                                | Field-level accuracy tests on synthetic resumes                                     |
| 5     | Job model + CRUD, mandatory/preferred skills, per-job weights, archive                                                                                                                     | CRUD + validation tests                                                             |
| 6     | Hybrid matcher with sentence-transformers, score breakdown + evidence                                                                                                                      | Deterministic tests; weight-sum validation                                          |
| 7     | Ranking, filters, sorting, comparison, explanations, exports                                                                                                                               | Ranking tests incl. unknown-data and fairness checks                                |
| 8     | SQLAlchemy models, Alembic migrations, Mongo repository + indexes, Qdrant collections, history retention                                                                                   | DB tests (Postgres/Mongo in Docker; SQLite/mongomock/Qdrant-local fallbacks for CI) |
| 9     | PySpark analytics + pandas fallback + threshold                                                                                                                                            | Same results from both paths on a test dataset                                      |
| 10    | LangGraph orchestrator, 8 agents, validation gate                                                                                                                                          | Workflow tests with a fake LLM; Groq/Ollama adapters                                |
| 11    | `/api/v1/*` routers, schemas, pagination, errors, health, Swagger                                                                                                                        | API tests                                                                           |
| 12    | 16 React pages, charts, tables, states                                                                                                                                                     | Component tests + Playwright E2E                                                    |
| 13    | JWT, RBAC, rate limiting, audit log, retention/deletion                                                                                                                                    | Security tests                                                                      |
| 14    | Coverage gaps, performance, accessibility pass, legacy parity report                                                                                                                       | Coverage report; all green                                                          |
| 15    | Dockerfiles, compose, GitHub Actions, final docs, demo walkthrough, sample dataset                                                                                                         | Clean-machine run on Windows via documented commands                                |

## 8. Initial directory structure

```
AI-RECRUITMENT-INTELLIGENCE-SYSTEM/
├── backend/
│   ├── app/
│   │   ├── api/v1/            # routers per resource
│   │   ├── core/              # settings, logging, errors
│   │   ├── db/                # engines, sessions, mongo/qdrant clients
│   │   ├── models/            # SQLAlchemy
│   │   ├── schemas/           # Pydantic
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── resume/            # extractors, validation, storage, dedupe
│   │   ├── nlp/               # normalizer, entities, taxonomy
│   │   ├── matching/
│   │   ├── ranking/
│   │   ├── agents/            # graph.py, orchestrator, one file per agent
│   │   ├── analytics/         # pandas + spark/
│   │   ├── reports/
│   │   ├── security/
│   │   └── legacy/            # original modules, frozen, until Phase 14
│   ├── tests/{unit,integration,api,security,agents,fixtures}
│   ├── alembic/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/ (src/{components,pages,layouts,hooks,services,types,utils}, public, package.json, Dockerfile)
├── infrastructure/{docker,scripts}
├── data/samples/              # synthetic only
├── docs/{architecture,api,development}
├── scripts/                   # setup.ps1, migrate_legacy.py, seed_demo.py
├── docker-compose.yml  .env.example  .gitignore  README.md  PROGRESS.md
```

The only deviation from the suggested structure is the extra `backend/app/legacy/` folder.

## 9. Open decisions (need the owner's input)

1. **Postgres password rotation** — confirm the old one is rotated.
2. **Docker Desktop** available on the Windows machine? (needed for Postgres/Mongo/Qdrant; otherwise native installs.)
3. **Java 17** for PySpark on Windows, plus `winutils`/`HADOOP_HOME` — OK to document and script?
4. **LLM**: Groq API key available, or start with Ollama only? Which Ollama model (e.g. `llama3.1:8b`)?
5. **Tesseract** and **Poppler** install on Windows — OK to document?
6. **Resume language scope**: English only for v1?
7. **Streamlit dashboard**: keep running in parallel until React parity (recommended), or drop now?
