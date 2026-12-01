# Sensitivity analysis and staffing search

Each simulated case uses five replications and the same orders across strategies. Cost-only cases reprice the baseline replications. Conclusions use the replication mean and a 95 percent t interval. Intervals are not adjusted for the number of factors.

The experiment scenario is medium. Each simulated case uses 5 replications and seed 20261130. Strategies in a replication share orders and pick durations. Wall-clock seconds: 168.1.

## Parameter levels

| Factor | Baseline | Low | Medium | High | Method |
|---|---|---:|---:|---:|---|
| daily_order_volume | medium (0.05) | 0.02 | 0.05 | 0.1 | simulated |
| hourly_demand_distribution | medium (baseline) | flat | baseline | evening_peak | simulated |
| number_of_stores | medium (4) | 2 | 4 | 4 | simulated |
| number_of_drivers | medium (8) | 4 | 8 | 12 | simulated |
| driver_wages | medium (24.28) | 16 | 24.28 | 32 | repriced |
| picker_wages | medium (18.74) | 14 | 18.74 | 26 | repriced |
| fuel_prices | medium (3.305) | 2.5 | 3.305 | 4.5 | repriced |
| picking_capacity | medium (2) | 1 | 2 | 4 | simulated |
| picking_time | medium (1) | 0.75 | 1 | 1.5 | simulated |
| travel_time_thresholds | medium (20) | 10 | 20 | 30 | coverage |
| traffic_multiplier | low (1) | 1 | 1.25 | 1.5 | simulated |
| batch_size | medium (3) | 1 | 3 | 3 | simulated |
| driver_repositioning_frequency | high (2) | 30 | 10 | 2 | simulated |
| store_capacity | medium (10) | 2 | 10 | 20 | simulated |

## What moves the results

Largest changes in SLA share, by strategy:
- dynamic_repositioning: daily_order_volume at low (+0.5825; paired interval excludes zero); picking_capacity at high (+0.4811; paired interval excludes zero); number_of_stores at low (-0.1520; paired interval excludes zero).
- store_anchored: daily_order_volume at low (+0.5853; paired interval excludes zero); picking_capacity at high (+0.4819; paired interval excludes zero); number_of_stores at low (-0.1514; paired interval excludes zero).
- zone_based: daily_order_volume at low (+0.5842; paired interval excludes zero); picking_capacity at high (+0.4844; paired interval excludes zero); number_of_stores at low (-0.1520; paired interval excludes zero).

Largest changes in cost per completed order, by strategy:
- dynamic_repositioning: daily_order_volume at low (+8.0094; paired interval excludes zero); picking_capacity at low (+5.7264; paired interval excludes zero); picking_time at high (+4.4700; paired interval excludes zero).
- store_anchored: daily_order_volume at low (+8.0874; paired interval excludes zero); picking_capacity at low (+5.5085; paired interval excludes zero); picking_time at high (+4.3719; paired interval excludes zero).
- zone_based: daily_order_volume at low (+7.9409; paired interval excludes zero); picking_capacity at low (+5.6960; paired interval excludes zero); picking_time at high (+4.3985; paired interval excludes zero).

## Bottlenecks

Baseline picker utilization is 78.5% of staffed picker hours.
Changing staging slots moves the SLA share by at most 0.0000.
Changing pickers per store moves the SLA share by -0.1168 to 0.4844 relative to the baseline.

## Minimum viable demand

- store_anchored: the baseline completes 333.8 orders a day, above the break-even of 224.5 completed orders. Break-even uses the assumed delivery fee and basket margin.
- zone_based: the baseline completes 331.0 orders a day, above the break-even of 226.1 completed orders. Break-even uses the assumed delivery fee and basket margin.
- dynamic_repositioning: the baseline completes 334.0 orders a day, above the break-even of 228.0 completed orders. Break-even uses the assumed delivery fee and basket margin.

## Staffing search

The grid is searched at medium demand. A point is feasible when its mean share of received orders inside the delivery target is at least the rule. Among feasible points, the lowest cost per completed order is selected. If none is feasible, the highest SLA point is reported and is not called feasible. The search is not a proof of a global optimum.

- store_anchored: the reported point is 6 pickers and 4 drivers. It meets the SLA rule of 80.0%. SLA is 82.1% (+0.6619 versus the baseline) and cost per completed order is $13.62 (-0.6271 USD versus the baseline). Rule: lowest cost among points meeting the sla rule.
  At 6 pickers, 12 drivers reaches 84.9% SLA at $18.56 per completed order. The reported point is the lowest cost among points that meet the rule, not the highest SLA.
- zone_based: the reported point is 6 pickers and 4 drivers. It meets the SLA rule of 80.0%. SLA is 81.1% (+0.6541 versus the baseline) and cost per completed order is $13.67 (-0.7944 USD versus the baseline). Rule: lowest cost among points meeting the sla rule.
  At 6 pickers, 12 drivers reaches 85.0% SLA at $18.67 per completed order. The reported point is the lowest cost among points that meet the rule, not the highest SLA.
- dynamic_repositioning: the reported point is 6 pickers and 4 drivers. It meets the SLA rule of 80.0%. SLA is 84.0% (+0.6813 versus the baseline) and cost per completed order is $13.65 (-0.9317 USD versus the baseline). Rule: lowest cost among points meeting the sla rule.
  At 6 pickers, 12 drivers reaches 84.9% SLA at $18.76 per completed order. The reported point is the lowest cost among points that meet the rule, not the highest SLA.

## Solver

The experiments solved 141,371 dispatch rounds in 151.1 solver-seconds. 0 rounds were not optimal.

## Limits

- One parameter moves at a time, so interactions are not measured. The staffing search is the exception, and it covers only the listed picker and driver counts.
- A 95 percent t interval that excludes zero is run-to-run uncertainty for that comparison. Intervals are not adjusted for the number of factors.
- The search does not prove a global optimum. A selected point can cost more than the baseline.
- Wage and fuel levels other than the baseline are sensitivity bounds, not new sourced prices.
- No fifth store was added. Batch size cannot exceed 3 orders.
- Travel-time results are copied from the baseline when Phase 4 household coverage is the same at every listed threshold.
- Revenue remains the Phase 8 assumption. Unestimated overhead stays out of cost.
