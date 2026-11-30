# Geospatial Cost Optimization for Rapid Grocery Delivery

Research prototype for an M.S. Computer Science capstone. The project studies how existing supermarkets in a small Fulton County, Georgia study area could operate as grocery fulfillment hubs, and how three delivery-partner strategies compare on delivery time, utilization, and operating cost.

This is not a consumer ordering application and it is not a partnership with any retailer. Phase 0 builds the project foundation. It does not download data, generate households, or produce experimental results.

The authoritative requirements are in [PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md).

## Current status

Implemented phase: **2**.

Phase 1 defines the study polygon and classifies supermarkets. Phase 2 adds the driving network, 2024 block groups, and residential buildings. Phases 3 through 13 are not started.

## Environment

Use the project virtual environment. It is Python 3.12.16. The system `python3` on this Mac is older and should not be used.

Cursor is pointed at the environment by [.vscode/settings.json](.vscode/settings.json).

```bash
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps --no-build-isolation
```

Installed packages are pinned in [requirements.txt](requirements.txt). Phase 2 adds OSMnx and NetworkX. OR-Tools, SimPy, and Streamlit are still optional and are not installed.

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

Run Phase 1 from the repository root:

```bash
.venv/bin/python -m data_collection.phase1
.venv/bin/python -m data_collection.phase1 --refresh
```

`--refresh` downloads the neighborhood service and Overpass again. Without it, the saved raw files are reused. The study polygon is `data/processed/boundaries/study_area.geojson`. The store map is `results/maps/store_locations_map.html`.

Run Phase 2 from the repository root:

```bash
.venv/bin/python -m data_collection.phase2
.venv/bin/python -m data_collection.phase2 --refresh
```

Phase 2 reads the saved study polygon. It writes the driving graph, block groups, residential buildings, and the two maps under `data/processed/` and `results/maps/`.

Logs are written to `logs/project.log` after `configure_logging()` is called. Phase 0 does not run a pipeline, so importing the configuration does not create a log entry.

## Layout

The repository root is the project root. The specification's project name is not nested in another folder.

`config/logging.yaml` is an extra file beyond the six research configs. Logging needs a level and a file name, and those settings are not part of the research schema.

Raw downloads under `data/raw/` are not committed. Each raw subdirectory keeps a `.gitkeep` file. `logs/` is treated the same way.

## Research integrity

The study polygon is the union of four official City of Atlanta neighborhoods whose names include Buckhead. It is not a geocoded place outline. `EPSG:32616` was checked against that polygon's centroid. Census FIPS codes `13`, `121`, and `13121` identify Georgia and Fulton County. The neighborhood service returned no FULLFIPS value. Wages, fuel prices, and demand rates are still unset.

The data-source register is [documentation/data_sources.csv](documentation/data_sources.csv). Every row is `not_retrieved` or `not_identified`, and no access date is filled in. The Environmental Protection Agency is mentioned in the specification as a possible later source, but no EPA dataset is listed until one is selected.

Evidence labels used by the project are `public_source`, `derived`, `synthetic`, `assumed_input`, `estimated_value`, and `simulated_result`.
