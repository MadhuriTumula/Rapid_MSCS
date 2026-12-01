# Methodology

Phase 0 establishes the reproducible shell of the study. It does not apply a geographic or optimization method.

The intended pipeline is:

1. Collect public boundary, store, road, census, and building data.
2. Clean those sources without replacing missing records with invented values.
3. Build a driving network and estimate travel times from road attributes.
4. Generate synthetic households and orders from documented census and building inputs.
5. Assign households to stores with network travel times and capacity.
6. Dispatch drivers under three strategies: store-anchored, zone-based pooled, and dynamic repositioning.
7. Simulate fulfillment with discrete events.
8. Apply a cost model whose inputs are sourced or explicitly assumed.
9. Compare strategies under the same demand and geography, then vary parameters.

Phase 1 dissolves four official City of Atlanta neighborhood polygons and classifies OpenStreetMap `shop=supermarket` features against that polygon. Duplicate distance is measured in EPSG:32616. A retailer page can confirm or exclude a downloaded record. It cannot add a store.

Phase 2 retrieves a driving graph with OSMnx inside a 1,000 m buffer. Travel time for an edge is its OSM length divided by either the tagged maxspeed or a configured fallback. Census block groups come from 2024 TIGER/Line and are joined to 2024 ACS 5-year summary-file tables. Residential buildings are the OSM footprints whose tags identify residential use.

Phase 3 allocates synthetic households with largest remainder after multiplying each block group's ACS household total by the share of its land area inside the study polygon. Points are sampled inside a residential footprint when one exists, and inside the block-group intersection with the study area otherwise. Size and vehicle labels follow the ACS marginal cells, scaled to the synthetic count. Orders are independent Poisson draws per household. Hours follow the configured 24 weights. Baskets are lognormal. The same seed is run twice and the files are kept only when the two draws match.

Phase 4 snaps each household to the nearest driving node within 250 meters and runs Dijkstra on `travel_time_seconds`. A greedy pass assigns each household to the nearest store within 20 minutes that still has residual capacity. Capacity is `floor(0.40 × household count)` at every store. The procedure minimizes travel time only as a heuristic and does not claim an optimum. Service-area polygons buffer the road edges that can be entered and traversed within 10, 15, 20, and 30 minutes. Household coverage uses the matrix. Population coverage is the area-weighted ACS population inside the corridor and the study polygon.

Phase 5 clusters household coordinates with seeded k-means, gives each block group the majority cluster, and dissolves those block groups inside the study polygon into two zones. Drivers are synthetic records with one home, one zone, a shift, and a strategy. Store-anchored drivers return to their store. Zone drivers may use the zone's eligible stores and stay at the customer. Dynamic drivers may reposition while idle and are unavailable during that move. The phase checks those transitions. It does not dispatch a day of orders.

Phase 6 replays one operating day for each scenario, strategy, and dispatch method on all-pairs Dijkstra times over the driving graph. The clock advances in 2-minute rounds. An order becomes ready at its order time plus the Phase 3 pick time. Its deadline is 45 minutes after the order, and it may be delivered up to 60 minutes after that deadline. Later than that, it is unserved. Each round sees the drivers that are on shift and available, and the pending orders that a driver could collect with at most 5 minutes of waiting at the store.

The per-round model, following Section 8.2 of the specification:

- Parameters: road-network minutes between nodes, order ready time, deadline, and latest time, driver location, shift end, eligible stores, zone, minutes already worked, store backlog, and the weights in `config/dispatch.yaml`.
- Variables: `x[d,b]` is 1 when driver `d` takes trip `b`. A trip is one order, or two or three orders from one store whose ready times are within 10 minutes. `y[o]` in [0, 1] is 1 when order `o` waits for a later round.
- Objective, in minutes: minimize the sum of `c[d,b]·x[d,b]` and `p[o]·y[o]`. `c[d,b]` is the driver's minutes from now to the end of the trip, plus 2 times the minutes past each deadline, plus 1 minute per hour the driver has already worked. `p[o]` is 240 minutes, plus 1 minute per order waiting at the store, plus the lateness that one more round would add. As the order's slack before its latest time falls from 15 minutes to zero, up to another 240 minutes is added.
- Constraints: each driver takes at most one trip. Each order is on exactly one chosen trip or waits. `x[d,b]` exists only when the driver may serve the store under its strategy, a zone driver's customers are in its zone, every leg has a directed path, every drop meets the latest time, the trip ends by shift end, and a driver who stays at the last customer can still reach an eligible store.
- Solver: HiGHS through `scipy.optimize.milp`, with a 10 second limit and a zero relative gap. Every round records its status, objective, solve time, variables, and constraints. On single-order rounds, `scipy.optimize.linear_sum_assignment` solves the same round as an assignment problem, and the two objectives are compared.
- Outputs: chosen trips, drop sequence, pickup and drop times, and order status.

Drop order inside a trip is chosen by enumerating every sequence, at most six. The trip cost is route minutes plus the lateness term, with the return leg for store-anchored drivers. The greedy baseline takes orders by earliest deadline and gives each one to the free driver who drops it soonest.

Dynamic repositioning moves an idle driver toward a store or zone anchor when the expected saving exceeds the travel time of the move. Expected orders per store over the next 30 minutes come from the configured order rate, the households assigned to the store, and the hourly weights. The chance that a store receives more orders than its idle drivers is a Poisson tail. A position's value is that chance times the drive to each eligible store. A move is limited to 10 minutes.

