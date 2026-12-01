"""Run Phase 9: compare the simulated strategies and the two reference cases.

Execute from the repository root after Phase 8:

    .venv/bin/python -m evaluation.phase9
"""

import time
from pathlib import Path

import pandas as pd

from evaluation.comparison import REFERENCE_ORDER, build_comparison
from evaluation.report import DISPLAY, STRATEGY_ORDER, write_comparison_report
from utils.config import STRATEGY_IDS, load_project
from utils.exceptions import ProjectError
from utils.logging import configure_logging
from visualization.charts import write_chart_page

COLORS = {
    "store_anchored": "#1f77b4",
    "zone_based": "#ff7f0e",
    "dynamic_repositioning": "#2ca02c",
    "retailer_operated": "#9467bd",
    "third_party_delivery": "#7f7f7f",
}
CHARTS = (
    ("sla_attainment", "SLA attainment", "Share of received orders"),
    ("delivery_time_p90_minutes", "90th percentile order-to-delivery time", "Minutes"),
    ("driver_utilization", "Driver utilization", "Busy share of on-shift time"),
    ("cost_per_completed_order_usd", "Cost per completed order", "USD"),
    ("break_even_completed_orders_per_day", "Break-even completed orders per day", "Orders"),
)


def run_phase9(project_root: Path | None = None) -> dict[str, object]:
    """Read the earlier outputs, check that the strategies share demand, and write the comparison."""
    started = time.perf_counter()
    config = load_project(project_root)
    logger = configure_logging(config.project_root)
    comparison = config.comparison
    root = config.project_root
    inputs = comparison.resolved_inputs(root)
    outputs = comparison.resolved_outputs(root)
    summary = _read(inputs["simulation_summary"], "Phase 7")
    performance = _read(inputs["strategy_performance"], "Phase 7")
    costs_table = _read(inputs["strategy_cost_comparison"], "Phase 8")
    break_even = _read(inputs["break_even_analysis"], "Phase 8")
    coverage = _read(inputs["coverage_summary"], "Phase 4")
    notes = {item.id: item.description for item in config.operations.strategies}
    table = build_comparison(
        summary,
        performance,
        costs_table,
        break_even,
        coverage,
        config.costs,
        comparison,
        config.dispatch.delivery_target_minutes,
        notes,
    )
    for path in outputs.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(outputs["final_strategy_comparison"], index=False)
    write_chart_page(
        outputs["strategy_comparison_charts"],
        title="Strategy comparison",
        charts=_charts(table),
    )
    write_comparison_report(
        outputs["strategy_comparison_report"],
        table,
        comparison,
        table.attrs["assigned_households"],
        table.attrs["households"],
    )
    runtime = time.perf_counter() - started
    logger.info("Phase 9 rows=%s runtime=%.2fs", len(table), runtime)
    return {
        "rows": len(table),
        "scenarios": tuple(dict.fromkeys(table["scenario"])),
        "strategies": tuple(STRATEGY_ORDER),
        "outputs": {key: str(path) for key, path in outputs.items()},
        "runtime_seconds": round(runtime, 2),
    }


def _charts(table):
    scenarios = list(dict.fromkeys(table["scenario"]))
    indexed = table.set_index(["scenario", "strategy_id"])
    shared = (
        " Simulated strategies share the Phase 7 orders. The retailer-operated bars reuse the store-anchored simulation. "
        "Third-party service bars are omitted because those measurements were not retrieved."
    )
    charts = []
    for column, title, y_label in CHARTS:
        series = []
        for strategy in list(STRATEGY_IDS) + list(REFERENCE_ORDER):
            values = []
            for scenario in scenarios:
                cell = indexed.loc[(scenario, strategy), column]
                if cell == "" or pd.isna(cell):
                    values = None
                    break
                values.append(float(cell))
            if values is not None:
                series.append((DISPLAY[strategy], values, COLORS[strategy]))
        if not series:
            raise ProjectError(f"no values to chart for {column}")
        charts.append((title, scenarios, series, y_label, title + "." + shared))
    return charts


def _read(path: Path, phase: str) -> pd.DataFrame:
    if not path.is_file():
        raise ProjectError(f"Phase 9 requires {path}. Run {phase} first.")
    return pd.read_csv(path)


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 9 strategy comparison")
    parser.parse_args(argv)
    result = run_phase9()
    print(f"Phase 9 rows: {result['rows']} ({', '.join(result['scenarios'])}).")
    for key, path in result["outputs"].items():
        print(f"{key}: {path}")
    print(f"Runtime seconds: {result['runtime_seconds']}.")


if __name__ == "__main__":
    main()
