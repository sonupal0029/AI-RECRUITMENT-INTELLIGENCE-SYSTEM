
# AI Recruitment Intelligence System — Development Progress

_Last updated: 2026-12-26 · **ALL 15 PHASES BUILT.** Read `docs/RELEASE_NOTES.md` for the verified / not-verified list. Still open for the owner: run the Docker stack, run `verify_embeddings.py`, real Mongo/Qdrant, Windows scripts, restore test, pen test._

### Phase 15 log (done; Docker never run - no daemon here)

- Added: `backend/Dockerfile` (tesseract, optional Java/ML build args, spaCy model, non-root, healthcheck) + `docker-entrypoint.sh` (migrations with retry, then server), `frontend/Dockerfile` + `nginx.conf` (SPA, `/api` proxy, security headers, CSP), `.dockerignore` files, `docker-compose.yml` extended with `api` and `web` under `--profile app` (databases-only default kept; only web published, on 127.0.0.1), `scripts/{docker_up,backup}.ps1`, `scripts/seed_demo.py`, `scripts/make_samples.py`, `data/samples/` (11 synthetic resumes + job), docs `DEPLOYMENT, OPERATIONS, USER_GUIDE, DEMO, RELEASE_NOTES`, README restructured, CI jobs `docker` (build) and `e2e`. `mongomock` removed from production requirements (tests only).
- Verified here: `docker compose config` valid with and without `--profile app`, and refuses to start without `POSTGRES_PASSWORD`/`JWT_SECRET_KEY`; API starts in production mode with unreachable services and answers live 200 / ready 503 / docs 404 with security headers; entrypoint syntax checked and exec path run; web build stage reproduced from a clean copy (npm ci + build); the same CSP as nginx is served by the e2e server and all 14 browser tests pass with no CSP violations; `seed_demo.py` run against the real API (found and fixed my own bug in it; idempotent on re-run; wrong password reported cleanly); backend 670 tests pass, ruff and format clean.
- **NOT verified:** no image built, no container started; PowerShell scripts never run (no PowerShell here); backup and restore never run; nginx config never loaded by nginx; real Mongo/Qdrant; default Docker stack uses the offline `lexical` embedder (real model needs `WITH_ML=true`, unverified).

### Phase 14 Part B log (done)

- Added `scripts/e2e_server.py` (real FastAPI + built UI on one origin, test-double databases, seeded synthetic data and users), Playwright suite `frontend/e2e/` (14 tests: workflow 8, axe accessibility 2, keyboard 3, responsive 1), `npm run test:e2e`, CI `e2e` job (not yet run on GitHub), `docs/development/frontend-qa.md`. A real Chrome (158) was available in the sandbox, so for the first time the UI ran against the real backend in a real browser.
- Confirmed in the browser: generic sign-in failure; session restore from the HttpOnly/SameSite=Strict cookie (path `/api/v1/auth`), no JWT in storage; upload, match, rank, explain; unscored never 0; contact hidden until requested; viewer gets 403 from the server on admin routes; sign-out; keyboard-only sign-in.
- First axe audit (WCAG A/AA + best practice, all 19 screens) found 27 issues; all fixed: banner outside landmarks, `<button>` inside links (new `LinkButton`), empty table headers, no skip link, lost input focus ring (global `:focus-visible`), sidebar made every page overflow on a phone (stacks below 768 px), hidden text inside tables caused sideways scroll, grid children missing `min-w-0`, scroll regions not keyboard-focusable, unreadable skill chart (horizontal bars above 8 labels). Five fixes were deliberately broken and each was caught by a test. Unit tests: 79 pass (3 updated: Edit/View ranking are links now); tsc clean; build ok (main 333 kB, Analytics lazy 418 kB).
- **NOT verified:** only headless Chrome on Linux (no Firefox/Safari/Edge/Windows/real phone); no screen-reader or zoom/high-contrast testing, so no WCAG conformance claim; databases are test doubles (real Mongo/Qdrant/Postgres/Docker still never run); forced-password-change, session expiry mid-use and corrupt-file upload not driven in the browser; charts eyeballed on desktop only; no performance profiling on large data; CI e2e job untested.

### Phase 14 Part A log (done; Part B = frontend QA/accessibility/E2E pending)

