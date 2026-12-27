from datetime import date
from typing import Any

import pytest

from app.nlp import contact, education, entities, experience
from app.nlp.normalizer import normalize_for_parsing
from app.nlp.parser import ResumeParser
from app.nlp.sections import split_sections
from app.nlp.taxonomy import get_taxonomy
from app.schemas.parsed_resume import EducationLevel, ParsedResume
from tests.fixtures import resume_texts as R

TODAY = R.TODAY


def parse(text: str) -> ParsedResume:
    return ResumeParser(today=TODAY).parse(text)


# ------------------------------------------------------------------ end-to-end accuracy
def test_standard_resume_field_accuracy() -> None:
    r = parse(R.STANDARD)
    e: dict[str, Any] = R.STANDARD_EXPECT
    assert r.contact.name == e["name"] and r.contact.email == e["email"]
    assert r.contact.phone == e["phone"] and r.contact.location == e["location"]
    assert e["skills"] <= r.skill_names()
    assert not (e["not_skills"] & r.skill_names())
    assert len(r.employment) == e["n_jobs"] and r.highest_education == e["highest"]
    assert r.languages == e["languages"]
    assert r.total_experience_months == e["months"]
    assert r.stated_experience_years == 6.0
    assert r.employment[0].is_current and r.employment[0].end is None
    assert r.employment[1].company == "Beta Systems" and r.employment[1].title == "Data Engineer"
    assert r.certifications[0].name.startswith("AWS Certified Developer")
    assert r.projects[0].name == "Resume Ranker" and {"fastapi", "mongodb", "spacy"} <= set(r.projects[0].technologies)
    assert r.unknown_fields == []


def test_caps_headings_and_pipe_tables() -> None:
    r = parse(R.CAPS_TABLE)
    assert r.contact.name == "Rahul Vermafake"
    assert r.contact.email == "rahul.v@example.test" and r.contact.phone == "+919123456780"
    assert {"sql", "tableau", "power bi", "excel", "agile"} <= r.skill_names()
    assert r.highest_education is EducationLevel.MASTERS
    levels = {x.level for x in r.education}
    assert levels == {EducationLevel.MASTERS, EducationLevel.BACHELORS}
    assert r.total_experience_months == 6 * 12  # 2017-2020 + 2020-2023, year-only dates are mid-year


def test_freeform_resume_without_headings_warns_and_still_finds_basics() -> None:
    r = parse(R.FREEFORM)
    assert r.contact.name == "Priya Samplestein" and r.contact.email == "priya.s@example.test"
    assert {"python", "django", "postgresql", "docker"} <= r.skill_names()
    assert any("No section headings" in w for w in r.warnings)
    assert len(r.employment) == 1 and r.employment[0].title == "Software Developer"
    assert r.total_experience_months == 42  # Mar 2019 -> end of Aug 2022, inclusive


def test_minimal_resume_is_unknown_not_zero() -> None:
    r = parse(R.MINIMAL)
    assert r.total_experience_months is None and r.total_experience_years is None
    assert r.highest_education is None and r.employment == [] and r.skills == []
    assert {"email", "phone", "skills", "education", "employment", "total_experience"} <= set(r.unknown_fields)
    assert "name" not in r.unknown_fields


def test_fresher_overlap_future_date_and_phone_region() -> None:
    r = parse(R.FRESHER)
    assert r.contact.phone == "+14155550100"
    assert len(r.employment) == 2
    assert any("future" in w for w in r.warnings)
    # Overlapping internships are counted once and the future end is capped at TODAY.
    assert r.total_experience_months == experience.months_between(date(2024, 6, 1), TODAY)
    assert r.highest_education is EducationLevel.BACHELORS
    assert "go" in r.skill_names() and "r" in r.skill_names()  # ambiguous, but inside a skills list


def test_lookalikes_do_not_match() -> None:
    r = parse(R.LOOKALIKES)
    names = r.skill_names()
    assert "javascript" in names and "mysql" in names
    assert not ({"java", "sql", "git", "go", "r", "spring", "c"} & names)


def test_parser_never_crashes_on_garbage() -> None:
    for junk in ["", "   \n\n  ", "@@@@ ### 1234", "A" * 5000, "\x00\x01 Skills:", "Skills:\nExperience:\nEducation:"]:
        assert isinstance(parse(junk), ParsedResume)


def test_schema_has_no_protected_attribute_fields() -> None:
    forbidden = {
        "age",
        "gender",
        "sex",
        "dob",
        "birth",
        "religion",
        "ethnicity",
        "nationality",
        "marital",
        "photo",
        "disability",
    }

    def names(model: type[Any]) -> set[str]:
        out: set[str] = set()
        for n, f in model.model_fields.items():
            out.add(n.lower())
            for arg in getattr(f.annotation, "__args__", ()):
                if hasattr(arg, "model_fields"):
                    out |= names(arg)
        return out

    from app.schemas import parsed_resume as pr

    fields = set()
    for m in (pr.ParsedResume, pr.Contact, pr.Education, pr.Employment, pr.SkillEvidence):
        fields |= names(m)
    tokens = {tok for f in fields for tok in f.split("_")}
    assert not (tokens & forbidden), tokens & forbidden


