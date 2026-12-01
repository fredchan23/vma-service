"""The found-versus-planted scorer: a fault counts as found only when the suite fails with it on."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import faults_score as score  # noqa: E402

JUNIT = """<testsuites><testsuite>
<testcase classname="tests.api.test_a" name="test_ok"/>
<testcase classname="tests.unit.test_b" name="test_bad"><failure message="x"/></testcase>
<testcase classname="tests.unit.test_c" name="test_worse"><error message="y"/></testcase>
</testsuite></testsuites>"""


@pytest.mark.req("REQ-FLT-02")
@pytest.mark.parametrize(
    ("code", "expected"),
    [(0, "missed"), (1, "caught"), (2, "error"), (4, "error"), (5, "error"), (99, "error")],
)
def test_only_a_failing_suite_counts_as_caught(code, expected):
    assert score.verdict(code) == expected


@pytest.mark.req("REQ-FLT-02")
def test_the_first_failing_test_is_reported(tmp_path):
    xml = tmp_path / "r.xml"
    xml.write_text(JUNIT, encoding="utf-8")
    assert score.first_failure(xml) == "tests.unit.test_b::test_bad"


@pytest.mark.req("REQ-FLT-02")
def test_a_green_or_missing_junit_has_no_failing_test(tmp_path):
    xml = tmp_path / "g.xml"
    xml.write_text(
        '<testsuites><testsuite><testcase classname="a" name="b"/></testsuite></testsuites>'
    )
    assert score.first_failure(xml) is None
    assert score.first_failure(tmp_path / "missing.xml") is None


def result(flag, verdict, test=None):
    return {"flag": flag, "verdict": verdict, "first_failing_test": test}


@pytest.mark.req("REQ-FLT-02")
def test_the_report_counts_caught_against_planted():
    text, ok = score.summarize([result("a", "caught", "t::x"), result("b", "missed")])
    assert "1 of 2 planted faults caught" in text
    assert not ok


@pytest.mark.req("REQ-FLT-02")
def test_everything_caught_is_ok_and_an_error_is_not():
    assert score.summarize([result("a", "caught", "t"), result("b", "caught", "t")])[1]
    assert not score.summarize([result("a", "caught", "t"), result("b", "error")])[1]


@pytest.mark.req("REQ-FLT-02")
def test_no_results_is_not_a_pass():
    assert not score.summarize([])[1]
