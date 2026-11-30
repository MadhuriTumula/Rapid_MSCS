# Geospatial Cost Optimization for Rapid Grocery Delivery

Research prototype for an M.S. Computer Science capstone. The project studies how existing supermarkets in a small Fulton County, Georgia study area could operate as grocery fulfillment hubs, and how three delivery-partner strategies compare on delivery time, utilization, and operating cost.

This is not a consumer ordering application and it is not a partnership with any retailer. Phase 0 builds the project foundation. It does not download data, generate households, or produce experimental results.

The authoritative requirements are in [PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md).

## Current status

Implemented phase: **0**.

Phases 1 through 13 are not started. `src/utils` is the only package with behavior. The other packages under `src/` are placeholders.

## Environment

Use the project virtual environment. It is Python 3.12.16. The system `python3` on this Mac is older and should not be used.

Cursor is pointed at the environment by [.vscode/settings.json](.vscode/settings.json).

```bash
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps --no-build-isolation
```

Phase 0 installs PyYAML 6.0.3 and pytest 9.1.1. GeoPandas, OSMnx, OR-Tools, SimPy, and Streamlit are listed as optional groups in [pyproject.toml](pyproject.toml). They are not installed until the phase that needs them.

## Commands

Run these from the repository root:

```bash
.venv/bin/python --version
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e . --no-deps --no-build-isolation
.venv/bin/python -c "from utils.config import load_project; load_project()"
.venv/bin/pytest
```

`load_project()` reads `config/` and raises an error if a file is missing, empty, or contains an unknown key. A null configuration value means the value has not been set. It is not zero.

Logs are written to `logs/project.log` after `configure_logging()` is called. Phase 0 does not run a pipeline, so importing the configuration does not create a log entry.

## Layout

The repository root is the project root. The specification's project name is not nested in another folder.

`config/logging.yaml` is an extra file beyond the six research configs. Logging needs a level and a file name, and those settings are not part of the research schema.

Raw downloads under `data/raw/` are not committed. Each raw subdirectory keeps a `.gitkeep` file. `logs/` is treated the same way.

## Research integrity

Phase 0 does not define a study polygon, store list, wage, fuel price, or demand rate. Buckhead is a provisional place name. `EPSG:32616` is a candidate projected CRS and is marked `pending_phase1_verification`. Census FIPS codes `13`, `121`, and `13121` identify Georgia and Fulton County. They are not a boundary.

The data-source register is [documentation/data_sources.csv](documentation/data_sources.csv). Every row is `not_retrieved` or `not_identified`, and no access date is filled in. The Environmental Protection Agency is mentioned in the specification as a possible later source, but no EPA dataset is listed until one is selected.

Evidence labels used by the project are `public_source`, `derived`, `synthetic`, `assumed_input`, `estimated_value`, and `simulated_result`.
