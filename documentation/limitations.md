# Limitations

## Phase 2

- The Census data API required a key, so the 2024 ACS 5-year tables were read from the Census Bureau's table-based summary files and filtered to Fulton County block groups.
- Block groups that intersect the study polygon also cover land outside it. A sum of their population is not the population inside the polygon.
- Two intersecting block groups have a median-income special value rather than a reported dollar amount. Those rows are kept.
- 1,442 of 2,535 driving edges have no usable OSM maxspeed, so their speeds are the configured fallback assumptions. Travel times are estimates, not traffic observations.
- `building=yes` without a residential-use tag is not treated as residential. 616 building features were left out of the residential file for that reason. OSM building coverage can still be incomplete.
- Store points snap to the nearest driving node. The four selected stores are 134–172 m from that node.

## Phases 3 through 5

- The 2026-11-30 run placed 12,213 synthetic households. 11,303 sit on a residential footprint and 910 sit in the block-group intersection because that block group had no usable residential footprint. Five points used the polygon's representative point after random sampling missed the interior. None were left unplaced.
- Eight households inherit a block group whose median income is not a reported ACS value. Their income band is unavailable. Income does not change demand weight.
- Size and vehicle labels on one row are the order of two separate margins. They are not a joint Census microdata person.
- Realized orders were 236, 613, and 1,231 in the low, medium, and high scenarios. Expected means were 244.26, 610.65, and 1,221.30. The difference is the Poisson draw. 241 of 2,080 orders fall before 08:00 or at 21:00 or later, while drivers are off shift. Those orders stay in the demand file.
- Travel time from every selected store reaches 1,042 of 1,061 driving nodes, and the farthest of those nodes is 8.11 minutes. The 10, 15, 20, and 30 minute road corridors are therefore the same polygon, about 11.22 square kilometers. Household coverage is 12,093 of 12,213 at every threshold. The corridor covers about 11,312 of the 20,963 area-weighted study-area population because the polygon is a 35 meter road buffer, not the neighborhood outline.
- Seven households are farther than 250 meters from a driving node. One hundred thirteen snap to a node that no selected store can reach on the directed graph. The graph has one weak component and 37 strong components. The largest strong component has 1,024 nodes. None of the 120 unserved households failed the travel-time threshold or the capacity limit.
- The greedy assignment filled Publix `osm-node-5735187122` to its cap of 4,885 households and sent 1,545 households to a farther store. Assigned counts are 4,885, 4,238, 2,163, and 807. Assigned travel times run from 0 to 4.93 minutes, median 1.41. This is not an optimal transportation solution.
- Both zones can be reached from all four stores in 1.90 to 5.17 minutes, under the 10 minute eligibility rule. Zone anchors still differ: Trader Joe's for zone-01 and Publix `osm-node-9453819821` for zone-02. Zone-01 has 4,682 households and zone-02 has 7,531. The zone union matches the study polygon.
- The Fresh Market record remains potential. Dynamic repositioning records where a driver may move. It does not decide whether that move is worth its cost.
- Shapely printed `invalid value encountered` while buffering the study polygon by 5 centimeters and while buffering road corridors. The written household points lie inside the study area, and the service-area polygons are valid and non-empty. Household coverage does not use those polygons.

## Phase 7

- These are simulation estimates under assumed store operations. Two pickers per store, the pack time, pick-time spread, and 10 staging slots are not observed. Travel is free-flow because the traffic multiplier is unset.
- Picking capacity dominates the results. Mean picker utilization inside picker hours was 0.38, 0.79, and 0.96 in the low, medium, and high scenarios, and the three busiest stores were at or near 1.00 in medium and high. Orders waited a mean of 4.9, 53.7, and 68.3 minutes for a picker. Within 45 minutes, 86 percent of received orders were delivered in low demand, 18 percent in medium, and 4 percent in high. Mean deadline losses per replication were 0, 158, and 686.
- Under those conditions the strategies differ little in service. Paired differences from store-anchored in orders completed were at most 3.8 orders per day, and differences in the share within the SLA were under 0.2 percentage points. Driver utilization did differ: dynamic repositioning was 0.05 to 0.13 higher than store-anchored, mostly from repositioning moves.
- A diagnostic run, not saved as an output, used 4 and 6 pickers on 3 replications. At 6 pickers, medium demand reached about 85 percent within the SLA, while high demand stayed picker-bound at about 24 percent, and strategy differences stayed small. Picker staffing is a Phase 9 sensitivity question.
- Staging never filled: at most about 2 orders were staged at once. Drivers waited about 4 minutes per trip at the store because the dispatcher sends them up to 5 minutes before the estimated ready time.
- Orders before about 06:30 or from 21:00 on cannot be picked in picker hours and are reported as `outside_store_hours`: 21, 53, and 101 per replication on average.
- The dispatcher is the Phase 6 round model, so the same myopia applies. Every one of 18,561 rounds solved to optimality.
- The event log keeps replication 1 to hold the file near 10 MB. The summary, driver, store, and performance tables cover every replication.

