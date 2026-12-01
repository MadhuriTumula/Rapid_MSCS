"""Phase 9 comparison settings.

The retailer and third-party rows are labeled references. A sourced labor
burden must name a retrieved dataset. The partner payment cannot be given a
new price here; it uses the assumed delivery fee already in ``costs.yaml``.
"""

from dataclasses import dataclass
from pathlib import Path

from utils.config import STRATEGY_IDS, _exact_keys, _mapping, _number, _optional_string, _string
from utils.data_classes import DataClass
from utils.exceptions import ConfigurationError
from utils.paths import resolve_inside

INPUT_NAMES = {
    "simulation_summary": "simulation_summary.csv",
    "strategy_performance": "strategy_performance.csv",
    "strategy_cost_comparison": "strategy_cost_comparison.csv",
    "break_even_analysis": "break_even_analysis.csv",
    "coverage_summary": "coverage_summary.csv",
}
OUTPUT_NAMES = {
    "final_strategy_comparison": "final_strategy_comparison.csv",
    "strategy_comparison_charts": "strategy_comparison_charts.html",
    "strategy_comparison_report": "strategy_comparison_report.md",
}
PARTNER_PAYMENTS = {"customer_delivery_fee"}


@dataclass(frozen=True)
class RetailerReference:
    strategy_id: str
    reuse_strategy_id: str
    labor_burden_multiplier: float
    labor_burden_basis: str
    labor_burden_source_id: str | None
    labor_burden_detail: str
    note: str


@dataclass(frozen=True)
class ThirdPartyReference:
    strategy_id: str
    volume_strategy_id: str
    partner_payment: str
    note: str


@dataclass(frozen=True)
class ComparisonConfig:
    data_class: DataClass
    input_paths: dict[str, str]
    output_paths: dict[str, str]
    retailer_operated: RetailerReference
    third_party_delivery: ThirdPartyReference
    note: str

    def resolved_inputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"comparison.inputs.{name}")
            for name, relative in self.input_paths.items()
        }

    def resolved_outputs(self, project_root: Path) -> dict[str, Path]:
        return {
            name: resolve_inside(project_root, relative, where=f"comparison.outputs.{name}")
            for name, relative in self.output_paths.items()
        }


def parse_comparison(raw: object, project_root: Path, data_sources) -> ComparisonConfig:
    """Validate ``config/comparison.yaml``."""
    data = _mapping(raw, "comparison.yaml")
    _exact_keys(data, {"data_class", "inputs", "outputs", "references", "note"}, "comparison.yaml")
    try:
        data_class = DataClass.parse(data["data_class"], where="comparison.yaml")
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    if data_class is not DataClass.ASSUMED_INPUT:
        raise ConfigurationError("comparison.yaml data_class must be assumed_input")
    references = _mapping(data["references"], "comparison.references")
    _exact_keys(references, {"retailer_operated", "third_party_delivery"}, "comparison.references")
    return ComparisonConfig(
        data_class=data_class,
        input_paths=_paths(data["inputs"], INPUT_NAMES, project_root, "comparison.inputs"),
        output_paths=_paths(data["outputs"], OUTPUT_NAMES, project_root, "comparison.outputs"),
        retailer_operated=_retailer(references["retailer_operated"], data_sources),
        third_party_delivery=_third_party(references["third_party_delivery"]),
        note=_string(data["note"], "comparison.note"),
    )


def _retailer(raw: object, data_sources) -> RetailerReference:
    data = _mapping(raw, "comparison.references.retailer_operated")
    _exact_keys(
        data,
        {
            "reuse_strategy_id",
            "labor_burden_multiplier",
            "labor_burden_basis",
            "labor_burden_source_id",
            "labor_burden_detail",
            "note",
        },
        "comparison.references.retailer_operated",
    )
    reuse = _string(data["reuse_strategy_id"], "retailer_operated.reuse_strategy_id")
    if reuse not in STRATEGY_IDS:
        raise ConfigurationError("retailer_operated.reuse_strategy_id must be a simulated strategy")
    burden = _number(data["labor_burden_multiplier"], "retailer_operated.labor_burden_multiplier")
    if not 1.0 <= burden <= 3.0:
        raise ConfigurationError("retailer_operated.labor_burden_multiplier must be from 1 through 3")
    basis = _string(data["labor_burden_basis"], "retailer_operated.labor_burden_basis")
    source_id = _optional_string(data["labor_burden_source_id"], "retailer_operated.labor_burden_source_id")
    detail = _optional_string(data["labor_burden_detail"], "retailer_operated.labor_burden_detail")
    if basis not in {"sourced", "assumed"}:
        raise ConfigurationError("retailer_operated.labor_burden_basis must be sourced or assumed")
    if basis == "assumed" and source_id is not None:
        raise ConfigurationError("an assumed labor burden cannot name a source")
    if basis == "sourced":
        retrieved = {item.id for item in data_sources.datasets if item.status == "retrieved"}
        if source_id not in retrieved:
            raise ConfigurationError("retailer_operated.labor_burden_source_id must name a retrieved dataset")
        if detail is None:
            raise ConfigurationError("a sourced labor burden needs labor_burden_detail")
    return RetailerReference(
        strategy_id="retailer_operated",
        reuse_strategy_id=reuse,
        labor_burden_multiplier=burden,
        labor_burden_basis=basis,
        labor_burden_source_id=source_id,
        labor_burden_detail="" if detail is None else detail,
        note=_string(data["note"], "retailer_operated.note"),
    )


def _third_party(raw: object) -> ThirdPartyReference:
    data = _mapping(raw, "comparison.references.third_party_delivery")
    _exact_keys(
        data,
        {"volume_strategy_id", "partner_payment", "note"},
        "comparison.references.third_party_delivery",
    )
    volume = _string(data["volume_strategy_id"], "third_party_delivery.volume_strategy_id")
    if volume not in STRATEGY_IDS:
        raise ConfigurationError("third_party_delivery.volume_strategy_id must be a simulated strategy")
    payment = _string(data["partner_payment"], "third_party_delivery.partner_payment")
    if payment not in PARTNER_PAYMENTS:
        raise ConfigurationError("third_party_delivery.partner_payment must be customer_delivery_fee")
    return ThirdPartyReference(
        strategy_id="third_party_delivery",
        volume_strategy_id=volume,
        partner_payment=payment,
        note=_string(data["note"], "third_party_delivery.note"),
    )


def _paths(raw: object, names: dict[str, str], project_root: Path, where: str) -> dict[str, str]:
    data = _mapping(raw, where)
    _exact_keys(data, set(names), where)
    paths = {}
    for key, filename in names.items():
        relative = _string(data[key], f"{where}.{key}")
        if Path(relative).name != filename:
            raise ConfigurationError(f"{where}.{key} must be named {filename}")
        resolve_inside(project_root, relative, where=f"{where}.{key}")
        paths[key] = relative
    return paths
