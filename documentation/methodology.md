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

Phase 2 retrieves a driving graph with OSMnx inside a 1,000 m buffer. Travel time for an edge is its OSM length divided by either the tagged maxspeed or a configured fallback. Census block groups come from 2024 TIGER/Line and are joined to 2024 ACS 5-year summary-file tables. Residential buildings are the OSM footprints whose tags identify residential use. Demand, dispatch, simulation, and cost methods are not implemented yet.
