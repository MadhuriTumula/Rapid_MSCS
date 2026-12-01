# Geospatial cost optimization for rapid grocery delivery

Non-thesis capstone research report. Every experimental figure is read from a saved project table. Simulated and synthetic values are not observations of a retailer's operation.

## 1. Abstract

This study asks how existing supermarkets in a Buckhead study area could operate as grocery fulfillment hubs, and how three delivery strategies compare on service and cost. 12,213 synthetic households and three Poisson order scenarios were placed on the OpenStreetMap driving network. Households were assigned by estimated driving time. A rolling mixed-integer dispatch model batched up to three orders, and a SimPy simulation added picker and staging capacity across 10 replications. At medium demand, about 334.2 of 614.4 received orders were completed, and 17.6% met a 45-minute target. The three strategies differed by about $0.31 per completed order. Picking capacity, not the driver strategy, dominated service. A staffing search found that 6 pickers per store and 4 drivers met an 80 percent target at a lower cost per completed order than the 2-picker, 8-driver baseline. Costs use public wage, fuel, and vehicle benchmarks plus labeled assumptions. They are not a company's internal costs.

## 2. Introduction

Quick-commerce grocery delivery is often described through dark stores and platform couriers. The United States already has a dense set of supermarkets. This prototype treats those stores as candidate fulfillment hubs and compares ways of allocating delivery partners. It is a research prototype. It is not a partnership with any retailer and it is not a consumer ordering application.

## 3. Problem statement

Given a small urban study area, existing supermarkets, a public road network, and synthetic demand, how should orders be assigned to stores and drivers so that delivery time, driver use, store workload, and operating cost can be compared under the same geography and the same orders?

## 4. Research objectives

The objectives are to identify candidate stores, measure road-network coverage, generate reproducible synthetic demand, assign households under a travel-time and capacity rule, compare three driver strategies, optimize routes and batches, simulate picking and delivery, price the activity with sourced and assumed costs, and test which parameters move feasibility.

## 5. Research questions

1. Which existing supermarkets cover the study area under estimated driving time?
2. How do household density and the synthetic order rate affect store workload and feasibility?
3. How do store-anchored, zone-based, and dynamically repositioned drivers differ in delivery time and utilization?
4. How do those strategies compare in cost per order and break-even volume under explicit revenue assumptions?

## 6. Background and literature review

The computational core is classical and documented in the methodology. Shortest paths are Dijkstra searches on a directed road graph, as implemented by NetworkX. Each dispatch round is a mixed-integer linear program solved by HiGHS through `scipy.optimize.milp`. Order fulfillment is a discrete-event simulation in SimPy. The project does not claim access to the operating data of Walmart, Publix, Instacart, or any other firm, and it does not treat a public delivery fee as an internal cost. Wage, fuel, and vehicle figures are the public series listed in the data-source register. A systematic review of proprietary platform operations was not attempted, because those operations are not in the public files used here.

## 7. Study area

The study polygon is the union of the official City of Atlanta neighborhoods North Buckhead, Buckhead Forest, Buckhead Heights, and Buckhead Village. There is no single official neighborhood named only Buckhead. Coordinates are stored in EPSG:4326 and measured in EPSG:32616. Selected stores: Publix (confirmed), Trader Joe's (confirmed), Publix (confirmed), The Fresh Market (potential). The Fresh Market record stayed potential because its retailer page did not return a readable street address on 2026-11-30.

The study-area map is `results/maps/store_locations_map.html`.

## 8. Data sources

OpenStreetMap supplied supermarkets, the driving graph, and building footprints. The City of Atlanta neighborhood service supplied the boundary. The 2024 ACS 5-year tables and 2024 TIGER/Line block groups supplied population, households, and income for Fulton County. BLS OEWS May 2025 supplied Atlanta-area mean wages. BLS ECEC for the second quarter of 2026 supplied the optional compensation ratio. EIA supplied the Lower Atlantic regular-gasoline price for the week of 2026-11-23. AAA Your Driving Costs 2026 supplied national vehicle cost components. Access dates and series identifiers are in `documentation/data_sources.csv`.

## 9. Data preprocessing

Neighborhood polygons were dissolved into the study area. Duplicate supermarket candidates were removed. Driving edges without a usable OpenStreetMap maxspeed received the configured fallback speed. Travel time is length divided by that speed. It is not a traffic count. Census special values were kept out of numeric fields. A building tagged only `building=yes` was not treated as residential. Stores were snapped to the nearest driving node.

## 10. Synthetic household and demand generation

The generator placed 12,213 households, matching an area-weighted ACS expectation of 12,212.67. 11,303 sit on a residential footprint and 910 sit in a block-group intersection that had no usable footprint. Realized orders were 236, 613, and 1,231 against expected means 244.26, 610.65, and 1,221.30. Baskets are lognormal and item counts feed a linear pick-time formula. The seed is 20261130. Income does not change the order rate. These orders are synthetic.

## 11. GIS methodology

