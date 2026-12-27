# Frontend (React + TypeScript + Vite + Tailwind)

Recruiter dashboard for the AI Recruitment Intelligence System. It only talks to the FastAPI backend (`/api/v1`).

## Run (Windows PowerShell)

```powershell
# terminal 1 - backend (needs API_BOOTSTRAP_TOKEN set in backend\.env, plus Mongo/Postgres/Qdrant per the main README)
cd backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload

# terminal 2 - frontend
cd frontend
npm install
npm run dev          # http://localhost:5173 ; /api is proxied to http://localhost:8000
```

Other scripts: `npm run typecheck`, `npm test`, `npm run build` (output in `dist/`).
Set `VITE_API_BASE` at build time to point at a different API origin (default `/api/v1`).

## Design rules enforced in the UI

- A permanent banner states that the system is decision support and a human decides.
- Missing data is displayed as **unknown**, never `0` or "none".
- Contact details are hidden by default; showing them requests `include_contact=true`, which the API audits.
- Possible duplicate candidates are flagged, never merged automatically.
- Job-description suggestions are shown for review and applied only when the recruiter clicks.
- Job edits send `expected_version`; a conflict offers to load the latest version.
- Destructive actions (delete job, erase candidate) need confirmation.

## Authentication (interim)

Sign-in takes the single shared token configured as `API_BOOTSTRAP_TOKEN`. It is kept in `sessionStorage`
(cleared when the tab closes), so any script running on the page could read it: serve the app only from your
own origin and do not add third-party scripts. Real per-user accounts, roles and rate limiting arrive in Phase 13.

## Pages in Part A

Login, Dashboard, Jobs list, Job create/edit, Job detail (history, archive, delete, run matching),
Resume upload (multi-file), Candidates list, Candidate detail (profile, contact reveal, erase).
Ranking, comparison, analytics, agent runs, reports and admin pages follow in Part B.
