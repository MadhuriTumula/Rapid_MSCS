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

`IMPLEMENTED_PHASE` in `utils/__init__.py` is 2.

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

Later pipeline directories exist so the layout is stable. Their `__init__.py` files state that they are not implemented.

## Configuration

`load_project()` requires these files:

- `config/study_area.yaml`
- `config/data_sources.yaml`
- `config/demand.yaml`
- `config/operations.yaml`
- `config/simulation.yaml`
- `config/costs.yaml`
- `config/logging.yaml`

`logging.yaml` is an addition to the six research files. It stores the log level and file name.

The loader rejects a missing file, an empty file, a missing key, and an unknown key. It checks that FIPS codes join, that the three strategy ids and flags match the specification, and that a source marked `retrieved` has an access date. Phase 0 marks no source as retrieved.

A null amount stays null. `CostsConfig.amount()` returns `None` for every component while `sourcing_status` is `not_sourced`.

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

Additional columns are `id`, `status`, `data_class`, and `intended_use`. `id` joins a row to the YAML record. `status` and `data_class` record that the row has not been downloaded. `intended_use` says which later phase expects the source.

Whitespace in the CSV is normalized. The test `test_data_source_register_matches_configuration` compares the CSV with the YAML after the same normalization.

## Packaging

The installable project name is `rapid-grocery-delivery`. Packages are discovered under `src/`. Phase 0 dependencies are pinned in `requirements.txt`. Later libraries are optional extras in `pyproject.toml` and are not installed.

## What was not carried forward

An earlier `src/geo_qcommerce` package contained config validation, path checks, and evidence labels, but it could not run. Its neighborhood-boundary schema is not part of Phase 0. The path checks and the idea of strict validation remain in `src/utils`. The evidence labels now match specification section 9.1.
