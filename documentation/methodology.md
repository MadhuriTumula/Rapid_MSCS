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

Phases 1 through 13 will document each method as it is implemented. No method beyond configuration validation has been executed.