Every run is checked independently from the travel-time table: shift bounds, non-overlapping trips, location continuity, batch size and store, eligibility, readiness before pickup, network-consistent times, the latest time, and the final status of every order. A run with any violation stops the phase. One run is repeated, and its trips must match. Each round is solved exactly for its own model. The day is a sequence of myopic rounds, so the day as a whole is not proven optimal.

Phase 7 is a discrete-event simulation in SimPy. Each order is a process that records arrival, store assignment from Phase 4, a queue for a picker, picking, packing, and a wait for a staging slot. Pickers and staging slots are SimPy resources with fixed capacity. A picker holds a packed order until a slot frees, so full staging slows picking. Every 2 minutes a dispatcher solves the Phase 6 round model with batching. It sees only estimates: an order being picked is expected ready at its pick start plus the Phase 3 pick estimate plus the mean pack time. The drawn durations stay hidden from it. A dispatched driver travels the network time to the store, collects each order as soon as it is staged, drops orders in the planned sequence, and returns home or stays under the strategy rule. Idle dynamic drivers reposition by the Phase 6 rule. Shifts start and end as events. A driver busy at shift end finishes the trip and the overtime is recorded. Every driver change goes through the Phase 5 state machine.

Queued orders whose estimated delivery would pass the latest time are dropped, and so are staged orders that no driver collected in time. Each run is checked from its event log: one terminal event per order, the event order arrival, assignment, queue, pick, pack, staging, collection, delivery, dispatch after picking starts, picking only in picker hours, legal driver transitions, no assignment outside a shift, at most one trip and three orders per driver, and picker and staging use within capacity at every instant. One run is repeated, and its event log must match exactly.

Strategy comparisons use common random numbers: within a replication, all three strategies see the same orders and durations. `strategy_performance.csv` reports the mean, a 95 percent t interval across replications, and the paired difference from the store-anchored strategy with its own interval.

Phase 8 prices each simulated day. Road miles come from the simulation: each leg's distance is the sum of OSM edge lengths along the same fastest path that gives its travel time. The components, with `p` the parameters in `config/costs.yaml`:

- Picker labor: paid picker minutes are the picker shift capacity plus minutes finishing orders after close. Packing labor is the simulated packing minutes at the picker wage, because pickers pack. Picker wages are the rest, so the two do not double count.
- Driver labor: paid driver minutes are on-shift minutes. Driver wages cover busy minutes, and paid idle time covers available minutes with no trip. Minutes after the scheduled shift end can carry an overtime multiplier.
- Labor rate: the BLS wage times the labor burden multiplier, 1.0 in the base case.
- Fuel: miles divided by miles per gallon, times the gasoline price. Maintenance: miles times the AAA rate.
- Insurance, depreciation, and license and registration: vehicles in service times the AAA annual amount divided by 365.
- Monthly cost: daily cost times operating days per month.

Fixed cost is scheduled picker and driver time plus vehicle ownership. Variable cost is fuel, maintenance, and paid minutes after scheduled shifts. Assumed revenue per completed order is the delivery fee plus the basket margin share times the mean synthetic delivered basket. Contribution per order is that revenue less variable cost per completed order. Break-even completed orders per day is fixed cost divided by contribution per order, using replication means for the scenario and strategy. It is reported for every fee and margin share in the sensitivity grid. Comparison metrics have a 95 percent t interval across replications and a paired difference from store-anchored, as in Phase 7.

Phase 9 puts those results in one table. It reads each replication's received-order count and refuses to continue if the three strategies differ. Service metrics are the Phase 7 means. Cost, cost per completed order, and break-even are the Phase 8 base case, and the phase stops if repricing the simulation summary does not match those tables. Average delivery time is minutes from order arrival to drop-off. Coverage is the Phase 4 share of synthetic households assigned to a store.

The retailer-operated row copies the store-anchored service results and reprices labor with the BLS ECEC ratio of total compensation to wages, 1.4287. The third-party row leaves delivery time, SLA, utilization, completion, and store workload empty. Its cost is store labor plus the assumed customer delivery fee paid to a partner, using the store-anchored completed orders as the volume. The fee is passed through, so break-even retains only the assumed basket margin. Neither row is a company measurement.

Phase 10 moves one parameter at a time around the medium-demand baseline. Simulated levels use five replications, seed `20261130`, and order-seed offset 5000. The three strategies in a replication share the orders. Wage and fuel levels reprice those baseline replications. Travel-time thresholds are read from the Phase 4 coverage table and reuse the baseline service results when household coverage does not change. The staffing search crosses 2, 4, and 6 pickers per store with 4, 8, and 12 drivers, using a separate seed offset of 9000. A grid point is feasible when the mean share of received orders inside 45 minutes is at least 0.80. Among feasible points, the lowest cost per completed order is reported. That point is not called a global optimum. Each metric reports the replication mean, the sample standard deviation, and a 95 percent t interval. Paired intervals compare a level with the baseline on the same replication index. The intervals are not adjusted for the number of factors.

Phase 11 is a local Streamlit view of the files those phases wrote. Scenario and strategy controls filter rows. They do not generate a new sample or a new cost. A missing file is shown as missing. Maps larger than 1.5 MB, including the service-area map, stay unloaded until the reader asks for them.

Phase 12 checks the saved results without replacing them. Household points are tested with a covered-by join in EPSG:32616. Orders are drawn again from the saved households and seed `20261130` and compared with the saved order file. Delivered dispatch batches must be from 1 through 3 orders, and a pickup cannot precede readiness. The Phase 8 cost function is applied to `simulation_summary.csv` and compared with `strategy_cost_comparison.csv`. The same command then runs the unit tests.
