"""Certifications, projects, human languages and the summary."""

from __future__ import annotations

import re

from app.nlp.taxonomy import get_taxonomy
from app.schemas.parsed_resume import Certification, Project

_BULLET_RE = re.compile(r"^\s*[•▪■\-*·➢>]\s*")
_CERT_VENDOR_RE = re.compile(
    r"\b(?:AWS|Azure|Google|GCP|Oracle|Cisco|Microsoft|Databricks|Snowflake|Red Hat|CompTIA|Scrum|PMI|ISTQB|Salesforce|Coursera|Udemy|edX)\b",
    re.I,
)
_CERT_WORD_RE = re.compile(r"\b(?:certified|certification|certificate|professional certificate|specialization)\b", re.I)
_CERT_ACRONYMS = re.compile(r"\b(?:PMP|CISSP|CISA|CEH|CCNA|CCNP|CKA|CKAD|CSM|PSM|ITIL)\b")

HUMAN_LANGUAGES = {
    "english",
    "hindi",
    "gujarati",
    "marathi",
    "tamil",
    "telugu",
    "kannada",
    "malayalam",
    "bengali",
    "punjabi",
    "urdu",
    "odia",
    "assamese",
    "sanskrit",
    "french",
    "german",
    "spanish",
    "italian",
    "portuguese",
    "russian",
    "chinese",
    "mandarin",
    "cantonese",
    "japanese",
    "korean",
    "arabic",
    "dutch",
    "swedish",
    "turkish",
    "polish",
    "thai",
    "vietnamese",
    "indonesian",
    "malay",
    "nepali",
    "sinhala",
    "persian",
    "farsi",
    "hebrew",
    "greek",
}


def _strip_bullet(line: str) -> str:
    return _BULLET_RE.sub("", line).strip()


def parse_certifications(section_lines: list[str], all_lines: list[str]) -> list[Certification]:
    out: dict[str, Certification] = {}
    for ln in section_lines:
        s = _strip_bullet(ln)
        if 3 <= len(s) <= 150:
            out.setdefault(s.lower(), Certification(name=s, evidence=ln.strip()[:200]))
    if not section_lines:  # fall back to strong signals elsewhere
        for ln in all_lines:
            s = _strip_bullet(ln)
            if len(s) > 150 or not s:
                continue
            if (_CERT_WORD_RE.search(s) and _CERT_VENDOR_RE.search(s)) or _CERT_ACRONYMS.search(s):
                out.setdefault(s.lower(), Certification(name=s, evidence=ln.strip()[:200]))
    return list(out.values())


def parse_languages(section_lines: list[str]) -> list[str]:
    found: list[str] = []
    for ln in section_lines:
        for part in re.split(r"[,;|•·/\n]|\band\b", ln):
            word = re.sub(r"\([^)]*\)", "", part).strip(" .-:").lower()
            if word in HUMAN_LANGUAGES and word.title() not in found:
                found.append(word.title())
    return found


def parse_projects(lines: list[str]) -> list[Project]:
    tax = get_taxonomy()

    def techs(text: str) -> list[str]:
        return sorted({e.canonical for e, _ in tax.find(text, in_skills_section=False)})

    projects: list[Project] = []
    name: str | None = None
    desc: list[str] = []

    def flush() -> None:
        nonlocal name, desc
        if name:
            d = " ".join(desc).strip() or None
            projects.append(
                Project(name=name[:120], description=d[:500] if d else None, technologies=techs(f"{name} {d or ''}"))
            )
        name, desc = None, []

    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        is_bullet = bool(_BULLET_RE.match(raw))
        text = _strip_bullet(s)
        if not is_bullet and len(text) <= 90 and not text.endswith("."):
            flush()
            name = text
        elif is_bullet and name is None:
            parts = re.split(r":|\s[-–]\s", text, maxsplit=1)
            head, tail = parts[0], (parts[1] if len(parts) > 1 else "")
            name = head.strip()
            if tail.strip():
                desc.append(tail.strip())
        else:
            desc.append(text)
    flush()
    return projects


def parse_summary(lines: list[str]) -> str | None:
    text = " ".join(ln.strip() for ln in lines if ln.strip())
    return text[:600] if text else None