- Added: `app/migration/legacy.py` + `python -m app.cli migrate-legacy` (read-only legacy Mongo import; dry run by default; `--apply` to write), `CandidateService.import_record`, `app/migration/parity.py` + `scripts/legacy_parity.py` (frozen legacy scorer vs new engine on synthetic candidates), `scripts/benchmark.py`, tests `unit/test_legacy_parity.py`, `unit/test_coverage_gaps.py`, `integration/test_legacy_migration.py`, `integration/test_concurrency.py`, `performance/test_scaling.py`; docs `docs/development/{legacy-parity,migration,performance,dependency-audit}.md`; CI runs `pip-audit` (non-blocking) and `npm audit`.
- Migration rules: legacy scores/ranks and PostgreSQL tables are NOT imported (old method; recomputed). Legacy 0 years / "Unknown" education become *unknown*. Records with raw text are re-parsed (legacy skill list ignored: substring false positives). Everything imported is `needs_review`, gets retention, is audited, erasable. Reports/logs hold counts and positions only (test asserts no name/e-mail). One bad record never stops the run; re-run is idempotent.
- Parity (synthetic): legacy rewarded unrequested skills (+35 for a padded resume), scored unknowns as zero, ranked an empty resume, and gave arbitrary tie order; the new engine does none of these. Pinned by tests.
- Measured (2 CPU sandbox; yours will differ): parse ~1,600 resumes/s; scoring ~6,900 candidates/s (lexical embedder); ranking 2,000 candidates ~0.1 s; list page = 2 SQL statements; persisting scores ~7 statements per candidate (4 when unchanged) — linear, guarded by a statement-count test. Real embedding model and real DB servers NOT measured.
- Real bugs found and fixed: (1) erasing an imported candidate failed because no stored file exists (erase now skips the file step); (2) a scoring run that read a profile just before erasure could store a result after it — `save()` now refuses erased candidates, erasure re-scrubs after anonymising, `score_job` re-checks. Concurrency tests (same file 10x at once = one candidate; parallel scoring stores each result once; erasure racing scoring) pass on SQLite and real PostgreSQL, repeated runs stable. The in-process Qdrant test client is not thread-safe (tests serialise it); a real Qdrant server was not run.
- Verified: 670 backend tests pass (was 592), 97% coverage (gaps in `sql_users.py`, `ratelimit`, storage failure cleanup, ingest error path now tested), ruff + ruff format + mypy --strict clean (94 files). Nine mutation checks (0 years as zero, default not dry-run, filename identity, bool accepted as years, text ignored, rescrub removed, erased check removed, file-skip removed, tie ranking wrong) each caught.
- Dependency audit (2026-12-25): frontend 0 production vulnerabilities; `pytest` 8.4.2 dev-only advisory -> requirement raised to `>=9.0.3,<10` (suite passes on 9.0.3); `pip` tooling advisories (not shipped); `pillow` 13.0.0 CVE-2026-137940 has NO fix published and affects `ImageMath`, which the app does not call. Snapshot only; not a penetration test.
- **NOT verified:** migration against a real legacy MongoDB (field names taken from the legacy code); real sentence-transformers model; real Mongo/Qdrant/Postgres servers and Docker; Windows runs; no browser/E2E (Part B).
- **Limits:** only legacy Mongo resumes migrate; legacy ranking comparison covers synthetic data only (says nothing about recruiter preference); per-candidate SQL could be batched (not needed at measured sizes).

### Phase 13 Part B log (done)

