"""Skill taxonomy and matcher.

Matching is token-boundary aware, which fixes the legacy substring bugs:
``java`` no longer matches ``javascript``, ``sql`` no longer matches ``mysql``, ``git`` no longer matches
``github`` and ``c++`` / ``c#`` / ``.net`` / ``node.js`` survive because punctuation is not stripped.

Ambiguous skills (``r``, ``c``, ``go``, ``swift``, ``spring`` ...) are only accepted where the context makes
the meaning clear: inside a skills section or on a delimiter-separated list line.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.schemas.parsed_resume import SkillCategory, SkillEvidence

DATA_FILE = Path(__file__).parent / "data" / "skills.json"
_LIST_DELIMS = re.compile(r"[,|;•·▪/]")


@dataclass(frozen=True)
class _Entry:
    canonical: str
    category: SkillCategory
    ambiguous: bool


class SkillTaxonomy:
    def __init__(self, raw: dict[str, dict]) -> None:  # type: ignore[type-arg]
        self.entries: dict[str, _Entry] = {}
        alias_to_entry: dict[str, _Entry] = {}
        for canonical, meta in raw.items():
            cat = SkillCategory(meta["category"])
            base_amb = bool(meta.get("ambiguous", False))
            amb_aliases = {a.lower() for a in meta.get("ambiguous_aliases", [])}
            self.entries[canonical] = _Entry(canonical, cat, base_amb)
            alias_to_entry[canonical.lower()] = _Entry(canonical, cat, base_amb)
            for alias in meta.get("aliases", []):
                alias_to_entry[alias.lower()] = _Entry(canonical, cat, alias.lower() in amb_aliases or base_amb)
        # Longest aliases first so "spring boot" wins over "spring" and "node.js" over "node".
        self._aliases = sorted(alias_to_entry.items(), key=lambda kv: -len(kv[0]))
        pattern = "|".join(re.escape(a).replace(r"\ ", r"[\s-]+") for a, _ in self._aliases)
        self._regex = re.compile(rf"(?<![A-Za-z0-9+#.\-])(?:{pattern})(?![A-Za-z0-9+#])", re.IGNORECASE)
        self._by_alias = alias_to_entry

    def canonical(self, name: str) -> str | None:
        """Canonical taxonomy name for a skill or alias (case/spacing-insensitive), or None if unknown."""
        key = re.sub(r"[\s-]+", " ", name.strip().lower())
        entry = self._by_alias.get(key) or self._by_alias.get(name.strip().lower())
        return entry.canonical if entry else None

    def find(self, line: str, *, in_skills_section: bool) -> list[tuple[_Entry, int]]:
        """Return (entry, start) for every accepted match in one line."""
        list_like = in_skills_section or len(_LIST_DELIMS.findall(line)) >= 2
        found: list[tuple[_Entry, int]] = []
        taken: list[tuple[int, int]] = []
        for m in self._regex.finditer(line):
            key = re.sub(r"[\s-]+", " ", m.group(0).lower())
            entry = self._by_alias.get(key) or self._by_alias.get(m.group(0).lower())
            if entry is None:
                continue
            # Trailing sentence period is fine; but "c." / "r." in prose is not a skill.
            if entry.ambiguous and not list_like:
                continue
            if any(s <= m.start() < e for s, e in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((entry, m.start()))
        return found

    def extract(self, lines_by_section: dict[str, list[str]]) -> list[SkillEvidence]:
        stats: dict[str, dict] = {}  # type: ignore[type-arg]
        for section, lines in lines_by_section.items():
            if section == "other":
                continue
            for line in lines:
                if not line.strip():
                    continue
                for entry, _ in self.find(line, in_skills_section=section == "skills"):
                    s = stats.setdefault(
                        entry.canonical,
                        {"entry": entry, "mentions": 0, "in_skills": False, "evidence": line.strip()[:160]},
                    )
                    s["mentions"] += 1
                    if section == "skills":
                        s["in_skills"] = True
                        if not s.get("evidence_from_skills"):
                            s["evidence"], s["evidence_from_skills"] = line.strip()[:160], True
        return [
            SkillEvidence(
                name=name,
                category=s["entry"].category,
                mentions=s["mentions"],
                in_skills_section=s["in_skills"],
                evidence=s["evidence"],
            )
            for name, s in sorted(stats.items())
        ]


@lru_cache
def get_taxonomy() -> SkillTaxonomy:
    return SkillTaxonomy(json.loads(DATA_FILE.read_text(encoding="utf-8")))
