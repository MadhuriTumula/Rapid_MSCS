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

Dispatch optimization, discrete-event simulation, and the cost model remain later phases.
