# Limitations

## Phase 2

- The Census data API required a key, so the 2024 ACS 5-year tables were read from the Census Bureau's table-based summary files and filtered to Fulton County block groups.
- Block groups that intersect the study polygon also cover land outside it. A sum of their population is not the population inside the polygon.
- Two intersecting block groups have a median-income special value rather than a reported dollar amount. Those rows are kept.
- 1,442 of 2,535 driving edges have no usable OSM maxspeed, so their speeds are the configured fallback assumptions. Travel times are estimates, not traffic observations.
- `building=yes` without a residential-use tag is not treated as residential. 616 building features were left out of the residential file for that reason. OSM building coverage can still be incomplete.
- Store points snap to the nearest driving node. The four selected stores are 134–172 m from that node.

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
