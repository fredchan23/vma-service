"""The OpenCV wheel bundles its own FFmpeg, so decoding can change between releases (REQ-DET-08).

The SUT, the test suite and (from task 1.1) the clip tools must therefore pin identical
versions of opencv-python-headless and numpy. This test fails if they drift apart.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# Add tests/tools/requirements.txt here in task 1.1, when that file is created.
PIN_FILES = [
    "sut/analytics-service/requirements.txt",
    "tests/requirements.txt",
]
PINNED_PACKAGES = ("opencv-python-headless", "numpy")


def parse_pins(text: str) -> dict[str, str]:
    """Return {normalised package name: version} for every `name==version` line."""
    pins = {}
    for line in text.splitlines():
        match = re.match(r"^\s*([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*==\s*([^\s#;]+)", line)
        if match:
            pins[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2)
    return pins


def mismatches(files: dict[str, str]) -> list[str]:
    """Describe every package whose pin is missing from, or differs between, the given files."""
    parsed = {name: parse_pins(text) for name, text in files.items()}
    problems = []
    for package in PINNED_PACKAGES:
        versions = {name: pins.get(package) for name, pins in parsed.items()}
        if None in versions.values() or len(set(versions.values())) != 1:
            problems.append(f"{package}: {versions}")
    return problems


@pytest.mark.req("REQ-DET-08")
def test_opencv_and_numpy_pins_are_identical_across_files():
    files = {path: (REPO_ROOT / path).read_text(encoding="utf-8") for path in PIN_FILES}
    assert mismatches(files) == []


@pytest.mark.req("REQ-DET-08")
def test_checker_reports_a_version_mismatch():
    files = {
        "a": "opencv-python-headless==4.14.0.94\nnumpy==2.5.5\n",
        "b": "opencv-python-headless==4.13.0.92\nnumpy==2.5.5\n",
    }
    problems = mismatches(files)
    assert len(problems) == 1
    assert problems[0].startswith("opencv-python-headless")


@pytest.mark.req("REQ-DET-08")
def test_checker_reports_a_missing_pin():
    files = {
        "a": "opencv-python-headless==4.14.0.94\nnumpy==2.5.5\n",
        "b": "numpy==2.5.5\n",
    }
    assert [p.split(":")[0] for p in mismatches(files)] == ["opencv-python-headless"]


@pytest.mark.req("REQ-DET-08")
def test_checker_ignores_name_case_extras_and_comments():
    files = {
        "a": "# comment\nOpenCV_Python_Headless==4.14.0.94  # pinned\nNumPy==2.5.5\n",
        "b": "opencv-python-headless==4.14.0.94\nnumpy==2.5.5\n",
    }
    assert mismatches(files) == []
