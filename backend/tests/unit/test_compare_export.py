import csv
import io
import json
from typing import Any

import pytest
from openpyxl import load_workbook

from app.core.errors import ValidationFailed
from app.ranking.compare import compare_candidates
from app.ranking.export import limitations, safe_cell, to_csv, to_json, to_xlsx
from app.ranking.service import build_pool, rank_candidates
from tests.fixtures.matching import entries_for, make_job, make_resume, sample_pool


@pytest.fixture(scope="module")
def ctx() -> Any:
    job, entries = sample_pool()
    pool = build_pool(job, entries)
    return job, pool, rank_candidates(job, entries).items


# ---------------------------------------------------------------- comparison
def test_compare_rows_best_markers_and_skill_matrix(ctx: Any) -> None:
    job, pool, _ = ctx
    r = compare_candidates(job, pool, ["a", "b", "c"])
    row = {x.label: x for x in r.rows}
    assert row["Overall score (0-100)"].best == [0] and row[
        "Mandatory skills matched"
    ].values == [
        "4 of 4",
        "2 of 4",
        "4 of 4",
    ]
    assert row["Mandatory skills matched"].best == [0, 2]
    assert row["Experience (years, dated)"].values == ["10", "3", "unknown"]
    assert r.skill_matrix["spark"] == ["yes", "no", "yes"] and r.skill_matrix[
        "airflow"
    ] == ["yes", "no", "no"]
    assert r.ranks == [1, 3, 2] and r.names[0] == "Alice Alpha"
    assert any(
        "'spark'" in d
        and "has: Alice Alpha, Cara Gamma" in d
        and "not found: Bob Beta" in d
        for d in r.differences
    )
    assert any(d.startswith("Score spread") for d in r.differences)


def test_compare_marks_unknown_skills_instead_of_no(ctx: Any) -> None:
    job, pool, _ = ctx
    r = compare_candidates(job, pool, ["a", "e"])
    assert r.skill_matrix["python"] == ["yes", "unknown"]
    assert next(x for x in r.rows if x.label.startswith("Overall")).values[
        1
    ] == "not scored"


def test_compare_equal_values_have_no_best() -> None:
    job = make_job()
    pool = build_pool(
        job,
        entries_for(job, {"x": make_resume("X One"), "y": make_resume("Y Two")}),
    )
    r = compare_candidates(job, pool, ["x", "y"])
    assert next(x for x in r.rows if x.label.startswith("Overall")).best == []


@pytest.mark.parametrize(
    "ids",
    [["a"], ["a", "a"], ["a", "b", "c", "d", "e", "a"], ["a", "nope"]],
)
def test_compare_validates_selection(ctx: Any, ids: list[str]) -> None:
    job, pool, _ = ctx
    with pytest.raises(ValidationFailed):
        compare_candidates(job, pool, ids)


# ---------------------------------------------------------------- exports
def parse_csv(data: bytes) -> list[dict[str, str]]:
    assert data.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def test_csv_content_and_unknown_markers(ctx: Any) -> None:
    _, _, items = ctx
    rows = parse_csv(to_csv(items))
    assert len(rows) == 5 and rows[0]["Rank"] == "1" and rows[0][
        "Score (0-100)"
    ] == "100.0"
    last = rows[-1]
    assert (
        last["Rank"] == "not ranked"
        and last["Score (0-100)"] == "not scored"
        and last["Needs review"] == "yes"
    )
    c = next(r for r in rows if r["Candidate ID"] == "c")
    assert (
        c["Experience (years)"] == "unknown"
        and c["Education match %"] == "unknown"
    )  # not 0
    assert "Email" not in rows[0]


def test_contact_details_only_when_requested(ctx: Any) -> None:
    _, _, items = ctx
    assert "@" not in to_csv(items).decode()
    assert "alice@example.test" in to_csv(items, include_contact=True).decode()


def test_csv_blocks_formula_injection() -> None:
    job = make_job()
    evil = make_resume('=HYPERLINK("http://evil.test","click")', skills=("python",))
    page = rank_candidates(job, entries_for(job, {"+cmd|calc": evil})).items
    row = parse_csv(to_csv(page))[0]
    assert row["Name"].startswith("'=") and row["Candidate ID"].startswith("'+")


@pytest.mark.parametrize(
    "v,out",
    [
        ("=1+1", "'=1+1"),
        ("+1", "'+1"),
        ("-2", "'-2"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tx", "'\tx"),
        ("plain", "plain"),
        (5, 5),
        (None, None),
    ],
)
def test_safe_cell(v: Any, out: Any) -> None:
    assert safe_cell(v) == out


def test_xlsx_structure_and_injection_safety(ctx: Any) -> None:
    job, _, items = ctx
    wb = load_workbook(
        io.BytesIO(to_xlsx(items, job, embedder="lexical-hash-v1"))
    )
    assert wb.sheetnames == ["Ranking", "Job", "Data limitations"]
    ws = wb["Ranking"]
    assert ws.max_row == 6 and ws["A1"].value == "Rank" and ws["A2"].value == 1

    job_data: dict[Any, Any] = {}
    for row in wb["Job"].iter_rows(values_only=True):
        if row[0] is not None:
            job_data[row[0]] = row[1]
    assert job_data["Job ID"] == "job-1"

    assert any(
        isinstance(r[0], str) and "word-overlap" in r[0]
        for r in wb["Data limitations"].iter_rows(values_only=True)
    )

    job2 = make_job()
    evil = rank_candidates(
        job2, entries_for(job2, {"x": make_resume("=cmd|' /C calc'!A0")})
    ).items
    cell = load_workbook(io.BytesIO(to_xlsx(evil, job2)))["Ranking"]["C2"]
    assert cell.data_type != "f"
    assert isinstance(cell.value, str) and cell.value.startswith("'=")


def test_json_export_has_job_limitations_and_no_email_by_default(
    ctx: Any,
) -> None:
    job, _, items = ctx
    doc = json.loads(to_json(items, job, embedder="sentence-transformers:m"))
    assert doc["job"]["id"] == "job-1" and doc["job"]["weights"]["skills"] == 40
    assert len(doc["candidates"]) == 5 and "email" not in doc["candidates"][0]
    assert any("not hiring decisions" in x for x in doc["limitations"]) and any(
        "sentence-transformers:m" in x for x in doc["limitations"]
    )
    assert "email" in json.loads(
        to_json(items, job, include_contact=True)
    )["candidates"][0]


def test_limitations_always_state_decision_support_and_unknown_handling() -> None:
    text = " ".join(limitations(None))
    assert (
        "decision support" in text
        and "excluded from the score, not counted against" in text
        and "Protected characteristics" in text
    )
