r"""Sanity-check the REAL embedding model on your machine (needs internet once, to download the model).

    cd backend
    .\.venv\Scripts\python ..\scripts\verify_embeddings.py          # default backend/model from .env
    .\.venv\Scripts\python ..\scripts\verify_embeddings.py --backend lexical

Checks: unit-length vectors; related job/candidate pairs score clearly above unrelated ones; prints the raw
cosines so you can tune `calibration` in app/matching/embeddings.py on your own data. Exit code 1 = failed.
"""
from __future__ import annotations

import argparse
import statistics
import sys

sys.path.insert(0, ".")
import numpy as np  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.matching.embeddings import build_embedder  # noqa: E402

JOB = "Data engineer to build Spark and Kafka streaming pipelines on AWS using Python and SQL."
RELATED = [
    "Built real-time ETL pipelines with Apache Kafka and PySpark on Amazon Web Services; Python, SQL.",
    "Backend developer who designed batch data processing jobs in Python and tuned large SQL warehouses on the cloud.",
    "Big data engineer maintaining Hadoop and Spark clusters, ingesting event streams, Python scripting.",
]
UNRELATED = [
    "Pastry chef with ten years of experience baking sourdough bread and managing a restaurant kitchen.",
    "Registered nurse providing patient care in an intensive care unit, administering medication.",
    "Sales representative negotiating retail contracts and managing customer accounts in the fashion industry.",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default=None)
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    s = get_settings()
    emb = build_embedder(a.backend or s.embedding_backend, a.model or s.embedding_model)
    print(f"Embedder: {emb.name}   calibration (low, high) = {emb.calibration}")

    vecs = emb.embed([JOB, *RELATED, *UNRELATED])
    norms = np.linalg.norm(vecs, axis=1)
    ok = bool(np.allclose(norms, 1.0, atol=1e-3))
    print(f"unit length: {'OK' if ok else 'FAIL'}")
    sims = vecs[1:] @ vecs[0]
    rel, unrel = sims[: len(RELATED)], sims[len(RELATED) :]
    for text, v in zip([*RELATED, *UNRELATED], sims, strict=True):
        print(f"  {v:6.3f}  {text[:70]}")
    margin = float(rel.min() - unrel.max())
    print(f"related min {rel.min():.3f} | unrelated max {unrel.max():.3f} | margin {margin:.3f}")
    print(f"suggested calibration: low ~ {statistics.mean(unrel):.2f}, high ~ {statistics.mean(rel):.2f} (tune on real labelled pairs)")
    ok &= margin > 0.05
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
