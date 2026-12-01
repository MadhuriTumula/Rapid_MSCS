# Reproduction instructions

These steps install the project and rebuild the experiment from the repository root. Phases 1 and 2 reuse saved downloads unless `--refresh` is passed. Later phases use the fixed seed `20261130`.

## Install

Use the project virtual environment. The system `python3` on this Mac is older than Python 3.12.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -e . --no-deps --no-build-isolation
python -c "from utils.config import load_project; load_project()"
```

Pinned packages are in [../requirements.txt](../requirements.txt). Streamlit 1.67 is included and accepts the pinned pandas 3.

## Rebuild the experiment

Run the phases in order. Each command reads the previous phase's files.

```bash
.venv/bin/python -m data_collection.phase1
.venv/bin/python -m data_collection.phase2
.venv/bin/python -m demand.phase3
.venv/bin/python -m gis.phase4
.venv/bin/python -m simulation.phase5
.venv/bin/python -m optimization.phase6
.venv/bin/python -m simulation.phase7
.venv/bin/python -m economics.phase8
.venv/bin/python -m evaluation.phase9
.venv/bin/python -m evaluation.phase10
```

Phase 6 takes about 20 seconds, Phase 7 about 30 seconds, and Phase 10 about three minutes. Phase 10 is an extra set of seeded simulations. It does not replace the Phase 7 outputs.

## Check the result

```bash
.venv/bin/python -m pytest
.venv/bin/python -m evaluation.phase12
```

Phase 12 regenerates the synthetic orders from the saved households, checks that household points lie inside the study polygon, checks road-edge travel times and dispatch batch sizes, and reprices the saved simulation. It then runs the unit tests and writes [testing_report.md](testing_report.md). It does not overwrite the experiment.

## Read the outputs

- [data_dictionary.md](data_dictionary.md) defines the tables.
- [methodology.md](methodology.md) describes the algorithms.
- [assumptions.md](assumptions.md) separates sourced values from assumptions.
- [limitations.md](limitations.md) records what the results do not show.
- [data_sources.csv](data_sources.csv) is the public-source register.

The dashboard only displays those files:

```bash
.venv/bin/python -m streamlit run dashboard/app.py
```

## What is reproducible

Household points, orders, zones, and simulation durations are drawn from `random_seed` and the offsets in `config/demand.yaml`, `config/simulation.yaml`, and `config/experiments.yaml`. Travel time is deterministic given the saved graph and speeds. Dispatch solves each round with HiGHS at a zero relative gap. A second run with the same environment should match the saved order identifiers and the published cost means. Floating-point text in intermediate files can still differ in the last displayed digit.
