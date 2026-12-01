"""Phase 13 writes the report and slides from saved tables."""

from pathlib import Path

from evaluation.phase13 import run_phase13

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_HEADINGS = (
    "## 1. Abstract",
    "## 6. Background and literature review",
    "## 13. Delivery optimization methodology",
    "## 17. Results",
    "## 18. Strategy comparison",
    "## 19. Sensitivity analysis",
    "## 22. Conclusion",
    "## 24. References",
)


def test_report_uses_saved_results_and_required_sections() -> None:
    result = run_phase13(PROJECT_ROOT)
    report = Path(result["report"]).read_text(encoding="utf-8")
    slides = Path(result["slides"]).read_text(encoding="utf-8")
    for heading in REQUIRED_HEADINGS:
        assert heading in report
    assert "14.33" in report
    assert "unavailable" in report
    assert "lorem" not in report.lower()
    assert "../charts/simulation_sla_share_chart.html" in slides
    assert "../maps/store_locations_map.html" in slides
    assert "not a retailer partnership" in slides.lower() or "Not a retailer partnership" in slides
