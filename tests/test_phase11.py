"""Phase 11 dashboard: saved outputs are read, not recalculated."""

import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "dashboard"))

from reader import (  # noqa: E402
    evidence_phrase,
    file_status,
    project_root,
    read_html,
    read_table,
    select_rows,
)


def test_project_root_is_the_repository() -> None:
    assert project_root(Path(__file__)) == PROJECT_ROOT


def test_missing_output_is_not_replaced() -> None:
    assert read_table(PROJECT_ROOT, "results/tables/does_not_exist.csv") is None
    assert file_status(PROJECT_ROOT, "results/tables/does_not_exist.csv") == "missing"


def test_saved_comparison_keeps_its_values() -> None:
    frame = read_table(PROJECT_ROOT, "results/tables/final_strategy_comparison.csv")
    assert frame is not None
    selected = select_rows(frame, "medium", "store_anchored")
    assert selected is not None
    assert len(selected) == 1
    assert float(selected.iloc[0]["cost_per_completed_order_usd"]) == pytest.approx(14.3295)
    assert evidence_phrase("simulated_result") == "simulated, not observed"
    assert evidence_phrase("assumed_input") == "assumed (assumed_input)"
    assert evidence_phrase("public_source") == "sourced (public_source)"


def test_large_map_is_not_embedded_automatically() -> None:
    assert read_html(PROJECT_ROOT, "results/maps/service_area_map.html") is None
    assert "too large" in file_status(PROJECT_ROOT, "results/maps/service_area_map.html")
    assert read_html(PROJECT_ROOT, "results/maps/store_locations_map.html")


def test_dashboard_renders_without_changing_tables() -> None:
    from streamlit.testing.v1 import AppTest

    before = (PROJECT_ROOT / "results/tables/simulation_summary.csv").read_bytes()
    app = AppTest.from_file(str(PROJECT_ROOT / "dashboard/app.py"), default_timeout=30)
    app.run()
    assert not app.exception
    assert app.title[0].value.startswith("Geospatial cost optimization")
    assert (PROJECT_ROOT / "results/tables/simulation_summary.csv").read_bytes() == before


def test_section_selector_reaches_financial_results() -> None:
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(PROJECT_ROOT / "dashboard/app.py"), default_timeout=30)
    app.run()
    app.sidebar.radio[0].set_value("Financial").run()
    assert not app.exception
    titles = [item.value for item in app.subheader]
    assert "Cost breakdown" in titles
