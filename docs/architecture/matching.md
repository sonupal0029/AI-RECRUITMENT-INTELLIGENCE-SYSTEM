# Matching engine (v1.0.0)

`total = sum(points)`, where for every component that has data on both sides
`points = score(0..1) x effective_weight` and `effective_weight = job_weight / sum(job_weights of scored components) x 100`.

| Component | Score | Unknown when |
|---|---|---|
| skills | 0.75 x mandatory coverage + 0.25 x preferred coverage (only one list -> that list) | resume has no extractable skills |
| semantic | calibrated cosine of job text vs candidate text (mean of top-3 chunks) | candidate text < 40 chars |
| experience | years / required, capped at 1 (no penalty above the range) | no dated job and no stated years |
| education | candidate level rank / required rank, capped at 1 | no education level found |
| certifications | held / preferred, only when >= 1 held (bonus) | none of the preferred ones found |
| title | calibrated cosine of job title vs best past title (weight 0 by default) | no job titles found |

Not applicable (excluded, not "unknown"): the job does not ask for it or its weight is 0.

Known trade-off of "unknown is not negative": leaving a field out can never lower a score. Recruiters therefore see
`confidence` and the `unknown_components` list next to every score; low-confidence results should be read by a human.

Calibration of the semantic score (`calibration` in `matching/embeddings.py`) is a starting value (0.15-0.65 for MiniLM).
Re-tune it with `scripts/verify_embeddings.py` on real, recruiter-labelled pairs.
