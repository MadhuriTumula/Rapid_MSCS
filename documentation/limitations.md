# Limitations

## Phase 1

- The City neighborhood service returned null FULLFIPS for every selected neighborhood. County membership is not proven by that field.
- The City states that the neighborhood data are for personal use, as-is, and are not survey grade.
- OpenStreetMap supermarket tags can be incomplete or out of date. The ALDI record at 3221 Peachtree Road is excluded because ALDI's own available-properties page lists that address as a former store for sublease.
- The Fresh Market record stays potential. Its retailer page did not return a readable street address on 2026-11-30.
- Publix at 3535 Peachtree Road and Whole Foods Market at 77 West Paces Ferry Road are in the Overpass bounding box but outside the four official neighborhoods. They are reported as excluded. The boundary was not widened to include them.
- Road, census, and building datasets have not been downloaded.
- The 2024 ACS 5-year release has not been checked for availability.
- No EPA dataset is registered. The specification names the agency, and a dataset will be added only if a later phase selects one.
- Cost amounts are empty. Nothing in `config/costs.yaml` is a retailer cost, a delivery fee, or a wage benchmark.
- Road-network travel times, dispatch, simulation, and cost calculations are not implemented.
- OpenStreetMap travel times, when they are calculated in a later phase, will be speed estimates.

## Project-wide limits that already apply

The prototype does not use private retailer data, live driver locations, or observed grocery orders. Later simulated results will stay labeled `simulated_result`.