Driving time between a store and a household is the directed shortest path on `travel_time_seconds`. Pairs with no path stay unreachable. They are not replaced by straight-line distance. Service areas are buffers around reachable road edges, not circles. From the saved coverage notes, every selected store reaches 1,042 of 1,061 nodes, and the farthest reachable node is 8.11 minutes, so the 10- through 30-minute corridors coincide.

## 12. Store assignment methodology

A household is eligible for a store when the estimated drive is within 20 minutes and the store is under its household cap, 40 percent of synthetic households. The assignment is a greedy fill by travel time, not a solved transportation problem. The saved coverage table assigns 12,093 of 12,213 households, 99.02 percent. One hundred twenty households are unassigned because of snap distance or a node with no return path, not because they failed the 20-minute threshold.

## 13. Delivery optimization methodology

Time advances in 2-minute rounds. A trip is one order, or two or three orders from the same store whose ready times fall in a 10-minute window. The decision variables assign at most one trip to each available driver and leave each order on one trip or deferred. The objective, in minutes, sums route time, a lateness weight, a deferral penalty that grows as slack inside a 15-minute window disappears, store workload, and driver balance. HiGHS solves each round with a 10-second limit and a zero relative gap. The day is a sequence of myopic rounds, so the day is not proved optimal. Drop order inside a batch is the minimum of at most six enumerated sequences.

## 14. Simulation methodology

Each order is a SimPy process: arrival, store assignment, picker queue, pick, pack, staging, collection, and delivery. Pickers and staging slots are resources. Two pickers per store work from 08:00 to 21:00 in the baseline. Pick and pack durations are lognormal draws hidden from the dispatcher, which sees only the Phase 3 pick estimate and the mean pack time. Ten replications are used. Replication 1 uses the Phase 3 order file. Later replications redraw the day. Within a replication the three strategies share orders and durations. Common random numbers support paired comparisons.

## 15. Cost model

Driver labor uses the May 2025 Atlanta mean for light truck drivers, $24.28 per hour, wages only. Picker and packing labor use the stocker and order filler mean, $18.74. Fuel uses $3.305 per gallon and 24.0 miles per gallon derived from the AAA fact sheet. Maintenance, insurance, depreciation, and registration use the 2026 AAA national figures. The assumed revenue is a $9.99 fee per completed order plus 25 percent of the synthetic delivered basket. Order staging, store overhead, dispatch software, administration, and customer support are not estimated and are excluded. The retailer-operated reference reuses the store-anchored simulation and multiplies wages by the BLS ECEC ratio 1.4287. Third-party service metrics were not measured. Its cost is a counterfactual partner payment of the same assumed fee.

## 16. Experimental design

The main comparison is three scenarios, three strategies, and 10 replications. Phase 10 then moves one parameter at a time with five replications, and searches a grid of 2, 4, and 6 pickers per store against 4, 8, and 12 drivers. A grid point is called feasible only when its mean share of received orders inside 45 minutes is at least 0.80. Among feasible points, the lowest cost per completed order is reported. That search is not a proof of a global optimum. Intervals are 95 percent t intervals and are not adjusted for the number of factors.

## 17. Results

| Scenario | Strategy | Completed | Unserved | Mean minutes | P90 minutes | SLA | Driver use | USD per completed order | Break-even orders/day |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| low | Store-anchored | 219.7 | 30.0 | 17.6 | 28.2 | 85.7% | 24.9% | $21.61 | 280.9 |
| low | Zone-based | 220.1 | 29.6 | 17.5 | 27.9 | 85.8% | 28.4% | $21.71 | 283.3 |
| low | Dynamic repositioning | 220.1 | 29.6 | 17.7 | 28.0 | 85.7% | 30.3% | $21.81 | 285.1 |
| low | Retailer-operated reference | 219.7 | 30.0 | 17.6 | 28.2 | 85.7% | 24.9% | $30.38 | 397.3 |
| low | Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $18.91 | 281.3 |
| medium | Store-anchored | 334.2 | 280.2 | 68.2 | 103.7 | 17.6% | 39.2% | $14.33 | 222.6 |
| medium | Zone-based | 332.6 | 281.8 | 68.1 | 103.6 | 17.6% | 43.4% | $14.54 | 224.1 |
| medium | Dynamic repositioning | 334.7 | 279.7 | 68.3 | 103.7 | 17.7% | 50.5% | $14.64 | 226.2 |
| medium | Retailer-operated reference | 334.2 | 280.2 | 68.2 | 103.7 | 17.6% | 39.2% | $20.09 | 315.0 |
| medium | Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $15.87 | 173.3 |
| high | Store-anchored | 305.2 | 921.5 | 86.3 | 105.9 | 3.8% | 35.4% | $15.66 | 171.5 |
| high | Zone-based | 301.4 | 925.3 | 86.4 | 106.1 | 3.7% | 38.9% | $16.00 | 172.5 |
| high | Dynamic repositioning | 304.9 | 921.8 | 86.5 | 106.1 | 3.7% | 48.8% | $16.10 | 174.3 |
| high | Retailer-operated reference | 305.2 | 921.5 | 86.3 | 105.9 | 3.8% | 35.4% | $21.98 | 242.8 |
| high | Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $16.45 | 111.9 |

