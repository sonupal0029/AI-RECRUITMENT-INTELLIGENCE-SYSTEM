"""Split resume text into named sections.

A header is a short line that is (case-insensitively) one of the known section names, optionally
followed by a colon. ``Skills: Python, SQL`` is treated as a header plus inline content.
Text before the first header is the ``header`` section (name, contact details, headline).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_SECTION_NAMES: dict[str, list[str]] = {
    "summary": ["summary", "professional summary", "profile", "career objective", "objective", "about me", "about"],
    "skills": [
        "skills",
        "technical skills",
        "key skills",
        "core skills",
        "core competencies",
        "skills summary",
        "technical expertise",
        "technologies",
        "tech stack",
        "competencies",
    ],
    "experience": [
        "experience",
        "work experience",
        "professional experience",
        "employment history",
        "employment",
        "work history",
        "career history",
        "internships",
        "internship experience",
    ],
    "education": [
        "education",
        "academic qualifications",
        "academics",
        "academic background",
        "qualifications",
        "education and training",
    ],
    "certifications": [
        "certifications",
        "certification",
        "certificates",
        "licenses & certifications",
        "licenses and certifications",
        "courses",
        "training",
        "courses and certifications",
    ],
    "projects": ["projects", "academic projects", "personal projects", "key projects", "selected projects"],
    "languages": ["languages", "language skills", "languages known"],
    "other": [
        "achievements",
        "awards",
        "interests",
        "hobbies",
        "references",
        "publications",
        "volunteering",
        "declaration",
        "activities",
    ],
}

_LOOKUP: dict[str, str] = {name: sec for sec, names in _SECTION_NAMES.items() for name in names}
_HEADER_RE = re.compile(r"^\s*[#\-*•▪■]*\s*([A-Za-z&/ ]{3,40}?)\s*(?::|\s)\s*(.*)$")


@dataclass
class Sections:
    parts: dict[str, list[str]] = field(default_factory=dict)

    def get(self, name: str) -> list[str]:
        return self.parts.get(name, [])

    def text(self, name: str) -> str:
        return "\n".join(self.get(name))

    def __contains__(self, name: str) -> bool:
        return bool(self.parts.get(name))


def _match_header(line: str) -> tuple[str, str] | None:
    stripped = line.strip().rstrip(":").strip()
    key = re.sub(r"\s+", " ", stripped.lower())
    if key in _LOOKUP and len(stripped.split()) <= 5:
        return _LOOKUP[key], ""
    # Inline form: "Skills: Python, SQL" (colon required so prose like "Education was ..." is not a header)
    if ":" in line:
        head, _, rest = line.partition(":")
        key = re.sub(r"\s+", " ", re.sub(r"^[#\-*•▪■\s]+", "", head).strip().lower())
        if key in _LOOKUP and len(key.split()) <= 5:
            return _LOOKUP[key], rest.strip()
    return None


def split_sections(text: str) -> Sections:
    sections = Sections(parts={"header": []})
    current = "header"
    for line in text.split("\n"):
        if not line.strip():
            sections.parts.setdefault(current, []).append("")
            continue
        m = _match_header(line)
        if m:
            current = m[0]
            sections.parts.setdefault(current, [])
            if m[1]:
                sections.parts[current].append(m[1])
            continue
        sections.parts.setdefault(current, []).append(line.strip())
    return sections
