"""Read saved project outputs for the dashboard.

This module does not generate households, run the simulation, or reprice costs.
A missing file is reported as missing. It is not replaced with a calculated value.
"""

from pathlib import Path

import pandas as pd
import yaml

SECTIONS = (
    "Study area",
    "Demand",
    "Coverage",
    "Simulation",
    "Financial",
    "Strategy comparison",
)
SCENARIOS = ("low", "medium", "high")
SIMULATED_STRATEGIES = ("store_anchored", "zone_based", "dynamic_repositioning")
ALL_STRATEGIES = SIMULATED_STRATEGIES + ("retailer_operated", "third_party_delivery")
EVIDENCE = {
    "public_source": "sourced",
    "assumed_input": "assumed",
    "synthetic": "synthetic",
    "derived": "derived",
    "estimated_value": "derived",
    "simulated_result": "simulated",
    "not_estimated": "not estimated",
    "unavailable": "unavailable",
}
MAX_EMBED_BYTES = 1_500_000


def project_root(start: Path | None = None) -> Path:
    """Find the repository root from this file or a starting directory."""
    current = (start or Path(__file__)).resolve()
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "config").is_dir():
            return candidate
    raise FileNotFoundError("the project root was not found")


def read_table(root: Path, relative: str) -> pd.DataFrame | None:
    """Load one CSV. None means the output has not been written."""
    path = root / relative
    if not path.is_file():
        return None
    return pd.read_csv(path)


def read_html(root: Path, relative: str) -> str | None:
    """Load one HTML file when it is small enough to embed."""
    path = root / relative
    if not path.is_file():
        return None
    if path.stat().st_size > MAX_EMBED_BYTES:
        return None
    return path.read_text(encoding="utf-8")


def file_status(root: Path, relative: str) -> str:
    path = root / relative
    if not path.is_file():
        return "missing"
    size = path.stat().st_size
    if size > MAX_EMBED_BYTES and path.suffix == ".html":
        return f"present, {size / 1_000_000:.1f} MB, too large to embed automatically"
    return "present"


def evidence_phrase(value: object) -> str:
    """Map a project data-class label to the dashboard wording."""
    text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
    phrase = EVIDENCE.get(text)
    if phrase is None:
        return "unlabeled" if text == "" else text
    if phrase == text or text == "simulated_result":
        return phrase if text != "simulated_result" else "simulated, not observed"
    return f"{phrase} ({text})"


def evidence_summary(frame: pd.DataFrame | None) -> str:
    if frame is None or "data_class" not in frame.columns or frame.empty:
        return ""
    labels = [evidence_phrase(value) for value in frame["data_class"].dropna().unique()]
    return "Evidence: " + ", ".join(labels) if labels else ""


def select_rows(frame: pd.DataFrame | None, scenario: str | None = None, strategy: str | None = None) -> pd.DataFrame | None:
    """Filter saved rows. The values themselves are not recomputed."""
    if frame is None:
        return None
    selected = frame
    if scenario is not None and "scenario" in selected.columns:
        selected = selected[selected["scenario"].astype(str) == scenario]
    if strategy is not None and "strategy_id" in selected.columns:
        selected = selected[selected["strategy_id"].astype(str) == strategy]
    return selected


def config_note(root: Path, filename: str) -> str | None:
    path = root / "config" / filename
    if not path.is_file():
        return None
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return None
    note = loaded.get("note")
    if not isinstance(note, str):
        return None
    return " ".join(note.split())
