"""Education: level, degree, field, institution, end year.

Case-sensitive abbreviations such as ``M.E`` / ``B.E`` / ``MS`` / ``BA`` are only accepted inside an
education section, where their meaning is unambiguous (``MS Excel`` is not a master's degree).
Long forms (Bachelor of ..., B.Tech, MBA, PhD ...) are accepted anywhere.
"""

from __future__ import annotations

import re

from app.schemas.parsed_resume import Education, EducationLevel

_L = EducationLevel
# (compiled regex, level, only_in_education_section)
_DEGREE_PATTERNS: list[tuple[re.Pattern[str], EducationLevel, bool]] = [
    (re.compile(r"\b(?:ph\.?\s?d\.?|doctorate|doctor of philosophy|d\.?phil)\b", re.I), _L.DOCTORATE, False),
    (
        re.compile(
            r"\b(?:master'?s?(?: degree)?(?: of| in)\b|m\.?\s?tech\b|m\.?\s?sc\.?(?=\W|$)|mba\b|mca\b|pgdm\b|pgdba\b|m\.?\s?phil\b|post[- ]?graduate)",
            re.I,
        ),
        _L.MASTERS,
        False,
    ),
    (re.compile(r"\b(?:M\.?E\.?|M\.?S\.?|M\.?A\.?|M\.?Com\.?|LLM|M\.?Des)(?=[\s,.(\-–:]|$)"), _L.MASTERS, True),
    (
        re.compile(
            r"\b(?:bachelor'?s?(?: degree)?(?: of| in)\b|b\.?\s?tech\b|b\.?\s?sc\.?(?=\W|$)|bca\b|bba\b|b\.?\s?com\b|undergraduate)",
            re.I,
        ),
        _L.BACHELORS,
        False,
    ),
    (re.compile(r"\b(?:B\.?E\.?|B\.?A\.?|B\.?S\.?|B\.?Des|LLB)(?=[\s,.(\-–:]|$)"), _L.BACHELORS, True),
    (re.compile(r"\b(?:diploma|polytechnic)\b", re.I), _L.DIPLOMA, False),
]
_INSTITUTION_RE = re.compile(
    r"\b(?:university|institute|college|school of|academy|iit|nit|iiit|iim|polytechnic|vidyalaya|vidyapeeth)\b", re.I
)
_FIELD_RE = re.compile(
    r"\b(?:in|of|\(|-|–|,)\s*([A-Z][A-Za-z&/ ]{2,60}?)(?=\s*(?:\)|,|\||\sfrom\b|\sat\b|\s[-–]\s|\d|$))"
)
_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")


def detect_level(line: str, *, in_education_section: bool) -> tuple[EducationLevel, re.Match[str]] | None:
    for rx, level, only_edu in _DEGREE_PATTERNS:
        if only_edu and not in_education_section:
            continue
        m = rx.search(line)
        if m:
            return level, m
    return None


def _field_of_study(line: str, degree_match: re.Match[str]) -> str | None:
    tail = line[degree_match.end() :].lstrip(" .,:-–")
    m = re.match(
        r"\s*(?:in|of|\()?\s*([A-Za-z][A-Za-z&/ ]{2,60}?)(?=\s*(?:\)|,|\||\sfrom\b|\sat\b|\s[-–]\s|\d|$))", tail
    )
    if not m:
        return None
    field = m.group(1).strip(" .-")
    if _INSTITUTION_RE.search(field) or len(field) < 3:
        return None
    return field


def parse_education(lines: list[str], *, in_education_section: bool) -> list[Education]:
    lines = [ln.strip() for ln in lines]
    degree_idx: list[tuple[int, EducationLevel, re.Match[str]]] = []
    for i, ln in enumerate(lines):
        if not ln or len(ln) > 250:
            continue
        found = detect_level(ln, in_education_section=in_education_section)
        if found:
            degree_idx.append((i, found[0], found[1]))

    entries: list[Education] = []
    for n, (i, level, m) in enumerate(degree_idx):
        nxt = degree_idx[n + 1][0] if n + 1 < len(degree_idx) else len(lines)
        block = [lines[i]] + [x for x in lines[i + 1 : min(nxt, i + 4)] if x]
        institution = next((x for x in block if _INSTITUTION_RE.search(x)), None)
        if (
            institution is None
            and i > 0
            and _INSTITUTION_RE.search(lines[i - 1])
            and not detect_level(lines[i - 1], in_education_section=in_education_section)
        ):
            institution = lines[i - 1]
        years = [int(y) for x in block for y in _YEAR_RE.findall(x)]
        degree_text = re.split(r"\s*(?:\||,\s*(?=[A-Z])| from | at )\s*", lines[i], maxsplit=1)[0]
        entries.append(
            Education(
                level=level,
                degree=degree_text.strip(" ,;-–")[:120] or None,
                field=_field_of_study(lines[i], m),
                institution=_trim_institution(institution) if institution else None,
                end_year=max(years) if years else None,
                evidence=lines[i][:200],
            )
        )
    return entries


def _trim_institution(text: str) -> str:
    # Keep only the segment that names the institution (drop degree and dates around it).
    for seg in re.split(r"\s*(?:\||,|\s[-–]\s)\s*", text):
        if _INSTITUTION_RE.search(seg):
            return re.sub(r"\s*\(?(?:19|20)\d{2}.*$", "", seg).strip(" ,;-–")[:120]
    return text[:120]
