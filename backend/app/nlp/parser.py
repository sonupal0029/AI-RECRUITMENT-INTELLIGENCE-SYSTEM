"""ResumeParser: raw extracted text -> ParsedResume.

Deterministic and offline (spaCy is only a fallback for the candidate name). Nothing is inferred
beyond what the text states; absent fields stay unknown.
"""

from __future__ import annotations

import logging
from datetime import date

from app.nlp import contact, education, entities, experience
from app.nlp.normalizer import normalize_for_parsing
from app.nlp.sections import split_sections
from app.nlp.taxonomy import SkillTaxonomy, get_taxonomy
from app.schemas.parsed_resume import ParsedResume

logger = logging.getLogger(__name__)


class ResumeParser:
    def __init__(
        self,
        *,
        default_phone_region: str | None = "IN",
        today: date | None = None,
        taxonomy: SkillTaxonomy | None = None,
    ) -> None:
        self.default_phone_region = default_phone_region
        self._today = today
        self.taxonomy = taxonomy or get_taxonomy()

    @property
    def today(self) -> date:
        return self._today or date.today()

    def parse(self, raw_text: str) -> ParsedResume:
        text = normalize_for_parsing(raw_text)
        if not text:
            return ParsedResume(warnings=["Empty resume text"])
        sections = split_sections(text)
        warnings: list[str] = []
        if len([k for k, v in sections.parts.items() if v and k != "header"]) == 0:
            warnings.append("No section headings detected; results may be incomplete")

        header = sections.get("header")
        contact_info = contact.extract_contact(text, header, self.default_phone_region)

        skills = self.taxonomy.extract(sections.parts)

        edu_in_section = "education" in sections
        edu_lines = (
            sections.get("education")
            if edu_in_section
            else [ln for k, v in sections.parts.items() if k not in ("other",) for ln in v]
        )
        edu = education.parse_education(edu_lines, in_education_section=edu_in_section)

        if "experience" in sections:
            jobs, w = experience.parse_employment(sections.get("experience"), today=self.today)
        else:
            fallback = [
                ln
                for k, v in sections.parts.items()
                if k not in ("education", "projects", "certifications", "other")
                for ln in v
            ]
            jobs, w = experience.parse_employment(fallback, today=self.today, require_title_hint=True)
            if jobs:
                w.append("No experience section found; employment inferred from dated lines with job titles")
        warnings.extend(w)

        all_lines = [ln for v in sections.parts.values() for ln in v]
        return ParsedResume(
            contact=contact_info,
            summary=entities.parse_summary(sections.get("summary")),
            skills=skills,
            education=edu,
            employment=jobs,
            certifications=entities.parse_certifications(sections.get("certifications"), all_lines),
            projects=entities.parse_projects(sections.get("projects")),
            languages=entities.parse_languages(sections.get("languages")),
            total_experience_months=experience.total_experience_months(jobs, today=self.today),
            stated_experience_years=experience.stated_experience_years(text),
            warnings=warnings,
        )
