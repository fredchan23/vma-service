"""Found-versus-planted score for the fault matrix (REQ-FLT-02, REQ-FLT-03).

`record` turns one pytest run with one planted fault on into a small JSON result; `report` reads all
results and prints a markdown table. A fault is *caught* when the suite fails with it on (pytest
exit code 1) and *missed* when the suite stays green. Any other exit code means the run itself
broke (the stack did not start, pytest crashed), which proves nothing either way.

    python tests/tools/faults_score.py record <flag> <pytest-exit-code> <junit.xml> <out.json>
    python tests/tools/faults_score.py report <results-dir>      (exit 1 unless all are caught)
"""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def first_failure(junit_xml: Path) -> str | None:
    """`classname::name` of the first failed or errored test in a JUnit file, if any."""
    if not junit_xml.exists():
        return None
    for case in ET.parse(junit_xml).getroot().iter("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            return f"{case.get('classname')}::{case.get('name')}"
    return None


def verdict(exit_code: int) -> str:
    return {0: "missed", 1: "caught"}.get(exit_code, "error")


def record(flag: str, exit_code: int, junit_xml: Path) -> dict:
    return {
        "flag": flag,
        "verdict": verdict(exit_code),
        "pytest_exit_code": exit_code,
        "first_failing_test": first_failure(junit_xml),
    }


def summarize(results: list[dict]) -> tuple[str, bool]:
    """(markdown report, every fault caught)."""
    results = sorted(results, key=lambda r: r["flag"])
    caught = sum(r["verdict"] == "caught" for r in results)
    lines = [
        f"## Found vs planted: {caught} of {len(results)} planted faults caught",
        "",
        "| Fault | Verdict | First failing test |",
        "|-------|---------|--------------------|",
    ]
    for r in results:
        test = f"`{r['first_failing_test']}`" if r["first_failing_test"] else ""
        lines.append(f"| `{r['flag']}` | {r['verdict']} | {test} |")
    return "\n".join(lines) + "\n", caught == len(results) and bool(results)


def main(argv: list[str]) -> int:
    if len(argv) == 6 and argv[1] == "record":
        _, _, flag, code, junit, out = argv
        Path(out).write_text(
            json.dumps(record(flag, int(code), Path(junit)), indent=2) + "\n", encoding="utf-8"
        )
        return 0
    if len(argv) == 3 and argv[1] == "report":
        files = sorted(Path(argv[2]).glob("*.json"))
        text, ok = summarize([json.loads(f.read_text(encoding="utf-8")) for f in files])
        print(text)
        return 0 if ok else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