# ------------------------------------------------------------------ units
def test_normalizer_preserves_programming_punctuation() -> None:
    out = normalize_for_parsing("C++, C#, .NET and Node.js\u00a0 dev-\nops")
    assert "C++" in out and "C#" in out and ".NET" in out and "Node.js" in out and "devops" in out


def test_sections_inline_and_headings() -> None:
    s = split_sections("Jane Doe\nSkills: Python, SQL\nEXPERIENCE\nDev at X 2020 - 2021\nEducation was great fun")
    assert s.get("header") == ["Jane Doe"]
    assert s.get("skills") == ["Python, SQL"] and "experience" in s
    assert "Education was great fun" in s.get("experience")  # prose is not mistaken for a header


@pytest.mark.parametrize(
    "line,expected",
    [
        ("Java and JavaScript", {"java", "javascript"}),
        ("MySQL, PostgreSQL, SQL Server", {"mysql", "postgresql", "sql server"}),
        ("Used GitHub Actions for CI/CD", {"github actions", "ci/cd"}),
        ("C++/C# developer, .NET Core", {"c++", "c#", ".net"}),
        ("scikit-learn, sklearn and Hugging Face", {"scikit-learn", "hugging face"}),
        ("Spring Boot microservices", {"spring boot"}),
        ("Built REST APIs in Node.js", {"rest api", "node.js"}),
    ],
)
def test_taxonomy_matches(line: str, expected: set[str]) -> None:
    got = {e.canonical for e, _ in get_taxonomy().find(line, in_skills_section=False)}
    assert got == expected


def test_taxonomy_ambiguous_requires_list_context() -> None:
    t = get_taxonomy()
    assert not t.find("I will go and read about R today", in_skills_section=False)
    assert {e.canonical for e, _ in t.find("Python, R, Go", in_skills_section=False)} >= {"r", "go"}


@pytest.mark.parametrize(
    "tok,expected",
    [
        ("Jan 2020", date(2020, 1, 1)),
        ("September 2019", date(2019, 9, 1)),
        ("Sept. 2019", date(2019, 9, 1)),
        ("03/2021", date(2021, 3, 1)),
        ("2018", date(2018, 7, 1)),
        ("Present", TODAY),
        ("till date", TODAY),
        ("13/2020", None),
        ("hello", None),
    ],
)
def test_parse_date(tok: str, expected: date | None) -> None:
    assert experience.parse_date(tok, today=TODAY) == expected


def test_union_of_overlapping_jobs() -> None:
    jobs, _ = experience.parse_employment(
        ["Engineer, A Corp, Jan 2020 - Dec 2021", "Consultant, B Corp, Jun 2021 - Jun 2022"], today=TODAY
    )
    assert experience.total_experience_months(jobs, today=TODAY) == 30  # Jan 2020 -> end of Jun 2022, not 24 + 12


def test_reversed_dates_are_ignored_with_warning() -> None:
    jobs, w = experience.parse_employment(["Engineer, A Corp, 2022 - 2019"], today=TODAY)
    assert jobs == [] and w


def test_stated_experience_kept_separate_and_bounded() -> None:
    assert experience.stated_experience_years("over 5+ years of experience") == 5.0
    assert experience.stated_experience_years("experience of 3 years in QA") == 3.0
    assert experience.stated_experience_years("99 years of experience") is None
    assert experience.stated_experience_years("no claim here") is None


def test_education_short_forms_only_inside_education_section() -> None:
    assert education.parse_education(["MS Excel and MS Word expert"], in_education_section=False) == []
    got = education.parse_education(
        ["M.E. in Electronics, Sample Institute of Technology, 2012"], in_education_section=True
    )
    assert got[0].level is EducationLevel.MASTERS and got[0].end_year == 2012


def test_education_levels_and_institution() -> None:
    e = education.parse_education(["Ph.D. in Physics", "Sample University, 2019"], in_education_section=True)[0]
    assert e.level is EducationLevel.DOCTORATE and e.field == "Physics"
    assert e.institution == "Sample University" and e.end_year == 2019
    assert (
        education.parse_education(["Diploma in Mechanical Engineering"], in_education_section=True)[0].level
        is EducationLevel.DIPLOMA
    )


def test_phone_validation_does_not_invent_numbers() -> None:
    assert contact.extract_phone("call 12345", "IN") == (None, None)
    e164, raw = contact.extract_phone("tel 98765 43210", "IN")
    assert e164 == "+919876543210" and raw


def test_email_extraction_lowercases_and_dedupes() -> None:
    assert contact.extract_emails("A@X.test, a@x.test; b@y.test.") == ["a@x.test", "b@y.test"]


def test_name_not_taken_from_job_title_or_heading() -> None:
    assert contact.extract_name(["Resume", "Senior Data Engineer", "Jane Testwell"])[0] == "Jane Testwell"
    assert contact.extract_name(["CURRICULUM VITAE", "5 years experience"])[0] not in {
        "Curriculum Vitae",
        "5 years experience",
    }


def test_languages_ignore_programming_languages() -> None:
    assert entities.parse_languages(["Python, Java, English (Fluent), French and German"]) == [
        "English",
        "French",
        "German",
    ]