Source: `results/tables/final_strategy_comparison.csv`. Means across 10 replications. Third-party service cells are unavailable, not zero.

Store-anchored picker utilization was 38.1%, 79.0%, and 96.3% in the low, medium, and high scenarios. Mean wait for a picker was 4.9, 53.7, and 68.3 minutes. Received counts in the simulation differ from the Phase 3 file counts because replications redraw the day and the period filter keeps the operating day.

## 18. Strategy comparison

On the simulated strategies, service is nearly the same and cost differs by the extra miles from pooling and repositioning. In medium demand the cost spread is $0.31 per completed order. Dynamic repositioning has the highest driver utilization because repositioning time counts as busy. The retailer-operated row matches store-anchored service by construction and costs more because benefits are loaded. Third-party delivery time, SLA, and completed orders are unavailable. Its cost and break-even are labeled counterfactuals. Coverage is 99.02 percent for every row because assignment does not depend on the driver strategy.

## 19. Sensitivity analysis

For store-anchored drivers, lowering the order rate from 0.05 to 0.02 changes the SLA share by 0.5853. Raising pickers from 2 to 4 changes it by 0.4819. Using two stores instead of four changes it by -0.1514. Driver wages, picker wages, and fuel change cost and do not change the simulated service. Staging slots from 2 to 20 do not move the SLA. In the staffing grid, only the 6-picker rows meet the 80 percent rule. The reported store-anchored point is 6 pickers and 4 drivers, at 82.1% SLA and $13.62 per completed order. Twelve drivers at 6 pickers reach a slightly higher SLA and cost more. The reported point is the cheapest feasible point, not the highest SLA.

## 20. Discussion

The computer-science result is that a road-network assignment, a myopic batching MILP, and a capacity-constrained simulation can be held on one seeded demand stream and can show where the binding constraint sits. Here it sits in picking. Changing the driver rule reallocates miles and paid idle time. It does not remove the picker queue once demand is above the low scenario. The cost model then shows that labor, not fuel, dominates the estimated operating cost, and that a feasible picker staff can lower cost per completed order by completing more of the orders the fixed driver shift can carry. That staffing result is confined to the searched grid and to the assumed revenue.

## 21. Limitations

Demand, locations of households, and orders are synthetic. Travel times are free-flow speed estimates. The dispatcher does not see future orders. Insurance is a personal-use national figure and likely understates commercial delivery coverage. Five cost categories were left unestimated, so totals understate full operating cost. The retailer and third-party rows are not measurements of those businesses. Sensitivity intervals are not adjusted for multiple comparisons. OpenStreetMap and neighborhood extracts can change if they are downloaded again.

## 22. Conclusion

Existing supermarkets in this study area can cover almost all synthetic households within a few minutes of estimated driving time. Under the baseline staff of two pickers per store and eight drivers, the 45-minute target holds for most low-demand orders and fails for most medium- and high-demand orders. Store-anchored, zone-based, and dynamic drivers are close in service. Store-anchored is slightly cheaper because it drives fewer miles. Raising picker capacity is what moves both service and cost per completed order. The comparison is a reproducible simulation under stated assumptions, not an audit of a retailer or a platform.

## 23. Future work

Observed traffic, commercial insurance quotes, and a sourced estimate of staging and overhead would tighten the cost totals. A joint search over pickers, drivers, and batch size could test interactions that the one-at-a-time experiments leave out. A look-ahead dispatcher could be compared with the myopic rounds. None of that work is claimed in the present results.

## 24. References

- City of Atlanta neighborhood layer, accessed 2026-11-30. Used for the study polygon.
- OpenStreetMap contributors. Supermarkets, driving network, and buildings. ODbL 1.0.
- U.S. Census Bureau. 2024 ACS 5-year tables and 2024 TIGER/Line block groups.
- U.S. Bureau of Labor Statistics. OEWS May 2025, Atlanta-Sandy Springs-Roswell MSA, and ECEC private industry, second quarter 2026. API accessed 2026-11-30.
- U.S. Energy Information Administration. Weekly retail gasoline, Lower Atlantic (PADD 1C), week of 2026-11-23.
- AAA. Your Driving Costs 2026 fact sheet.
- Dijkstra, E. W. 1959. A note on two problems in connexion with graphs. Numerische Mathematik 1: 269–271. The shortest-path method implemented here by NetworkX.
- SciPy `milp` with the HiGHS solver, and SimPy 4, as pinned in `requirements.txt`.

## 25. Appendices

- `documentation/data_dictionary.md` defines the output tables.
- `documentation/methodology.md` gives the formulas and the dispatch model.
- `documentation/assumptions.md` separates sourced values from assumptions.
- `documentation/reproduction.md` gives the install and run order.
- `documentation/testing_report.md` records the Phase 12 checks.
- `documentation/data_sources.csv` is the source register.
- Maps and charts under `results/maps/` and `results/charts/` are the figures cited above.
