"""Deterministic job-description analysis.

Reads free-text job descriptions and *suggests* requirements. Skills are classified by cue words:
lines in a "requirements / must have" block (or containing "must", "required"...) are mandatory; lines in a
"nice to have / preferred / bonus" block (or containing those words) are preferred; skills whose status is
unclear are returned separately rather than guessed. The LLM-based Job Description Analysis Agent (Phase 10)
builds on this and may add suggestions, but the recruiter always confirms.
"""

from __future__ import annotations

import re

from app.nlp.education import detect_level
from app.nlp.taxonomy import get_taxonomy
from app.schemas.job import EmploymentType, JobSuggestions

_PREFERRED_CUE = re.compile(
    r"\b(?:preferred|nice[- ]to[- ]have|good to have|bonus|a plus|is a plus|desirable|advantageous|"
    r"added advantage|optional)\b",
    re.I,
)
_MANDATORY_CUE = re.compile(
    r"\b(?:must|required|requirements?|mandatory|essential|minimum|need to have|should have)\b", re.I
)
_BULLET = re.compile(r"^\s*[-*•▪·➢>]\s+")
_HEADING_WORDS = re.compile(
    r"^(?:about|responsibilit|requirement|qualification|benefit|perks|what (?:we|you)|who (?:we|you)|the role|"
    r"nice|preferred|bonus|skills|why|our|compensation|salary|equal opportunity|diversity|how to apply|overview)",
    re.I,
)
_IGNORE_HEADING = re.compile(
    r"\b(?:benefits?|perks|compensation|salary|what we offer|equal opportunity|diversity|how to apply)\b", re.I
)


def _is_heading(line: str) -> bool:
    """A heading is not a bullet and is short; it ends with ':', is TitleCase/UPPERCASE, or starts with a
    well-known heading word. (A short bullet like '- Strong Python and SQL' is content, not a heading.)"""
    s = line.strip().lstrip("#").strip()
    if _BULLET.match(line) or not s or len(s.split()) > 6 or len(s) > 60 or s.endswith((".", ";", ",")):
        return False
    if line.lstrip().startswith("#") or s.endswith(":") or s.isupper() or _HEADING_WORDS.match(s):
        return True
    words = s.split()
    return len(words) <= 4 and all(w[0].isupper() for w in words if w[0].isalpha())


_YEARS_RANGE = re.compile(r"(\d{1,2})\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I)
_YEARS_PATTERNS = [
    re.compile(r"(\d{1,2})\s*\+\s*(?:years?|yrs?)", re.I),  # "5+ years"
    re.compile(r"(?:minimum|at least|over)\s+(?:of\s+)?(\d{1,2})\s*(?:years?|yrs?)", re.I),  # "at least 3 years"
    re.compile(
        r"(\d{1,2})\s*(?:years?|yrs?)\s+(?:of\s+)?(?:\w+\s+){0,3}experience", re.I
    ),  # "4 years of Python experience"
]
_TYPES: list[tuple[re.Pattern[str], EmploymentType]] = [
    (re.compile(r"\b(?:intern(?:ship)?)\b", re.I), EmploymentType.INTERNSHIP),
    (re.compile(r"\b(?:part[- ]time)\b", re.I), EmploymentType.PART_TIME),
    (re.compile(r"\b(?:contract(?:or)?|fixed[- ]term)\b", re.I), EmploymentType.CONTRACT),
    (re.compile(r"\b(?:freelance)\b", re.I), EmploymentType.FREELANCE),
    (re.compile(r"\b(?:full[- ]time|permanent)\b", re.I), EmploymentType.FULL_TIME),
]


def analyze_job_text(text: str) -> JobSuggestions:
    tax = get_taxonomy()
    out = JobSuggestions()
    block: str | None = None  # "mandatory" | "preferred" | None
    mandatory: list[str] = []
    preferred: list[str] = []
    unclassified: list[str] = []

    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if _is_heading(line):
            if _IGNORE_HEADING.search(stripped):
                block = "ignore"
            elif _PREFERRED_CUE.search(stripped):
                block = "preferred"
            elif _MANDATORY_CUE.search(stripped) or re.search(
                r"\b(?:qualifications|skills|what you(?:'ll)? need)\b", stripped, re.I
            ):
                block = "mandatory"
            else:
                block = None  # other headings ("About us", "Responsibilities") end the previous block
            continue
        if block == "ignore":
            continue

        # Classify sentence by sentence so one cue word does not colour a whole paragraph.
        for sentence in re.split(r"(?<=[.;!?])\s+", stripped):
            if _PREFERRED_CUE.search(sentence):
                kind = "preferred"
            elif _MANDATORY_CUE.search(sentence):
                kind = "mandatory"
            else:
                kind = block or "unclassified"
            for entry, _ in tax.find(sentence, in_skills_section=kind != "unclassified"):
                target = {"mandatory": mandatory, "preferred": preferred}.get(kind, unclassified)
                if entry.canonical not in target:
                    target.append(entry.canonical)

    # A skill stated as required anywhere wins over weaker mentions.
    preferred = [s for s in preferred if s not in mandatory]
    unclassified = [s for s in unclassified if s not in mandatory and s not in preferred]
    out.mandatory_skills, out.preferred_skills, out.unclassified_skills = mandatory, preferred, unclassified

    m = _YEARS_RANGE.search(text)
    if m:
        out.min_experience_years, out.max_experience_years = float(m.group(1)), float(m.group(2))
    else:
        for rx in _YEARS_PATTERNS:
            m = rx.search(text)
            if m:
                out.min_experience_years = float(m.group(1))
                break

    for line in text.split("\n"):
        if re.search(r"\b(?:degree|bachelor|master|ph\.?d|diploma|b\.?tech|m\.?tech|mba|graduate)\b", line, re.I):
            found = detect_level(line, in_education_section=False)
            if found:
                out.min_education = found[0]
                break

    for rx, etype in _TYPES:
        if rx.search(text):
            out.employment_type = etype
            break
    if re.search(r"\b(?:fully remote|remote[- ]first|remote position|remote allowed|work from home)\b", text, re.I):
        out.remote_allowed = True
    elif re.search(r"\bhybrid\b", text, re.I):
        out.notes.append("Hybrid role detected; remote_allowed was left unset - please confirm.")

    if unclassified:
        out.notes.append(
            "Some skills were mentioned without saying whether they are required or preferred; please classify them."
        )
    if out.min_education is None:
        out.notes.append("No education requirement detected.")
    if out.min_experience_years is None:
        out.notes.append("No experience requirement detected.")
    return out
