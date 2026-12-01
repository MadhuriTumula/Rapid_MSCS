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

## Phase 13

- The report and the slides repeat figures from the saved tables. They are not a new experiment.
- The literature section cites the methods and public sources actually used. It is not a systematic review of platform operations.

## Phase 12

- The review regenerates orders and reprices the saved simulation. It does not solve the dispatch rounds or the discrete-event simulation again.
- A match confirms the saved orders and costs on this machine. It does not prove that another version of a library would produce the same floating-point text.
- Phases 1 and 2 are checked from saved files. `--refresh` would download them again and can change OpenStreetMap extracts.

## Phase 11

- The dashboard displays saved files. It does not check that those files still match the configuration, and it does not recompute a result when a filter changes.
- Maps larger than 1.5 MB are not embedded until the reader asks. The service-area map is in that group.
- Reference strategies on the simulation page fall back to the store-anchored simulation, with a note that the reference was not simulated separately.

## Phase 10

- Five replications, not one, support every mean. The 95 percent intervals are not adjusted for the 14 factors, so they describe run-to-run uncertainty for one comparison at a time.
- Order volume and picking capacity move the SLA the most. At medium demand, lowering the order rate to 0.02 raises the store-anchored SLA share by about 0.59, and raising pickers from 2 to 4 raises it by about 0.48. The paired intervals exclude zero. Dropping to the two largest stores lowers the SLA share by about 0.15.
- Extra drivers barely change the SLA. For store-anchored drivers, 4 drivers instead of 8 changes the SLA share by about 0.005 and lowers cost per completed order by about $3.68. Twelve drivers raises that cost by about $4.02. Driver wages, picker wages, and fuel change cost and do not change the simulated service. A move from the sourced driver wage to $32 raises cost per completed order by about $2.41. The fuel band from $2.50 to $4.50 moves it by less than $0.09.
- Staging slots from 2 to 20 do not change the SLA. Repositioning less often does not either. Travel-time thresholds from 10 to 30 minutes do not change household coverage, so their service results are the baseline results.
- On this five-replication baseline, break-even is about 225 to 228 completed orders a day and the runs complete about 331 to 334. That is the same conclusion as Phase 8, on a different seed stream.
- In the staffing grid, 2 or 4 pickers per store stay below the 80 percent SLA rule at every driver count. Six pickers with 4 drivers meets it, at about 81 to 84 percent SLA and about $13.62 to $13.67 per completed order, which is below the 2-picker, 8-driver baseline. Six pickers with 12 drivers reaches about 85 percent SLA and costs about $18.56 to $18.76 per completed order. The reported point is the cheapest feasible point, not the highest SLA, and it is not a proven optimum.
- All 141,371 dispatch rounds in the experiments solved to optimality.

## Phase 9

- The three simulated strategies are compared on identical orders. In medium demand their SLA attainment is 17.6 to 17.7 percent and cost per completed order is $14.33 to $14.64. The cost spread is the extra miles from pooling and repositioning. Service is close because picking, not driving, sets the wait.
- Household coverage is 99.02 percent (12,093 of 12,213) for every row. It is the Phase 4 assignment, so it does not rank the driver strategies. Population coverage of the road corridor is a separate, lower figure.
- The retailer-operated reference is not a retailer's operation. Its service numbers equal store-anchored because that simulation was reused. Loading wages with the ECEC ratio raises medium-demand cost per completed order from $14.33 to $20.09 and break-even from 223 to 315 completed orders a day.
- Third-party delivery time, SLA, utilization, and completed orders are unavailable. No study-area platform measurement was retrieved, and none was invented. The cost, about $15.87 per completed order in medium demand, is a counterfactual: store labor plus the assumed $9.99 fee passed to a partner. The lower break-even, about 173 orders a day, appears only because driver pay leaves the retailer's cost and the fee cancels against assumed fee revenue.

## Phase 8

- Costs are estimates from simulated activity in synthetic demand, priced with public benchmarks and labeled assumptions. They are not the internal cost structure of Walmart, Publix, Instacart, or any other company. Revenue is assumed and is not actual revenue. A public delivery fee is not an internal cost, and merchant commissions are left out of both revenue and cost.
- Totals exclude order staging, store overhead, dispatch technology, administrative overhead, and customer support, which have no retrieved source. Full operating cost is higher by those amounts.
- Labor is 92 to 95 percent of estimated cost. Staffing is fixed at 2 pickers per store and 8 drivers per strategy, so daily cost moves little with demand, from about 4,729 to 4,907 USD. Cost per completed order is lowest in medium demand, about 14.33 to 14.64 USD, and rises in high demand to about 15.66 to 16.10 USD because picking capacity caps completions near 305 per day.
- Wages are May 2025 Atlanta-area means for all employers, without benefits in the base case. Applying the BLS ECEC ratio of 1.4287 raises medium-demand daily cost from about 4,787 to 6,712 USD for store-anchored, and break-even from 223 to 315 completed orders per day.
- Vehicle costs are AAA national averages for new personal-use cars. Personal-use insurance excludes commercial delivery coverage. Gasoline is one week of a regional price. Moving to the highest of the six recent weekly prices, 3.860 USD, changes break-even by less than one order per day.
- Break-even keeps the configured staffing and the simulated variable cost per order. In low demand the base-case break-even, about 281 to 285 completed orders per day, is above the 220 simulated completions. A volume above the most completions simulated, about 335 per day, would need more pickers, which raises fixed cost.
- The basket margin share counts the whole synthetic basket as incremental to delivery. Orders that would have been bought in store anyway would not add that margin. With no margin share and a 9.99 USD fee, contribution is about 9.1 to 9.6 USD per order and break-even is 485 to 510 completed orders per day, above any simulated volume.
- Strategy cost differences come almost entirely from miles. Zone-based and dynamic repositioning drive about 34 and 80 percent more miles than store-anchored in medium demand, which adds about 47 and 111 USD per day. Cost per mile is lower for them only because the same fixed labor is spread over more miles.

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
- The objective weights are planning assumptions in minutes. Phase 8 prices the Phase 7 simulation, not this replay.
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
- At the time of Phase 1, cost amounts were empty. Phase 8 added sourced wage, fuel, and vehicle benchmarks and labeled assumptions.
- Dispatch, discrete-event simulation, and cost calculations remain later phases. Phase 4 travel times are speed estimates, not live traffic.

## Project-wide limits that already apply

The prototype does not use private retailer data, live driver locations, or observed grocery orders. Later simulated results will stay labeled `simulated_result`.
