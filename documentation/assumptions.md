# Assumptions

Phase 0 records decisions that are explicit and leaves later scientific choices unset.

## Recorded in configuration

- The provisional place name is Buckhead, inside Fulton County, Georgia. This is a study choice, labeled `assumed_input`. It is not an official boundary.
- Exchange coordinates will use EPSG:4326.
- EPSG:32616 (WGS 84 / UTM zone 16N) is the candidate CRS for local distance and area. Its status is `pending_phase1_verification` because Atlanta is near the UTM zone 16/17 boundary.
- Georgia and Fulton County are identified by Census FIPS codes `13`, `121`, and `13121`. The code list URL is the Census ANSI reference page. No boundary file was downloaded.
- Demand and simulation random seeds are reserved as `20261130`.
- The demand scenario names are `low`, `medium`, and `high`, in that order.
- The three delivery strategies are `store_anchored`, `zone_based`, and `dynamic_repositioning`, with the driver rules in `config/operations.yaml`.
- Simulation time will be measured in minutes.
- Currency for later cost calculations is USD.

## Left unset

No value is stored for the study polygon, store set, arrival rates, basket values, picking times, driver counts, shift hours, traffic multiplier, wages, fuel price, or any other operating cost. Null in the YAML files means the value is absent. It does not mean zero.

Household behavior, service targets, zone geometry, and revenue assumptions are not implied by this phase.
