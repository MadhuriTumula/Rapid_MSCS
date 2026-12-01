# Geospatial Cost Optimization for Rapid Grocery Delivery

Research prototype for an M.S. Computer Science capstone. The project studies how existing supermarkets in a small Fulton County, Georgia study area could operate as grocery fulfillment hubs, and how three delivery-partner strategies compare on delivery time, utilization, and operating cost.

This is not a consumer ordering application and it is not a partnership with any retailer. Phase 0 builds the project foundation. It does not download data, generate households, or produce experimental results.

The authoritative requirements are in [PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md).

## Current status

Implemented phase: **13**.

Phase 1 defines the study polygon and classifies supermarkets. Phase 2 adds the driving network, 2024 block groups, and residential buildings. Phase 3 places synthetic households and draws low, medium, and high orders. Phase 4 assigns households on estimated driving time and writes coverage. Phase 5 builds delivery zones and the three driver strategies. Phase 6 replays dispatch, routing, and batching for each strategy and scenario on network driving times. Phase 7 simulates picking, packing, staging, dispatch, and delivery with SimPy over repeated seeded replications. Phase 8 prices the simulated activity with public wage, fuel, and vehicle benchmarks and labeled assumptions, and estimates contribution and break-even volume under assumed revenue. Phase 9 compares the three strategies on those shared results and adds retailer-operated and third-party reference rows. The references are labeled estimates, not company measurements. Phase 10 varies one operating parameter at a time and searches a staffing grid. Phase 11 is a local Streamlit dashboard that reads those saved outputs. Phase 12 reviews the saved pipeline, regenerates the synthetic orders, reprices the saved simulation, and runs the unit tests. Phase 13 writes the research report and the presentation from those saved tables.

## Environment

Use the project virtual environment. It is Python 3.12.16. The system `python3` on this Mac is older and should not be used.

Cursor is pointed at the environment by [.vscode/settings.json](.vscode/settings.json).

```bash
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps --no-build-isolation
```

Installed packages are pinned in [requirements.txt](requirements.txt). Phase 2 adds OSMnx and NetworkX. Phase 6 adds SciPy, whose `milp` function runs the HiGHS solver. Phase 7 adds SimPy. Phase 11 adds Streamlit 1.67, which keeps pandas 3. OR-Tools is still optional and is not installed.

## Commands

Run these from the repository root:

