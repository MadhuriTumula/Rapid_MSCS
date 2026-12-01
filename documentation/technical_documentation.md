# Technical documentation

## Phase 0 architecture

The repository root is the project root. Shared code is in `src/utils`.

| Module | Role |
|---|---|
| `utils.data_classes` | Evidence labels from specification section 9.1 |
| `utils.exceptions` | `ProjectError`, `ConfigurationError`, `ProjectRootError`, `ProvenanceError` |
| `utils.paths` | Find the root from `pyproject.toml` and `config/`; reject paths that leave the project |
| `utils.config` | Load and validate the YAML configuration |
| `utils.logging` | Write `logs/project.log` and a console handler without duplicating handlers |

`IMPLEMENTED_PHASE` in `utils/__init__.py` is 13.

Phase 3 lives in `demand`. `demand.households` places points, `demand.orders` draws the three scenarios, and `demand.phase3` writes the tables, GeoJSON, map, and hourly chart. Phase 4 lives in `gis` and `optimization.assignment`. `gis.network_times` snaps coordinates and runs Dijkstra. `gis.isochrones` buffers reachable edges. `gis.phase4` writes the matrix, assignment, coverage, and service map. Phase 5 lives in `simulation` and `gis.zones`. `simulation.driver_state_model` is the state machine. `simulation.phase5` writes zones, the roster, and the strategy checks. Generated driver YAML under `config/` is an output of Phase 5. `load_project()` does not read it.

```bash
.venv/bin/python -m demand.phase3
.venv/bin/python -m gis.phase4
.venv/bin/python -m simulation.phase5
```

Phase 2 settings are in `config/geography.yaml`, which is separate from the study-area file. Run:

```bash
.venv/bin/python -m data_collection.phase2
.venv/bin/python -m data_collection.phase2 --refresh
```

OSMnx downloads the driving graph and building footprints. Edge travel time is calculated in `preprocessing.network` from length and speed. ACS special values are classified in `preprocessing.census_values` and are not replaced with zero. `building=yes` is not residential unless another tag says so.

Phase 1 commands:

```bash
.venv/bin/python -m data_collection.phase1
.venv/bin/python -m data_collection.phase1 --refresh
```

`data_collection.phase1` downloads the configured neighborhoods and the Overpass supermarket query, dissolves the study polygon, classifies candidates, and writes the map. Duplicate candidates use the same normalized name, or an unnamed point beside a named store, within `duplicate_distance_meters` in the projected CRS. A brand is never copied from a name. Confirmed and excluded stores must be present in the download; a confirmation cannot create a store.

Phase 6 lives in `optimization`. `optimization.node_times` holds all-pairs Dijkstra minutes and predecessors for road paths. `optimization.routing` enumerates drop sequences. `optimization.dispatch_model` builds candidate trips and solves a round with `scipy.optimize.milp`, the greedy baseline, or the Hungarian check. `optimization.repositioning` is the idle-move rule. `optimization.dispatch_engine` replays a day and moves drivers through the Phase 5 state machine. `optimization.feasibility` rechecks every run. `optimization.phase6` loads inputs, runs the 30 replays, and writes the tables. `visualization.dispatch_maps` writes the map. `optimization.phase6.load_dispatch_inputs` loads the network, stores, households, zones, and drivers for both Phase 6 and Phase 7.

Phase 7 lives in `simulation`. `simulation.fulfillment` holds the SimPy model and `check_simulation`, which rebuilds order sequences, driver transitions, and resource use from the event log. `simulation.phase7` builds each replication's orders and durations, runs the three strategies, writes the tables, and draws the charts with `visualization.charts`. The Streamlit dashboard is `dashboard/app.py`. It reads saved tables and maps through `dashboard/reader.py` and does not call the research runners.

Phase 12 lives in `evaluation.review` and `evaluation.phase12`. The review checks coordinate reference systems, road-edge travel times, the household spatial join, order regeneration, store assignment, dispatch batch size, simulation bounds, and the cost formulas. `evaluation.phase12` runs that review and the unit tests, then writes `documentation/testing_report.md`.

```bash
.venv/bin/python -m evaluation.phase12
```

Phase 13 lives in `evaluation.phase13`. It reads the saved comparison, demand, performance, sensitivity, and staffing tables and writes `results/reports/research_report.md` and `results/reports/presentation.html`. The slides embed the existing store map and charts. The module does not rerun an experiment.

```bash
.venv/bin/python -m evaluation.phase13
```

Phase 8 lives in `economics`. `economics.cost_model` holds one documented formula per cost component and prices one `simulation_summary` row as `RunCost`, which keeps each component's amount and the part that varies with volume. `economics.phase8` reads the Phase 7 summary, prices every run, and writes the breakdown, the strategy comparison, and the break-even grid. `economics.financial_report` writes the HTML summary. For Phase 8, `NodeTimes.from_graph` also sums OSM edge `length` along each fastest path, and `simulation.fulfillment` adds the miles of every leg to the driver record. Existing Phase 7 values and events did not change.

