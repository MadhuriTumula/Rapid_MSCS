"""Phase 12 review of the saved pipeline."""

from pathlib import Path

from evaluation.review import run_review

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_saved_pipeline_passes_the_phase12_review() -> None:
    checks = run_review(PROJECT_ROOT)
    failed = [f"{item.name}: {item.detail}" for item in checks if not item.passed]
    assert failed == []
    assert {item.name for item in checks} == {
        "required files",
        "coordinate reference systems",
        "road network",
        "spatial join",
        "order reproducibility",
        "store assignment",
        "dispatch constraints",
        "simulation events",
        "financial formulas",
    }