- Frontend: e-mail/password `Login`, `ChangePassword` (forced and voluntary), `UsersAdmin` (create, change role, deactivate/reactivate, reset password with one-time temporary password), `RequirePermission`, role-filtered menu showing who is signed in, permission gating of buttons/pages (job write, matching, upload, contact toggles, export, erase, agent runs). API client rewritten: access token in memory only, session restored from the HttpOnly refresh cookie on load, one silent refresh + retry on 401 (concurrent callers share one refresh because tokens rotate), exports use the same path.
- Verified: `tsc --noEmit` clean; 79 Vitest tests pass (repeated runs); `npm run build` succeeds; backend 589 + 3 new contract tests (auth/user shapes and the permission list match the frontend's types and helpers). Ten mutation checks (shared refresh removed, token written to sessionStorage, menu filter removed, route guard bypassed, login treated as authed call, logout not calling API, contact toggle ungated, forced-change screen removed, no retry after refresh, self-edit allowed) are each caught.
- Real bug found by my own test run and fixed: going offline while signing out left an unhandled promise rejection (logout now ends the session locally regardless).
- **NOT verified:** nothing run in a real browser or against a live backend (needs Mongo/Qdrant/Postgres); cookie behaviour through the Vite proxy is reasoned from the code, not observed; accessibility not audited.
- **Limits:** UI gating is a courtesy (API enforces); cross-origin deployment unsupported by the cookie design; two tabs refreshing at the same instant can sign one out; no 2FA/SSO/e-mail password reset.

### Phase 13 Part A log (backend done; frontend NOT yet updated)

- Added `security/{passwords,tokens,permissions,ratelimit}.py`, `repositories/sql_users.py`, `services/auth_service.py`, routes `api/v1/{auth,users}.py`, `app/cli.py` (`create-admin`, `run-retention`), `scripts/run_retention.ps1`, Alembic `0002` (lockout, must-change-password, token_version columns + `refresh_tokens`), `docs/architecture/security.md`. The shared `API_BOOTSTRAP_TOKEN` is REMOVED.
- Behaviour: Argon2id passwords + policy (12+ chars, common-password check incl. leetspeak variants, not containing e-mail name); login -> 15-min JWT + HttpOnly SameSite=Strict rotating refresh cookie (reuse of a rotated token revokes the family); one generic login error; lockout after 5 failures (DB-stored); login rate limit per IP; roles admin/recruiter/viewer with a permission declared on every route (`require(...)`); contact details need `candidates:contact`; per-user rate limits (heavier on matching/agents/export/bulk upload); deactivate/role change/password change kill old tokens at once; last admin protected; temporary passwords force a change; denials and auth events audited (no passwords, no typed e-mail); security headers; API schema hidden in production.
- Verified: 589 backend tests pass (96 new in `tests/security`, on SQLite and real PostgreSQL), 97% coverage, ruff + mypy --strict clean; migration 0002 upgrade / zero drift / downgrade / re-upgrade run on real PostgreSQL and SQLite. Nine mutation checks (token_version check removed, lockout disabled, refresh-reuse not revoking, permission check bypassed, viewer given contact, password change not killing tokens, export route unprotected, contact check removed on candidate list, lock check removed) are each caught. A test that calls every route in the OpenAPI schema anonymously expects 401.
- Mistakes found by my own tests and fixed: the common-password rule missed `password1234`/`Welcome12345` (rewritten); my first route-enumeration test checked nothing (new FastAPI wraps routers; now uses the OpenAPI schema); a test replaced global `URL`-style state; login-rate-limit made two of my tests hit 429.
- **IMPORTANT:** the delivered React app (Phase 12) still signs in with the old shared token, so it CANNOT sign in to this backend until Phase 13 Part B. Use the API directly (see `docs/api/overview.md`).
- **NOT verified:** a real browser flow; the live production container (needs Mongo/Qdrant/Postgres); the retention script on Windows Task Scheduler; no penetration test.
- **Limits:** rate limits are per process; refresh rotation can sign a user out if two tabs refresh at the same instant; single HS256 key; no 2FA/SSO/e-mail reset; sign-in needs the whole service container reachable.

### Phase 12 Part B log (done)

- Added pages: Ranking, Compare, Analytics (Recharts, lazy-loaded; each chart has a table alternative), Agent runs, Agent run detail, Reports, Administration (retention purge + audit log), Settings and privacy, Not found; routes, nav entries, job-detail shortcuts; API client methods incl. authenticated blob download for exports.
- UI rules: unscored = "not scored - needs review", never 0; unknown components shown "unknown - excluded"; filters state how many candidates they hide and ranks never change; compare limited to 2-5; "not shown" (not "no") for skills a resume does not list; blocked agent run shows no shortlist and a warning; confirmations on purge; contact included in requests/exports only when ticked (and the UI says it is logged); non-admin gets a plain message.
- Verified: `tsc --noEmit` clean; 50 Vitest tests pass (repeated runs, no flakiness); `npm run build` succeeds (Analytics split into its own chunk). Seven mutation checks (unscored shown as 0, contact always requested, export without auth header, purge confirmation removed, blocked run still lists shortlist, unknown skill shown as "no", 5-candidate compare cap removed) are each caught; the last one first SURVIVED, so I added a test.
- Mistakes of mine fixed: a test replaced the global `URL`, which broke later tests (patched methods instead); a status-role query matched the loading text.
- **NOT verified:** same as Part A - no real browser or E2E run, never run against a live backend (shapes checked against OpenAPI/route code only), charts not visually inspected (jsdom cannot render them; only the data/table paths are tested), accessibility not audited, large-pool performance untested. Export download was tested with a mocked response and a patched `URL.createObjectURL`.
- **Limits:** the agent run request is synchronous and may take long on big pools (UI shows a waiting label, no progress); no job/candidate pickers on the Reports page; Reports "open" links go to the ranking page, not the stored file (files are not stored); admin pages are not hidden for non-admins, they just show an error until Phase 13 adds real roles.

### Phase 12 Part A log (done; Part B pending)

- Added `frontend/` (React 19, TypeScript strict, Vite, Tailwind 4, React Router, Recharts installed for Part B, Vitest + Testing Library): typed API client (`services/api.ts`; error envelope -> `ApiError`; 401 -> sign-out; multipart upload), auth context, app layout with a permanent "decision support only — a human recruiter decides" banner, shared UI/hooks, and 8 pages: Login, Dashboard, Jobs list, Job form (create/edit), Job detail, Resume upload, Candidates list, Candidate detail. CI got a `frontend` job (typecheck, test, build). Docs: `frontend/README.md`, README section.
- UI rules: missing data shown as "unknown" (never 0); contact details hidden until requested (API audits `include_contact=true`); duplicates flagged not merged; JD suggestions applied only by click; weights must total 100 before save; edits send `expected_version` and a conflict offers "load latest"; delete job / erase candidate need confirmation; non-admin erase gives a clear message.
- Verified: `tsc --noEmit` clean, 32 Vitest tests pass, `npm run build` succeeds. Six mutation checks (weights check removed, contact shown by default, global logout on token check, wrong `expected_version`, erase confirmation removed, upload loop stops early) are each caught; the last one first SURVIVED, so I added a test for a second upload batch.
- Mistakes of mine fixed: tests re-used one `Response` object (body can be read once); form hints were inside the `<label>`, breaking accessible names; wrong uvicorn command in the frontend README (`--factory`).
- **NOT verified:** nothing was run in a real browser (no Playwright/E2E here); the frontend was never run against a live backend (backend needs Mongo/Postgres/Qdrant, not available here) — API shapes were checked against the backend's OpenAPI schemas and route definitions only; layout/responsiveness not visually inspected; accessibility not audited.
- **Limits:** interim shared token kept in `sessionStorage` (readable by any script on the page; no users/roles/rate limiting until Phase 13); no ranking/compare/analytics/agent/report/admin pages yet (Part B); English-only UI; the per-job match button runs synchronously.

### Phase 11 log (done)

- Added `api/deps.py` (lazy service container, interim bearer-token auth, `assemble()` for tests), routers `api/v1/{jobs,candidates,matching,rankings,analytics,agents,reports,admin,common}.py`, `repositories/sql_reports.py`, `SqlCandidateRepository.list_page`, PDF export (`ranking/export.py::to_pdf`), settings `API_BOOTSTRAP_TOKEN` and `VECTOR_INDEX_ENABLED`, `docs/api/overview.md`.
- Behaviour: every data endpoint needs the token (none configured => 503, closed); e-mail/phone hidden unless `include_contact=true` and then audited; exports use stored results of the job's current version, set `no-store`, are logged in `reports`; agent runs are stored de-identified (ids/scores/checks; names re-read live, erased candidates vanish from old runs); incomplete erasure answers 503 with step results, never success; unhandled errors give a generic 500; services connect on first request and a failed build is a clean 503 without connection details.
- Verified: 493 tests pass (81 new, run on SQLite **and real PostgreSQL**), 97% coverage, ruff + mypy --strict clean, real uvicorn boot (live 200, openapi 200, no token 401, valid token without Mongo -> clean 503). Eight mutation checks (auth bypass, e-mail not stripped, names persisted in runs, incomplete erasure reported ok, stale job version served, export always with contact, contact view not audited, erased candidates shown in old runs) are each caught.
- Mistakes found in my own tests and fixed: a regenerated PDF is not byte-identical, so my "duplicate" test needed to reuse the bytes; a line-deleting `sed` left a hollow `assert ()` that made mutation results unreliable — I removed it and re-ran all mutation checks.
- **IMPORTANT limits:** (1) the bearer token is ONE shared secret, no users/roles/rate limiting until Phase 13 - do not expose this API beyond a trusted network; (2) agent runs are synchronous (<= 500 candidates) - no background task queue/polling yet; (3) the production container wiring (`build_container`) was not exercised against live MongoDB/Qdrant/Postgres servers (none here) - only against test doubles and a clean-failure check; (4) uploads are read into memory up to `MAX_UPLOAD_MB`; (5) PDF export is a plain text layout, not a designed report.

### Phase 10 log (done)

- Added `agents/{schemas,suggestions,agents,graph}.py`, `llm/guard.py` helpers (`protected_language`, `hiring_verdict`), `langgraph` dependency, `docs/architecture/agents.md`. LangGraph 1.3.5 installed and used for real.
- Graph: intake -> profile_suggestions -> job_review -> matching -> ranking -> explanations -> fairness_audit -> (report | blocked). Typed Pydantic output per agent; audit trace with status/duration/counts and no personal data; exceptions never escape (`failed` with a generic message, details only in the log); unusable input -> `invalid_input`.
- LLM boundary: optional in three places only (profile suggestions, explanation narratives, report wording). Suggested skills are kept only if taxonomy skill + verbatim quote in the text shown to the model + quote mentions the skill + not already parsed; they are never merged into profiles. Text sent to the LLM has name/contact/demographic lines removed. With no LLM the workflow gives identical scores/ranks.
- Validation gate (fail closed, 7 checks): nobody dropped; unscored => no rank + needs review; unknown components earn no points; rank follows score; no protected-characteristic language; no verdict language; profiles unchanged since intake. Failure blocks the shortlist.
- Verified: 412 tests pass (26 new), 97% coverage, ruff + mypy --strict clean. Five mutation checks (quote-grounding removed, gate always passes, LLM sees unsanitised text, unscorable candidates ranked, suggestions merged into profile) are each caught.
- Found by my own tests and fixed: the gate falsely blocked every normal run because the fixed disclaimer "has not been ranked or rejected" tripped the verdict regex (verdict check now covers generated facts and LLM narratives, not the fixed disclaimer); several of my test assumptions were wrong (a candidate with raw text is scorable via the semantic component; my report notice says "hiring decision" only to disclaim it).
- **NOT verified:** live Groq/Ollama (the workflow was tested with scripted fake LLMs only); LangGraph persistence/checkpointing (not used).
- **Limits:** runs are in-memory and not stored (Phase 11 will persist as reports); no parallel fan-out; suggestions are only requested for resumes with zero parsed skills; the keyword guards are a safety net, not proof of fairness; a recruiter still reads every report.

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

| #  | Phase                                        | Status                                                                                                                                   |
| -- | -------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| 1  | Existing project audit & architecture design | **Done — awaiting approval**                                                                                                      |
| 2  | Project setup & environment configuration    | **Done** (see log above)                                                                                                           |
| 3  | Resume upload & document extraction          | **Done** (see log above)                                                                                                           |
| 4  | Resume parsing & NLP                         | **Done** (see log above)                                                                                                           |
| 5  | Job description management                   | **Done** (see log above)                                                                                                           |
| 6  | AI-based candidate matching                  | **Done** except real-model verification (see log)                                                                                  |
| 7  | Candidate ranking & explainability           | **Done** (see log; LLM clients mock-tested only)                                                                                   |
| 8  | MongoDB + PostgreSQL (+ Qdrant) integration  | **Done** except real Mongo/Qdrant/Docker verification (see log)                                                                    |
| 9  | Apache Spark analytics                       | **Done** (Spark verified on Linux only)                                                                                            |
| 10 | Multi-agent system (LangGraph)               | **Done** (fake-LLM tested only)                                                                                                    |
| 11 | FastAPI integration                          | **Done** (interim auth; production wiring not run against live services)                                                           |
| 12 | React dashboard                              | **Done** (16 pages; component-tested only, no browser/E2E or live-backend run)                                                     |
| 13 | Authentication & security                    | **Done** (backend + frontend; no browser/live-stack run)                                                                           |
| 14 | Testing, optimization, QA                    | **Done** (A: backend parity/migration/performance/concurrency/audit; B: real-browser E2E, axe accessibility, keyboard, responsive) |
| 15 | Docker deployment & final docs               | **Written; not run in Docker** (see log)                                                                                           |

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
