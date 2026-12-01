# Strategy comparison

This comparison uses the same Phase 7 demand scenarios, the same Phase 4 road network, and the same delivery-time target for every row. The three simulated strategies are the Phase 7 service results and the Phase 8 cost results. The retailer-operated and third-party rows are references. They are not measurements from a retailer or a delivery platform.

All five rows use the Phase 7 demand scenarios, the Phase 4 road network and household assignment, and the configured delivery-time target. Coverage is the share of synthetic households assigned to a store. It does not change with the driver strategy.

Household coverage is the Phase 4 assignment: 12,093 of 12,213 synthetic households. Driver strategy does not change that share. Population coverage is the area-weighted estimate inside the road corridor, not the share of the neighborhood outline.

Average delivery time is minutes from order arrival to drop-off. SLA attainment is the share of received orders delivered inside the configured target.

## Low demand

| Strategy | Completed | Unserved | Avg delivery (min) | P90 (min) | SLA | Driver utilization | Orders per driver-hour | Cost per completed order | Coverage | Break-even orders/day |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Store-anchored | 219.7 | 30.0 | 17.60 | 28.21 | 85.7% | 24.9% | 2.11 | $21.61 | 99.02% | 280.9 |
| Zone-based | 220.1 | 29.6 | 17.50 | 27.85 | 85.8% | 28.4% | 2.12 | $21.71 | 99.02% | 283.3 |
| Dynamic repositioning | 220.1 | 29.6 | 17.67 | 28.01 | 85.7% | 30.3% | 2.12 | $21.81 | 99.02% | 285.1 |
| Retailer-operated reference | 219.7 | 30.0 | 17.60 | 28.21 | 85.7% | 24.9% | 2.11 | $30.38 | 99.02% | 397.3 |
| Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $18.91 | 99.02% | 281.3 |

Among the simulated strategies, Store-anchored has the lowest cost per completed order and Dynamic repositioning the highest, a spread of $0.21. SLA attainment runs from 85.7% to 85.8%.
Picker utilization is 38.1% and the mean wait for a picker is 4.9 minutes, across the simulated strategies, which share the orders.
The retailer-operated reference costs $30.38 per completed order, $8.77 above the store-anchored estimate. Its cost basis is estimated employee burden.
The third-party reference costs $18.91 per completed order, $2.70 below the store-anchored estimate. Its cost basis is counterfactual partner payment.

## Medium demand

| Strategy | Completed | Unserved | Avg delivery (min) | P90 (min) | SLA | Driver utilization | Orders per driver-hour | Cost per completed order | Coverage | Break-even orders/day |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Store-anchored | 334.2 | 280.2 | 68.22 | 103.67 | 17.6% | 39.2% | 3.21 | $14.33 | 99.02% | 222.6 |
| Zone-based | 332.6 | 281.8 | 68.14 | 103.60 | 17.6% | 43.4% | 3.20 | $14.54 | 99.02% | 224.1 |
| Dynamic repositioning | 334.7 | 279.7 | 68.30 | 103.68 | 17.7% | 50.5% | 3.22 | $14.64 | 99.02% | 226.2 |
| Retailer-operated reference | 334.2 | 280.2 | 68.22 | 103.67 | 17.6% | 39.2% | 3.21 | $20.09 | 99.02% | 315.0 |
| Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $15.87 | 99.02% | 173.3 |

Among the simulated strategies, Store-anchored has the lowest cost per completed order and Dynamic repositioning the highest, a spread of $0.31. SLA attainment runs from 17.6% to 17.7%.
Picker utilization is 79.0% and the mean wait for a picker is 53.7 minutes, across the simulated strategies, which share the orders.
The retailer-operated reference costs $20.09 per completed order, $5.76 above the store-anchored estimate. Its cost basis is estimated employee burden.
The third-party reference costs $15.87 per completed order, $1.54 above the store-anchored estimate. Its cost basis is counterfactual partner payment.

## High demand

| Strategy | Completed | Unserved | Avg delivery (min) | P90 (min) | SLA | Driver utilization | Orders per driver-hour | Cost per completed order | Coverage | Break-even orders/day |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Store-anchored | 305.2 | 921.5 | 86.34 | 105.95 | 3.8% | 35.4% | 2.93 | $15.66 | 99.02% | 171.5 |
| Zone-based | 301.4 | 925.3 | 86.38 | 106.06 | 3.7% | 38.9% | 2.90 | $16.00 | 99.02% | 172.5 |
| Dynamic repositioning | 304.9 | 921.8 | 86.51 | 106.06 | 3.7% | 48.8% | 2.93 | $16.10 | 99.02% | 174.3 |
| Retailer-operated reference | 305.2 | 921.5 | 86.34 | 105.95 | 3.8% | 35.4% | 2.93 | $21.98 | 99.02% | 242.8 |
| Third-party reference | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | unavailable | $16.45 | 99.02% | 111.9 |

Among the simulated strategies, Store-anchored has the lowest cost per completed order and Dynamic repositioning the highest, a spread of $0.45. SLA attainment runs from 3.7% to 3.8%.
Picker utilization is 96.3% and the mean wait for a picker is 68.3 minutes, across the simulated strategies, which share the orders.
The retailer-operated reference costs $21.98 per completed order, $6.32 above the store-anchored estimate. Its cost basis is estimated employee burden.
The third-party reference costs $16.45 per completed order, $0.79 above the store-anchored estimate. Its cost basis is counterfactual partner payment.

## How the references differ

Service results are the store-anchored simulation, because a retailer running its own drivers from its own stores is that operating pattern in this model. The difference is the labor burden: employed pickers and drivers are costed with the BLS ECEC benefits ratio instead of wages only. This is not a measured operation of any retailer.

The employee labor burden is 1.4287 (sourced, bls_ecec). Private-industry total compensation 46.89 USD per hour (CMU2010000000000D) divided by wages and salaries 32.82 (CMU2020000000000D), second quarter 2026.

No public measurement of delivery time, SLA, utilization, or order completion for a grocery platform in this study area was retrieved, so those metrics are unavailable. The cost is a counterfactual on the store-anchored order volume: the store still picks, and the assumed customer delivery fee is paid to a partner instead of driver wages, fuel, and vehicle costs. The fee is not a platform's published price or commission.

The partner payment equals the assumed customer delivery fee in `config/costs.yaml`. That fee is passed through, so it is both assumed revenue and an assumed cost, and it cancels in the break-even. Retained revenue is the assumed basket-margin share. No merchant commission is added.

## Limits

- The simulated strategies share orders within each replication. Their differences are operating rules, not different demand.
- Cost and break-even use the Phase 8 parameter set. Revenue is assumed. A public delivery fee is not an internal cost.
- The retailer reference is the reused simulation with a different labor burden. Equal service figures are equal because the operation was not re-simulated.
- Third-party service metrics are unavailable because no study-area measurement was retrieved. Its cost and break-even are counterfactuals on the named strategy's completed orders.
- Order staging, store overhead, dispatch technology, administrative overhead, and customer support stay out of every cost, as in Phase 8.
- Coverage is household assignment. It is not evidence that a platform serves the same households.