```bash
.venv/bin/python --version
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e . --no-deps --no-build-isolation
.venv/bin/python -c "from utils.config import load_project; load_project()"
.venv/bin/pytest
.venv/bin/python -m evaluation.phase12
.venv/bin/python -m evaluation.phase13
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

Run Phases 3, 4, and 5 in that order. Phase 3 rewrites the order file with blank store assignment, so Phase 4 has to run again after it. Phase 5 reads the Phase 4 assignment.

```bash
.venv/bin/python -m demand.phase3
.venv/bin/python -m gis.phase4
.venv/bin/python -m simulation.phase5
```

Run Phase 6 after Phase 5. It reads the driver roster, the Phase 4 assignment, and the driving graph, and runs 30 dispatch replays in about 20 seconds.

```bash
.venv/bin/python -m optimization.phase6
```

Phase 6 writes `dispatch_results.csv`, `driver_assignments.csv`, `delivery_routes.csv`, `batching_results.csv`, `dispatch_comparison.csv`, and `dispatch_solver_log.csv` under `results/tables/`, and `results/maps/dispatch_map.html`. These are simulated results from a deterministic replay.

Run Phase 7 after Phase 6. The default run covers the full day for all three scenarios and strategies with 10 replications, 90 runs in about 30 seconds. Options shorten the period or the experiment.

```bash
.venv/bin/python -m simulation.phase7
.venv/bin/python -m simulation.phase7 --scenarios medium --replications 3 --start-hour 16 --horizon-hours 4
```

Phase 7 writes `simulation_events.csv`, `simulation_summary.csv`, `driver_utilization.csv`, `store_workload.csv`, and `strategy_performance.csv` under `results/tables/`, and `simulation_*_chart.html` under `results/charts/`. The event log holds replication 1. The other tables cover every replication. These are simulation estimates, not operational measurements. The summary and driver tables include road miles along the fastest network paths, packing minutes, and synthetic basket value, which Phase 8 prices.

Run Phase 8 after Phase 7. It reads `results/tables/simulation_summary.csv` and `config/costs.yaml` and finishes in about a second.

```bash
.venv/bin/python -m economics.phase8
```

Phase 8 writes `cost_breakdown.csv`, `strategy_cost_comparison.csv`, and `break_even_analysis.csv` under `results/tables/`, and `results/reports/financial_summary.html`. Every parameter in `config/costs.yaml` is marked sourced, derived from a source, or assumed. Change a value there and run Phase 8 again to recalculate every output. Costs are estimates, and revenue is assumed. Run Phase 9 after Phase 8.

```bash
.venv/bin/python -m evaluation.phase9
```

Phase 9 writes `results/tables/final_strategy_comparison.csv`, `results/charts/strategy_comparison_charts.html`, and `results/reports/strategy_comparison_report.md`. It stops if the three strategies were not run on the same orders, or if the Phase 8 tables no longer match the simulation summary.

Run Phase 10 after Phase 8. The default run uses five replications and takes about three minutes.

```bash
.venv/bin/python -m evaluation.phase10
```

Phase 10 writes `results/tables/sensitivity_results.csv`, `results/tables/optimization_results.csv`, `results/charts/sensitivity_charts.html`, and `results/reports/experiment_summary.md`. Levels are set in `config/experiments.yaml`. A run with one replication is rejected.

Run the dashboard from the repository root. It reads the saved tables and maps and does not rerun the research.

```bash
.venv/bin/python -m streamlit run dashboard/app.py
```

Installation, the full phase order, and the reproducibility checks are in [documentation/reproduction.md](documentation/reproduction.md). Table definitions are in [documentation/data_dictionary.md](documentation/data_dictionary.md). The testing report is [documentation/testing_report.md](documentation/testing_report.md).

Logs are written to `logs/project.log` after `configure_logging()` is called. Phase 0 does not run a pipeline, so importing the configuration does not create a log entry.

## Layout

The repository root is the project root. The specification's project name is not nested in another folder.

`config/logging.yaml` is an extra file beyond the six research configs. Logging needs a level and a file name, and those settings are not part of the research schema.

Raw downloads under `data/raw/` are not committed. Each raw subdirectory keeps a `.gitkeep` file. `logs/` is treated the same way.

## Research integrity

The study polygon is the union of four official City of Atlanta neighborhoods whose names include Buckhead. It is not a geocoded place outline. `EPSG:4326` stores coordinates and `EPSG:32616` is the analysis CRS, checked against that polygon's centroid. Census FIPS codes `13`, `121`, and `13121` identify Georgia and Fulton County. The neighborhood service returned no FULLFIPS value. Demand rates, driver counts, and shift hours are documented assumptions in `config/demand.yaml`, `config/service.yaml`, and `config/operations.yaml`. Wages are BLS May 2025 means for the Atlanta metropolitan area, gasoline is the EIA Lower Atlantic price for the week of 2026-11-23, and vehicle costs are AAA 2026 national averages. The delivery fee, basket margin share, and operating days per month are assumptions. Order staging, store overhead, dispatch technology, administrative overhead, and customer support have no amount and are excluded from totals. The traffic multiplier remains unset. No figure is a retailer's or platform's internal cost.

The data-source register is [documentation/data_sources.csv](documentation/data_sources.csv). Neighborhoods, supermarket tags, the driving graph, building footprints, TIGER/Line block groups, the 2024 ACS tables, BLS wages, BLS employer compensation costs, EIA gasoline prices, and the AAA driving-cost fact sheet are retrieved. The generic OpenStreetMap row remains `not_retrieved`. The Environmental Protection Agency is mentioned in the specification as a possible later source, but no EPA dataset is listed until one is selected. Households and orders are synthetic and are not added to that public-source register.

Evidence labels used by the project are `public_source`, `derived`, `synthetic`, `assumed_input`, `estimated_value`, and `simulated_result`.