## Phase 6

- The dispatch replay is deterministic. Readiness is order time plus pick time, with no picker queue, staging limit, or random delay. Travel is the free-flow network estimate, because the traffic multiplier is unset. These results are simulated results of a replay. They are not the Phase 7 discrete-event simulation.
- Each round is solved to optimality by HiGHS: 5,376 of 5,376 rounds, at most 853 variables and 0.025 seconds per round. On single-order rounds the Hungarian check matched the MILP objective exactly. The day is a sequence of rounds that do not see future orders, so the day is not optimal. In high demand, the single-order MILP delivered 959 orders for the store-anchored fleet against 969 for the greedy baseline, while it delivered more than greedy for the other two fleets.
- Per scenario, 18, 45, and 100 orders fall outside driver shifts. Another 3, 5, and 18 have no store assignment from Phase 4. Another 4, 9, and 13 are at a node with no directed path back to any store. They are reported as unserved with those reasons and are not dispatched.
- Batching did not always help. In low demand, the batched MILP delivered 209 orders for the store-anchored fleet against 210 for single-order MILP. In high demand, it raised store-anchored deliveries from 959 to 1,071 and the on-time share of dispatchable orders from 0.55 to 0.87.
- Repositioning was close to neutral against the same fleet without it. In high demand, deliveries were 1,072 and 1,071, and the objective total was 37,462 and 37,590 minutes. Its demand estimate is the configured rate, not observed demand.
- Zone drivers serve only customers in their own zone. Every selected store is eligible for both zones, so the zone rule restricts customers, not stores.
- The objective weights are planning assumptions in minutes. Dollar cost is not computed. It needs the Phase 8 cost model and sourced wage and fuel inputs.
- `dispatch_map.html` draws road-node paths for the medium scenario only, one layer per strategy, to keep the file usable.

## Phase 1

These notes are the Phase 1 record. Road, census, and building files were downloaded in Phase 2, and travel times are calculated in Phase 4.

- The City neighborhood service returned null FULLFIPS for every selected neighborhood. County membership is not proven by that field.
- The City states that the neighborhood data are for personal use, as-is, and are not survey grade.
- OpenStreetMap supermarket tags can be incomplete or out of date. The ALDI record at 3221 Peachtree Road is excluded because ALDI's own available-properties page lists that address as a former store for sublease.
- The Fresh Market record stays potential. Its retailer page did not return a readable street address on 2026-11-30.
- Publix at 3535 Peachtree Road and Whole Foods Market at 77 West Paces Ferry Road are in the Overpass bounding box but outside the four official neighborhoods. They are reported as excluded. The boundary was not widened to include them.
- At the time of Phase 1, road, census, and building datasets had not been downloaded. Phase 2 retrieved them.
- At the time of Phase 1, the 2024 ACS 5-year release had not been checked. Phase 2 read the table-based summary files.
- No EPA dataset is registered. The specification names the agency, and a dataset will be added only if a later phase selects one.
- Cost amounts are empty. Nothing in `config/costs.yaml` is a retailer cost, a delivery fee, or a wage benchmark.
- Dispatch, discrete-event simulation, and cost calculations remain later phases. Phase 4 travel times are speed estimates, not live traffic.

## Project-wide limits that already apply

The prototype does not use private retailer data, live driver locations, or observed grocery orders. Later simulated results will stay labeled `simulated_result`.
