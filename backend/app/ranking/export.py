"""Export ranked candidates as CSV, JSON or Excel.

* Contact details (email) are left out unless ``include_contact=True`` (data minimisation).
* Every text cell is neutralised against spreadsheet formula injection: resumes are untrusted input, and a
  name such as ``=HYPERLINK(...)`` must not execute when a recruiter opens the file.
* Each export carries the job, its version, the engine/embedder used and the data limitations.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.schemas.job import Job
from app.schemas.matching import ComponentStatus
from app.schemas.ranking import RankedCandidate

COMPONENTS = ("skills", "semantic", "experience", "education", "certifications", "title")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: Any) -> Any:
    """Prefix risky strings with an apostrophe so spreadsheet apps treat them as text."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def limitations(embedder: str | None) -> list[str]:
    items = [
        "Scores are decision support for human recruiters. They are not hiring "
        "decisions and no candidate has been rejected.",
        "Resume parsing is automatic and can miss or misread information, especially in unusual layouts or poor scans.",
        "Information missing from a resume is excluded from the score, not counted against the candidate. "
        "Check 'Confidence' and 'Unknown' before comparing scores: a high score on little data is less reliable.",
        "Experience is calculated from dated employment entries; self-stated "
        "experience is used only when no dates are found.",
        "Protected characteristics (e.g. age, gender, ethnicity, religion, disability) are not used. Names, contact "
        "details and institution names are excluded from similarity scoring.",
    ]
    if embedder and embedder.startswith("lexical"):
        items.append(
            "Content similarity used a word-overlap method (not neural embeddings) and is only a rough indicator."
        )
    elif embedder:
        items.append(f"Content similarity is approximate and depends on the embedding model ({embedder}).")
    return items


def _component_cell(c: RankedCandidate, name: str) -> str | float:
    comp = next(x for x in c.components if x.name == name)
    if comp.status is ComponentStatus.SCORED and comp.score is not None:
        return round(comp.score * 100, 1)
    return "unknown" if comp.status is ComponentStatus.UNKNOWN else "n/a"


def _columns(include_contact: bool) -> list[str]:
    cols = ["Rank", "Candidate ID", "Name"]
    if include_contact:
        cols.append("Email")
    cols += [
        "Score (0-100)", "Confidence", "Data completeness %", "Needs review",
        *[f"{n.capitalize()} match %" for n in COMPONENTS],
        "Matched mandatory skills", "Missing mandatory skills", "Matched preferred skills", "Missing preferred skills",
        "Experience (years)", "Highest education", "Unknown criteria", "Summary", "Strengths", "Gaps", "Unknowns",
    ]  # fmt: skip
    return cols


def _row(c: RankedCandidate, include_contact: bool) -> list[Any]:
    row: list[Any] = [c.rank if c.rank is not None else "not ranked", c.candidate_id, c.name or ""]
    if include_contact:
        row.append(c.email or "")
    row += [
        c.total_score if c.total_score is not None else "not scored",
        c.confidence.value,
        round(c.completeness * 100),
        "yes" if c.needs_review else "no",
        *[_component_cell(c, n) for n in COMPONENTS],
        "; ".join(c.matched_mandatory_skills),
        "; ".join(c.missing_mandatory_skills),
        "; ".join(c.matched_preferred_skills),
        "; ".join(c.missing_preferred_skills),
        c.experience_years if c.experience_years is not None else "unknown",
        c.highest_education.value if c.highest_education else "unknown",
        "; ".join(c.unknown_components),
        c.explanation.narrative or c.explanation.summary,
        " | ".join(c.explanation.strengths),
        " | ".join(c.explanation.gaps),
        " | ".join(c.explanation.unknowns),
    ]
    return [safe_cell(v) for v in row]


def to_csv(candidates: list[RankedCandidate], *, include_contact: bool = False) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(_columns(include_contact))
    for c in candidates:
        w.writerow(_row(c, include_contact))
    return b"\xef\xbb\xbf" + buf.getvalue().encode("utf-8")  # BOM so Excel opens UTF-8 correctly


def to_json(
    candidates: list[RankedCandidate], job: Job, *, embedder: str | None = None, include_contact: bool = False
) -> bytes:
    exclude = None if include_contact else {"email"}
    doc = {
        "generated_at": datetime.now(UTC).isoformat(),
        "job": {
            "id": job.id,
            "version": job.version,
            "title": job.title,
            "mandatory_skills": job.mandatory_skills,
            "preferred_skills": job.preferred_skills,
            "min_experience_years": job.min_experience_years,
            "min_education": job.min_education.value if job.min_education else None,
            "weights": job.weights.as_dict(),
        },
        "embedder": embedder,
        "limitations": limitations(embedder),
        "candidates": [c.model_dump(mode="json", exclude=exclude) for c in candidates],
    }
    return json.dumps(doc, indent=2, ensure_ascii=False).encode("utf-8")


def to_xlsx(
    candidates: list[RankedCandidate], job: Job, *, embedder: str | None = None, include_contact: bool = False
) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Ranking"
    cols = _columns(include_contact)
    ws.append(cols)
    for c in candidates:
        ws.append(_row(c, include_contact))
    head_fill = PatternFill("solid", fgColor="1F3A5F")
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "D2"
    for i, col in enumerate(cols, start=1):
        width = 60 if col in {"Summary", "Strengths", "Gaps", "Unknowns"} else 18 if len(col) < 18 else len(col) + 2
        ws.column_dimensions[get_column_letter(i)].width = min(width, 60)

    info = wb.create_sheet("Job")
    for k, v in [
        ("Job ID", job.id), ("Job version", job.version), ("Title", job.title), ("Location", job.location or ""),
        ("Employment type", job.employment_type.value), ("Mandatory skills", ", ".join(job.mandatory_skills)),
        ("Preferred skills", ", ".join(job.preferred_skills)),
        ("Min experience (years)", job.min_experience_years if job.min_experience_years is not None else ""),
        ("Min education", job.min_education.value if job.min_education else ""),
        ("Scoring weights", ", ".join(f"{n}={w:g}" for n, w in job.weights.as_dict().items())),
        ("Embedder", embedder or ""), ("Generated (UTC)", datetime.now(UTC).strftime("%Y-%m-%d %H:%M")),
    ]:  # fmt: skip
        info.append([k, safe_cell(v)])
    info.column_dimensions["A"].width, info.column_dimensions["B"].width = 26, 90

    lim = wb.create_sheet("Data limitations")
    lim.column_dimensions["A"].width = 130
    for text in limitations(embedder):
        lim.append([text])
        lim.cell(row=lim.max_row, column=1).alignment = Alignment(wrap_text=True)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
