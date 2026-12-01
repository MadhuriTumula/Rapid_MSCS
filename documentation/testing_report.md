# Testing report

Phase 12 reviews the saved pipeline and runs the unit tests. It does not download data and it does not overwrite experimental outputs.

## Pipeline review

| Check | Result | Detail |
|---|---|---|
| required files | pass | 11 pipeline outputs are present |
| coordinate reference systems | pass | stored layers use EPSG:4326; network analysis uses EPSG:32616 |
| road network | pass | 2535 edges, travel time is length divided by the estimated speed |
| spatial join | pass | 12,213 households are covered by the study polygon in EPSG:32616 |
| order reproducibility | pass | 2,080 orders match a fresh draw with seed 20261130 |
| store assignment | pass | 12,093 households assigned at the configured threshold |
| dispatch constraints | pass | batches stay within 3 and pickups follow readiness |
| simulation events | pass | 90 simulation runs keep completed orders within received orders |
| financial formulas | pass | repricing the simulation summary matches the published cost per completed order |

## Unit tests

Command: `.venv/bin/python -m pytest`

Result: 145 passed in 3.41s

```
........................................................................ [ 49%]
........................................................................ [ 99%]
.                                                                        [100%]
145 passed in 3.41s
```

## What this does not re-run

Phases 1 and 2 are checked from their saved files, including the coordinate reference systems and the road-edge travel times. Phases 6, 7, and 10 are not solved again here. Their constraints and labels are checked on the saved tables, and their algorithms are covered by the unit tests. The order file is regenerated from the saved households and compared with the saved orders. The cost table is repriced from the saved simulation and compared with the published means.