```bash
.venv/bin/python -m economics.phase8
```

Phase 9 lives in `evaluation`. `evaluation.comparison` checks that the three strategies share each replication's orders, reads the Phase 7 and Phase 8 means, and builds the retailer-operated and third-party rows. `evaluation.report` writes the markdown report from that table. `evaluation.phase9` writes the CSV, the chart page, and the report. `config/comparison.yaml` is parsed by `utils.comparison_config`.

```bash
.venv/bin/python -m evaluation.phase9
```

Phase 10 lives in `evaluation.phase10`. It calls the Phase 7 simulation for operating changes and the Phase 8 cost function for wage and fuel changes. `evaluation.sensitivity` computes means, sample standard deviations, and 95 percent t intervals. `evaluation.experiment_report` writes the summary from those tables. `config/experiments.yaml` is parsed by `utils.experiment_config`. A reposition check can be skipped for a configured number of rounds; the default remains every round, which is what Phases 6 and 7 use.

```bash
.venv/bin/python -m evaluation.phase10
```

## Configuration

`load_project()` requires these files:

- `config/study_area.yaml`
- `config/data_sources.yaml`
- `config/demand.yaml`
- `config/operations.yaml`
- `config/simulation.yaml`
- `config/costs.yaml`
- `config/geography.yaml`
- `config/service.yaml`
- `config/logging.yaml`
- `config/dispatch.yaml`
- `config/comparison.yaml`
- `config/experiments.yaml`

`geography.yaml`, `service.yaml`, `dispatch.yaml`, and `logging.yaml` sit beside the original research files. Logging stores the log level and file name. Geography stores the network buffer, snap distance, and fallback speeds. Service stores the travel-time thresholds and the assignment share. Dispatch stores the round length, deadlines, batch window, objective weights, repositioning limits, solver settings, and the fixed output paths. `simulation.yaml` is parsed by `utils.simulation_config`. It holds the period, replications, scenarios, dispatch method, store operations, seed offsets, the number of replications kept in the event log, and the output paths. `traffic_multiplier` stays null, so travel is free-flow.

The loader rejects a missing file, an empty file, a missing key, and an unknown key. It checks that FIPS codes join, that the three strategy ids and flags match the specification, and that a source marked `retrieved` has an access date. Neighborhoods, stores, roads, buildings, TIGER/Line, ACS, BLS wages, BLS employer compensation costs, EIA gasoline prices, and the AAA fact sheet are retrieved.

`costs.yaml` is parsed by `utils.cost_config`. Every parameter has a value, unit, basis, and note. A `sourced` or `derived_from_source` parameter must name a retrieved dataset and give its series, reference period, and geography. An `assumed` parameter cannot name a source. The delivery fee and basket margin share must stay assumed. Each of the 14 components has a method: `formula`, `daily_amount` with a stated amount, or `not_estimated` with a null amount. Null is never read as zero. The sensitivity grid must contain the base revenue values. `comparison.yaml` names the Phase 4, 7, and 8 inputs and the three Phase 9 outputs. The retailer reference must reuse a simulated strategy. A sourced labor burden must name a retrieved dataset. The third-party payment must stay `customer_delivery_fee`, the assumed fee in `costs.yaml`.

## Data-source register

[data_sources.csv](data_sources.csv) is exported from `config/data_sources.yaml`.

Section 5 names and CSV columns:

| Specification column | CSV column |
|---|---|
| Dataset name | `dataset_name` |
| Source organization | `source_organization` |
| Source URL | `source_url` |
| Date accessed | `date_accessed` |
| Geographic coverage | `geographic_coverage` |
| Data year | `data_year` |
| License or usage conditions | `license_or_usage` |
| Processing performed | `processing_performed` |
| Known limitations | `known_limitations` |

Additional columns are `id`, `status`, `data_class`, and `intended_use`. `id` joins a row to the YAML record. `status` is `retrieved` or `not_retrieved`. `intended_use` says which phase expects the source.

Whitespace in the CSV is normalized. The test `test_data_source_register_matches_configuration` compares the CSV with the YAML after the same normalization.

## Packaging

The installable project name is `rapid-grocery-delivery`. Packages are discovered under `src/`. Phase 0 dependencies are pinned in `requirements.txt`. Later libraries are optional extras in `pyproject.toml` and are not installed.

## What was not carried forward

An earlier `src/geo_qcommerce` package contained config validation, path checks, and evidence labels, but it could not run. Its neighborhood-boundary schema is not part of Phase 0. The path checks and the idea of strict validation remain in `src/utils`. The evidence labels now match specification section 9.1.
