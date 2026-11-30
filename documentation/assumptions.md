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

## Left unset

The study polygon and the classified store set are saved. Arrival rates, basket values, picking times, driver counts, shift hours, the traffic multiplier, wages, fuel price, and other operating costs remain unset. Null in the YAML files means the value is absent. It does not mean zero.

Household behavior, service targets, zone geometry, and revenue assumptions are not implied by this phase.
