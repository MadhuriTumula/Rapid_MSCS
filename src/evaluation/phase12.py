"""Run Phase 12: review the pipeline, run the unit tests, and write the testing report.

Execute from the repository root:

    .venv/bin/python -m evaluation.phase12
"""

import subprocess
import sys
from pathlib import Path

from evaluation.review import run_review
from utils.config import load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging


def run_phase12(project_root: Path | None = None) -> dict[str, object]:
    """Review saved outputs, run pytest, and write documentation/testing_report.md."""
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    checks = run_review(config.project_root)
    failed = [item.name for item in checks if not item.passed]
    review_error = "" if not failed else "failed checks: " + ", ".join(failed)
    tests = _pytest(config.project_root)
    report = config.project_root / "documentation" / "testing_report.md"
    report.write_text(_report(checks, review_error, tests), encoding="utf-8")
    if review_error or tests["returncode"] != 0:
        raise ProjectError(f"Phase 12 did not pass. See {report}")
    logger.info("Phase 12 checks=%s tests=%s", len(checks), tests["summary"])
    return {"checks": len(checks), "tests": tests["summary"], "report": str(report)}


def _pytest(root: Path) -> dict[str, object]:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--tb=line"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    text = (completed.stdout + "\n" + completed.stderr).strip()
    summary = next((line for line in reversed(text.splitlines()) if "passed" in line or "failed" in line), "pytest produced no summary")
    return {"returncode": completed.returncode, "summary": summary, "output": text}


def _report(checks, review_error: str, tests: dict[str, object]) -> str:
    lines = [
        "# Testing report",
        "",
        "Phase 12 reviews the saved pipeline and runs the unit tests. It does not download data and it does not overwrite experimental outputs.",
        "",
        "## Pipeline review",
        "",
    ]
    if review_error:
        lines.append(f"The review stopped: {review_error}")
        lines.append("")
    if checks:
        lines.append("| Check | Result | Detail |")
        lines.append("|---|---|---|")
        for item in checks:
            lines.append(f"| {item.name} | {'pass' if item.passed else 'fail'} | {item.detail} |")
        lines.append("")
    lines.extend(
        [
            "## Unit tests",
            "",
            f"Command: `.venv/bin/python -m pytest`",
            "",
            f"Result: {tests['summary']}",
            "",
            "```",
            str(tests["output"])[-4000:],
            "```",
            "",
            "## What this does not re-run",
            "",
            "Phases 1 and 2 are checked from their saved files, including the coordinate reference systems and the road-edge travel times. "
            "Phases 6, 7, and 10 are not solved again here. Their constraints and labels are checked on the saved tables, and their algorithms are covered by the unit tests. "
            "The order file is regenerated from the saved households and compared with the saved orders. "
            "The cost table is repriced from the saved simulation and compared with the published means.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 12 testing and reproducibility review")
    parser.parse_args(argv)
    result = run_phase12()
    print(f"Phase 12 checks: {result['checks']}.")
    print(result["tests"])
    print(f"Report: {result['report']}")


if __name__ == "__main__":
    main()
