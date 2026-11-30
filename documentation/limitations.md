# Limitations

## Phase 0

- No external dataset has been downloaded. Register rows with status `not_retrieved` or `not_identified` are citations to intended sources, not files in `data/raw/`.
- The study boundary does not exist yet. Buckhead is only the provisional name.
- The candidate analysis CRS has not been checked against a polygon.
- The 2024 ACS 5-year release has not been checked for availability.
- No EPA dataset is registered. The specification names the agency, and a dataset will be added only if a later phase selects one.
- Cost amounts are empty. Nothing in `config/costs.yaml` is a retailer cost, a delivery fee, or a wage benchmark.
- Placeholder packages under `src/` do not implement GIS, optimization, simulation, or financial calculations.
- OpenStreetMap travel times, when they are calculated in a later phase, will be speed estimates. Phase 0 does not calculate them.

## Project-wide limits that already apply

The prototype does not use private retailer data, live driver locations, or observed grocery orders. Later simulated results will stay labeled `simulated_result`.
