r"""Local END-TO-END TEST SERVER. Not for production.

Runs the real FastAPI app and serves the built React app from the same origin (so the refresh cookie works), backed by
test doubles: SQLite (file), mongomock instead of MongoDB, in-process Qdrant, the lexical embedder. It seeds three
users and synthetic data, so a real browser can drive the real UI against the real API without Docker.

    cd frontend; npm run build; cd ..
    backend\.venv\Scripts\python scripts\e2e_server.py --port 8765
"""

# ruff: noqa: E402
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import mongomock
import uvicorn
from fastapi import HTTPException
from fastapi.responses import FileResponse
from qdrant_client import QdrantClient
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.api.deps import assemble
from app.core.config import Settings
from app.db.base import Base
from app.db.session import make_engine, session_scope
from app.main import create_app
from app.matching.embeddings import LexicalEmbedder
from app.matching.engine import HybridMatcher
from app.resume.storage import FileStorage
from app.schemas.job import JobCreate
from app.security.passwords import hash_password
from app.stores.mongo_store import MongoResumeStore
from app.stores.vector_store import VectorStore
from tests.fixtures import resume_texts as R
from tests.fixtures.pdf_text import pdf

PASSWORD = "correct-horse-battery-staple"  # noqa: S105  (public test-harness password for synthetic users, never a real secret)
USERS = {"admin@example.test": ("Test Admin", "admin"), "recruiter@example.test": ("Test Recruiter", "recruiter"),
         "viewer@example.test": ("Test Viewer", "viewer")}  # fmt: skip


def build(tmp: Path):
    settings = Settings(
        _env_file=None,
        environment="test",
        EMBEDDING_BACKEND="lexical",
        UPLOAD_DIR=str(tmp / "up"),
        LOGIN_RATE_LIMIT_PER_MINUTE=1000,  # test runs sign in many times from one address
    )
    engine = make_engine(f"sqlite:///{tmp / 'e2e.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    embedder = LexicalEmbedder()
    mongo = MongoResumeStore(mongomock.MongoClient(tz_aware=True)["e2e"])
    mongo.ensure_indexes()
    vectors = VectorStore(QdrantClient(":memory:"), dimension=embedder.dim, embedder=embedder.name)
    vectors.ensure_collections()
    c = assemble(
        settings, scope=lambda: session_scope(factory), mongo=mongo, matcher=HybridMatcher(embedder),
        storage=FileStorage(tmp / "files"), vectors=vectors,
    )  # fmt: skip
    first = True
    for email, (name, role) in USERS.items():
        if first:
            c.auth.create_first_admin(email=email, full_name=name, password=PASSWORD)
            first = False
        else:
            made = c.auth.create_user(email=email, full_name=name, role=role, password=PASSWORD, actor_id=None)
            # create_user issues a temporary password (forced change); give the seeded test users a settled one
            c.users.set_password(made.id, hash_password(PASSWORD), must_change=False)
    c.jobs.create(
        JobCreate(
            title="Senior Data Engineer",
            description="We need a data engineer with strong Python and SQL, plus Spark and AWS experience.",
            mandatory_skills=["python", "sql"],
            preferred_skills=["spark", "aws"],
            min_experience_years=3,
        )  # fmt: skip
    )
    for n, text in {"standard": R.STANDARD, "caps": R.CAPS_TABLE, "free": R.FREEFORM, "fresher": R.FRESHER}.items():
        c.candidates.upload(f"{n}.pdf", pdf(text))
    return settings, c


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        sys.exit("Build the frontend first: cd frontend; npm run build")
    settings, container = build(Path(tempfile.mkdtemp(prefix="e2e_")))
    probes = {"postgres": lambda: None, "mongodb": lambda: None, "qdrant": lambda: None}
    app = create_app(settings, probes, container)

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404)
        f = (dist / path).resolve()
        return FileResponse(f if f.is_file() and dist in f.parents else dist / "index.html")

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
