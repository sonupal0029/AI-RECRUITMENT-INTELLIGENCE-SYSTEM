"""Contact details: email, phone (validated, international), links, location, name.

Name extraction is rule-based on the top of the document first; spaCy PERSON is only a lower-confidence
fallback. The name is never used for matching or scoring - only to identify the record for recruiters.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Any

import phonenumbers

from app.schemas.parsed_resume import Contact, NameSource

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[\w-]+\.)?linkedin\.com/(?:in|pub)/[\w\-%]+/?", re.I)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w\-]+/?(?![\w/-])", re.I)
_LOCATION_LABEL_RE = re.compile(r"^(?:location|address|city|current location|based in)\s*[:\-]\s*(.+)$", re.I)
_CITY_RE = re.compile(r"^[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){0,2}, [A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]+){0,2}$")

_NOT_NAME_WORDS = {
    "resume",
    "curriculum",
    "vitae",
    "cv",
    "profile",
    "summary",
    "objective",
    "contact",
    "email",
    "phone",
    "mobile",
    "address",
    "skills",
    "experience",
    "education",
    "engineer",
    "developer",
    "analyst",
    "manager",
    "scientist",
    "consultant",
    "architect",
    "intern",
    "lead",
    "senior",
    "junior",
    "data",
    "software",
    "full",
    "stack",
    "backend",
    "frontend",
    "specialist",
    "administrator",
    "designer",
    "officer",
    "director",
    "student",
    "fresher",
    "page",
}


def extract_emails(text: str) -> list[str]:
    seen: list[str] = []
    for m in _EMAIL_RE.findall(text):
        e = m.lower().rstrip(".")
        if e not in seen:
            seen.append(e)
    return seen


def extract_phone(text: str, default_region: str | None) -> tuple[str | None, str | None]:
    """Return (E.164, raw). Only numbers phonenumbers validates are returned as E.164; a plausible but
    invalid number is returned as raw only, so nothing is invented."""
    try:
        for match in phonenumbers.PhoneNumberMatcher(text, default_region, leniency=phonenumbers.Leniency.VALID):
            return phonenumbers.format_number(
                match.number, phonenumbers.PhoneNumberFormat.E164
            ), match.raw_string.strip()
        for match in phonenumbers.PhoneNumberMatcher(text, default_region, leniency=phonenumbers.Leniency.POSSIBLE):
            return None, match.raw_string.strip()
    except Exception:  # pragma: no cover - library edge cases
        logger.debug("phone extraction failed", exc_info=True)
    return None, None


def extract_links(text: str) -> tuple[str | None, str | None]:
    li = _LINKEDIN_RE.search(text)
    gh = _GITHUB_RE.search(text)
    return (li.group(0) if li else None), (gh.group(0) if gh else None)


def extract_location(header_lines: list[str]) -> str | None:
    for line in header_lines[:12]:
        m = _LOCATION_LABEL_RE.match(line.strip())
        if m:
            return m.group(1).split("|")[0].strip()[:100] or None
    for line in header_lines[:8]:
        for seg in re.split(r"\s*[|•·▪]\s*", line):
            seg = seg.strip()
            if (
                _CITY_RE.match(seg)
                and "@" not in seg
                and not any(w in seg.lower() for w in ("university", "institute", "college"))
            ):
                return seg
    return None


def _looks_like_name(line: str) -> bool:
    line = line.strip()
    if not line or any(ch.isdigit() for ch in line) or "@" in line or len(line) > 50:
        return False
    tokens = line.replace(".", " ").replace(",", " ").split()
    if not 2 <= len(tokens) <= 4:
        return False
    if any(t.lower() in _NOT_NAME_WORDS for t in tokens):
        return False
    if not all(re.fullmatch(r"[A-Za-z'’-]+", t) for t in tokens):
        return False
    return all(t[0].isupper() for t in tokens)


def _tidy_name(line: str) -> str:
    name = re.sub(r"\s+", " ", line.strip())
    return name.title() if name.isupper() else name


@lru_cache
def _spacy() -> Any | None:
    try:
        import spacy

        return spacy.load("en_core_web_sm", disable=["lemmatizer", "parser"])
    except Exception:
        logger.warning("spaCy model en_core_web_sm unavailable; NER name fallback disabled")
        return None


def extract_name(header_lines: list[str]) -> tuple[str | None, NameSource | None]:
    top = [ln for ln in header_lines if ln.strip()][:6]
    for line in top:
        # Allow "Jane Testwell | jane@x.test": take the first segment.
        first = re.split(r"\s*[|•·▪]\s*", line)[0]
        first = re.sub(r"^(?:name\s*[:\-]\s*)", "", first, flags=re.I)
        if _looks_like_name(first):
            return _tidy_name(first), NameSource.HEADER
    nlp = _spacy()
    if nlp is not None:
        doc = nlp("\n".join(top[:8]))
        for ent in doc.ents:
            if ent.label_ == "PERSON" and 2 <= len(ent.text.split()) <= 4 and "\n" not in ent.text:
                return ent.text.strip(), NameSource.NER
    return None, None


def extract_contact(text: str, header_lines: list[str], default_region: str | None) -> Contact:
    emails = extract_emails(text)
    phone, raw = extract_phone(text, default_region)
    li, gh = extract_links(text)
    name, source = extract_name(header_lines)
    return Contact(
        name=name,
        name_source=source,
        email=emails[0] if emails else None,
        other_emails=emails[1:],
        phone=phone,
        phone_raw=raw,
        location=extract_location(header_lines),
        linkedin=li,
        github=gh,
    )
