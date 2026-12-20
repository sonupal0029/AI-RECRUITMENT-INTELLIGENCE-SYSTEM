"""Employment history and experience duration from actual dates.

Replaces the legacy "N years of experience" regex as the primary source. That claim is still captured,
but separately (``stated_experience_years``), because it is unverified self-description.

Duration rules (documented so recruiters can trust the number):
* total experience = length of the UNION of dated employment intervals (overlapping jobs counted once);
* "present"/"current" ends at the reference date;
* a month-precision end date means the END of that month ("Jan 2021 - Dec 2021" is 12 months);
* a year-only date is placed mid-year, so a "2019 - 2024" range is exactly 5 years (no inflation);
* when no dated job is found the result is ``None`` (unknown), never 0.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from app.schemas.parsed_resume import Employment

_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_YEAR = r"(?:19|20)\d{2}"
_MONTH_NAME = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH_NAME},?\s+{_YEAR}|\d{{1,2}}\s*[/.]\s*{_YEAR}|{_YEAR})"
_PRESENT = r"(?:present|current|currently|now|till\s+date|to\s+date|ongoing|today)"
_SEP = r"\s*(?:-|–|—|to|until|till)\s*"
RANGE_RE = re.compile(rf"(?P<a>{_DATE}){_SEP}(?P<b>{_DATE}|{_PRESENT})(?![\w])", re.IGNORECASE)

_TITLE_WORDS = (
    "engineer",
    "developer",
    "analyst",
    "manager",
    "intern",
    "scientist",
    "consultant",
    "architect",
    "lead",
    "director",
    "specialist",
    "administrator",
    "designer",
    "officer",
    "associate",
    "programmer",
    "tester",
    "technician",
    "executive",
    "coordinator",
    "trainee",
    "head",
    "president",
    "researcher",
    "assistant",
    "supervisor",
    "advisor",
    "founder",
    "owner",
)
_TITLE_RE = re.compile(r"\b(?:" + "|".join(_TITLE_WORDS) + r")s?\b", re.IGNORECASE)
_SPLIT_RE = re.compile(r"\s+(?:at|@)\s+|\s*\|\s*|\s+[-–—]\s+|\s*,\s*", re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s*[•▪■\-*·➢>]\s+")
_STATED_RES = [
    re.compile(
        r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\s*(?:of\s+)?(?:professional\s+|relevant\s+|total\s+|work\s+)?(?:experience|exp)\b",
        re.I,
    ),
    re.compile(r"experience\s*(?:of|:)?\s*(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)", re.I),
]


def parse_date(token: str, *, today: date) -> date | None:
    t = token.strip().lower().rstrip(".")
    if re.fullmatch(_PRESENT, t, re.I):
        return today
    m = re.fullmatch(r"([a-z]+)\.?,?\s+((?:19|20)\d{2})", t)
    if m and len(m.group(1)) <= 9 and m.group(1)[:3] in _MONTHS:
        return date(int(m.group(2)), _MONTHS[m.group(1)[:3]], 1)
    m = re.fullmatch(r"(\d{1,2})\s*[/.]\s*((?:19|20)\d{2})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1)
    m = re.fullmatch(r"((?:19|20)\d{2})", t)
    if m:
        return date(int(m.group(1)), 7, 1)  # mid-year: avoids systematic over/under-counting
    return None


_DAYS_PER_MONTH = 30.4375


def months_between(start: date, end: date) -> int:
    return max(0, round((end - start).days / _DAYS_PER_MONTH))


def _end_of_month(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def _has_month(token: str) -> bool:
    return bool(re.search(_MONTH_NAME, token, re.I) or re.search(r"\d{1,2}\s*[/.]\s*" + _YEAR, token))


def _clean_piece(p: str) -> str:
    p = re.sub(r"\([^)]*(?:\)|$)", "", p)  # drop "(Remote)", "(Pune)" and unclosed "(Pune"
    return re.sub(r"\s+", " ", p).strip(" ,;:-–—|•")


def _split_title_company(text: str) -> tuple[str | None, str | None]:
    pieces = [_clean_piece(p) for p in _SPLIT_RE.split(text) if _clean_piece(p)]
    pieces = [p for p in pieces if len(p) <= 80]
    title = next((p for p in pieces if _TITLE_RE.search(p)), None)
    company = next((p for p in pieces if p != title and not _TITLE_RE.search(p) and re.search(r"[A-Za-z]{3}", p)), None)
    return title, company


def _is_header_candidate(line: str) -> bool:
    s = line.strip()
    return bool(s) and not _BULLET_RE.match(s) and len(s) <= 90 and not s.endswith(".") and not RANGE_RE.search(s)


def parse_employment(
    lines: list[str], *, today: date, require_title_hint: bool = False
) -> tuple[list[Employment], list[str]]:
    jobs: list[Employment] = []
    warnings: list[str] = []
    prev_header: str | None = None
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        m = RANGE_RE.search(line)
        if not m:
            if _is_header_candidate(line):
                prev_header = line
            continue

        start = parse_date(m.group("a"), today=today)
        end_tok = m.group("b")
        end = parse_date(end_tok, today=today)
        if start is None or end is None:
            continue
        is_current = bool(re.fullmatch(_PRESENT, end_tok.strip(), re.I))
        if not is_current and _has_month(end_tok):
            end = _end_of_month(end)
        if start > end:
            warnings.append(f"Ignored date range with start after end: '{m.group(0)}'")
            continue
        if end > today:
            warnings.append(f"End date '{end_tok}' is in the future; capped at today")
            end = today
            if start > end:
                continue

        remainder = (line[: m.start()] + " " + line[m.end() :]).strip(" ,;:-–—|")
        title, company = _split_title_company(remainder) if re.search(r"[A-Za-z]{3}", remainder) else (None, None)
        if (title is None or company is None) and prev_header:
            t2, c2 = _split_title_company(prev_header)
            title, company = title or t2, company or c2
        if (title is None or company is None) and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if _is_header_candidate(nxt):
                t3, c3 = _split_title_company(nxt)
                title, company = title or t3, company or c3
        if require_title_hint and not (title or _TITLE_RE.search(prev_header or "")):
            continue

        jobs.append(
            Employment(
                title=title,
                company=company,
                start=start,
                end=None if is_current else end,
                is_current=is_current,
                months=months_between(start, end),
                evidence=line[:200],
            )
        )
        prev_header = None
    return jobs, warnings


def total_experience_months(jobs: list[Employment], *, today: date) -> int | None:
    intervals = sorted((j.start, j.end or today) for j in jobs if j.start is not None)
    if not intervals:
        return None
    total_days = 0
    cur_s, cur_e = intervals[0]
    for s, e in intervals[1:]:
        if s <= cur_e + timedelta(days=1):  # overlapping or back-to-back
            cur_e = max(cur_e, e)
        else:
            total_days += (cur_e - cur_s).days
            cur_s, cur_e = s, e
    total_days += (cur_e - cur_s).days
    return max(0, round(total_days / _DAYS_PER_MONTH))


def stated_experience_years(text: str) -> float | None:
    for rx in _STATED_RES:
        m = rx.search(text)
        if m:
            v = float(m.group(1))
            if 0 < v <= 50:
                return v
    return None
