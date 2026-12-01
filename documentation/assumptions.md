# Assumptions

Phase 0 records decisions that are explicit and leaves later scientific choices unset.

## Recorded in configuration

- The study area is the union of the official City of Atlanta neighborhoods North Buckhead, Buckhead Forest, Buckhead Heights, and Buckhead Village. There is no single official neighborhood named only Buckhead. NPU B neighborhoods that do not include Buckhead in the name are outside the study polygon.
- Exchange coordinates use EPSG:4326.
- EPSG:32616 is the projected CRS. The dissolved polygon's centroid longitude is about -84.370, which is in UTM zone 16N, and the polygon does not cross into zone 17.
- Georgia and Fulton County are identified by Census FIPS codes `13`, `121`, and `13121`. The neighborhood download did not fill FULLFIPS, so those codes are not a spatial proof of county membership.
- Demand and simulation random seeds are reserved as `20261130`.
- The demand scenario names are `low`, `medium`, and `high`, in that order.
- The three delivery strategies are `store_anchored`, `zone_based`, and `dynamic_repositioning`, with the driver rules in `config/operations.yaml`.
- Simulation time will be measured in minutes.
- Currency for later cost calculations is USD.
- Driving edges without a usable OSM maxspeed use the fallback speeds in `config/geography.yaml`. Those speeds are assumptions. The network buffer is 1,000 meters and the maximum store-to-node snap distance is 250 meters.
- Synthetic demand uses seed `20261130`. Mean orders per household per operating day are 0.02, 0.05, and 0.10 for low, medium, and high. Those rates were chosen before the run. They are not observed tickets. Basket means are 28, 45, and 70 USD. Item means are 8, 14, and 22. Pick time is 4 minutes plus 0.6 minutes per item. The operating day is the local weekday 2026-11-30, a representative day, not a forecast.
- Each household has demand weight 1. Income and vehicles are context attributes. They do not change the order rate.
- Household counts use ACS `B11001_E001` times the share of the block-group area inside the study polygon, then largest-remainder rounding. That product is an estimate, not a Census count of the neighborhood.
- Assignment allows each store at most 40 percent of synthetic households. The assignment threshold is 20 minutes. Coverage is also reported at 10, 15, and 30 minutes. The service-area drawing is a 35 meter buffer around reachable road edges.
- Two delivery zones are a seeded k-means partition of household points, with block groups taking the majority label. A store is eligible for a zone when it lies on the zone polygon or the estimated drive to the zone's representative point is within 10 minutes.
- Each strategy has its own fleet of 8 synthetic drivers, two per selected store in the store-anchored fleet. A driver takes one dispatch at a time. Phase 6 lets that dispatch be a batch of up to 3 orders from one store, collected together and dropped in sequence (`max_batch_orders` in `config/operations.yaml`). The shift runs from hour 8 inclusive through hour 21 exclusive. The three fleets are alternatives. They are not 24 people working at once.
- Dispatch settings in `config/dispatch.yaml` are assumed inputs: 2-minute rounds, a 45-minute delivery deadline, a 60-minute limit on lateness, a 5-minute wait limit at the store, and a 10-minute batch ready window. Objective weights are in minutes: lateness 2 per minute, 240 for an order left unserved, 15 minutes of slack before extra urgency weight applies, 1 per waiting order at a store, 1 per hour a driver has worked, and 1 per minute of repositioning. These are planning weights. They are not prices.
- Phase 6 readiness is the order time plus the Phase 3 pick time. Picker queues and staging capacity are not modeled until Phase 7.
- Phase 7 store operations in `config/simulation.yaml` are assumed inputs: 2 pickers per store, working 08:00 to 21:00. Pick time is lognormal with mean equal to the Phase 3 estimate and a coefficient of variation of 0.25. Packing is lognormal with a mean of 2 minutes and a coefficient of variation of 0.25. Each store has 10 staging slots. A picker finishes an order started before 21:00, and an order still waiting at 21:00 is not picked. No staffing, timing, or staging figure was observed.
- Phase 7 runs 10 replications per scenario. Replication 1 uses the Phase 3 order file. Each later replication draws a new order day with the Phase 3 generator, seed `20261130`, and offset 1000 plus 10 times the replication plus the scenario index. Durations use offset 2000 on the same pattern. Households keep their Phase 4 store. All three strategies in a replication see the same orders and durations.
- The SLA is the 45-minute delivery target in `config/dispatch.yaml`, measured from order arrival to drop-off.

- Phase 8 assumed values in `config/costs.yaml`: wages only, with labor burden multiplier 1.0, and no overtime premium (multiplier 1.0) because federal overtime is weekly. Annual vehicle costs are spread over 365 days, and a month is 30 operating days that resemble the simulated weekday. Revenue is an assumed 9.99 USD fee per completed order plus 25 percent of the synthetic delivered basket. Neither is a published fee or margin of any company. Each driver in service uses one dedicated vehicle.
- Phase 8 sourced values, all accessed 2026-11-30: BLS OEWS May 2025 hourly mean wages for the Atlanta-Sandy Springs-Roswell MSA, 24.28 USD for light truck drivers and 18.74 for stockers and order fillers. EIA regular gasoline, Lower Atlantic (PADD 1C), week of 2026-11-23: 3.305 USD per gallon. AAA Your Driving Costs 2026, national: maintenance 11.7 cents per mile, insurance 2,098, depreciation 4,422, and license, registration, and taxes 802 USD per year. Fuel economy of 24.0 mpg is derived from AAA's 17.3 cents per mile at 4.152 USD per gallon.

- Phase 9 retailer-operated reference reuses the store-anchored simulation. Its only difference is the labor burden, 1.4287, from the BLS ECEC private-industry ratio for the second quarter of 2026. Third-party service metrics are left empty. The third-party cost uses the store-anchored completed orders and pays the assumed customer delivery fee to a partner. That fee is not a platform price.
- Phase 10 levels are in `config/experiments.yaml`. The baseline level matches the configured operating point. Other wage and fuel values are sensitivity bounds, not new sourced prices. The evening-peak profile doubles arrival weights for hours 16 through 20. No fifth store is added, and a trip stays at most 3 orders. The staffing rule of an 80 percent SLA share is an experiment setting.

## Left unset

The traffic multiplier remains unset. Order staging, store overhead, dispatch technology, administrative overhead, and customer support have no source and no amount. They are `not_estimated` in `config/costs.yaml` and are excluded from every total. Null means the value is absent. It does not mean zero. Strategy ranking is a later phase.
