# PROJECT SPECIFICATION
# Geospatial Cost Optimization for Rapid Grocery Delivery in the United States

**Project Type:** M.S. Computer Science Non-Thesis Capstone  
**Development Environment:** macOS, Cursor IDE, Python 3.12, QGIS  
**Primary Study Area:** Selected neighborhood area within Fulton County, Georgia  
**Provisional Study Area:** Buckhead, Atlanta  
**Implementation Approach:** Python-based GIS, optimization, discrete-event simulation, and financial analysis  
**Development Method:** Phase-by-phase implementation using Cursor Agent

---

# 1. MASTER INSTRUCTIONS FOR CURSOR

You are acting as a senior Python developer, GIS engineer, operations research specialist, and research assistant.

Your responsibility is to help develop a complete, reproducible, academically defensible research prototype for the project described in this document.

Read this entire specification before writing code.

## 1.1 How you must work

Follow these rules throughout the project:

1. Implement the project phase by phase, in the exact order specified below.
2. Do not attempt to implement all phases at once.
3. Do not skip a phase or silently assume that its requirements are complete.
4. Before implementing a phase, inspect the existing project structure and code.
5. Generate complete, executable Python modules rather than isolated code snippets.
6. Explain the purpose of every major module, algorithm, and important design decision.
7. Include input validation, error handling, logging, and appropriate comments.
8. Write reusable functions instead of putting all logic into one large script.
9. Store configurable parameters in configuration files rather than hardcoding them throughout the code.
10. Use consistent data schemas, coordinate reference systems, naming conventions, and folder structures.
11. Include unit tests for important calculations and algorithms.
12. Do not create fake outputs or claim that a module works without running it.
13. Do not overwrite existing working files without explaining why.
14. Preserve raw data separately from cleaned and processed data.
15. Use fixed random seeds for synthetic data and simulation experiments.
16. Document data sources, assumptions, transformations, and limitations.
17. If an external data source is unavailable, explain the issue and suggest an alternative. Do not silently substitute fabricated data.
18. If a requirement is ambiguous, identify the ambiguity and ask one focused question before making a major design decision.
19. Do not proceed to the next phase until the current phase passes its completion checklist.
20. Keep the implementation appropriate for a graduate-level Computer Science capstone.

## 1.2 Required response after every phase

After completing each phase, provide:

- What was implemented.
- Files created or modified.
- Explanation of the architecture.
- Explanation of algorithms and calculations.
- Data sources used.
- Commands to execute the modules.
- Actual execution and testing results.
- Generated outputs and their locations.
- Known limitations.
- Remaining issues.
- A checklist showing whether the phase is complete.

Do not mark a phase complete if its essential code has not been executed and validated.

---

# 2. PROJECT OVERVIEW

## 2.1 Background

Quick-commerce platforms such as Blinkit use localized fulfillment and rapid delivery to serve nearby customers.

The United States has a different grocery retail environment. Instead of assuming that every delivery platform can operate independent dark stores, this research explores a hypothetical model in which existing supermarkets act as localized fulfillment hubs.

Examples of existing grocery retailers that may be represented in the study area include Walmart, Publix, Kroger, and other supermarkets.

The project will investigate how existing stores can be selected and configured as fulfillment hubs, how customer orders can be assigned to stores, and how delivery partners can be allocated efficiently.

The project will use GIS, road-network analysis, optimization, and simulation to evaluate different operating strategies.

This is a research prototype. It does not represent an actual partnership with any retailer.

## 2.2 Main research question

**How can existing grocery retail stores be optimally selected and configured as localized fulfillment hubs for a quick-commerce grocery delivery model in the United States, using GIS-based service-area analysis and dynamic delivery-partner allocation, and how do alternative fulfillment and dispatch strategies compare in terms of delivery efficiency and operating cost?**

## 2.3 Research objectives

1. Identify suitable existing supermarkets within a selected study area.
2. Analyze their geographic coverage using road-network travel times.
3. Estimate spatial grocery demand using demographic information and synthetic household data.
4. Assign households and orders to appropriate fulfillment stores.
5. Develop and compare multiple delivery-partner allocation strategies.
6. Implement route optimization and order batching.
7. Simulate order fulfillment and delivery operations.
8. Develop an operating-cost model.
9. Compare alternative operating strategies using measurable performance indicators.
10. Conduct sensitivity analysis to understand how demand, labor cost, fuel cost, and operational capacity affect feasibility.

## 2.4 Research questions

**RQ1 – Geographic optimization**

Which existing supermarkets provide the most effective geographic coverage of the selected study area based on road-network travel times?

**RQ2 – Demand modeling**

How do household density, demographic characteristics, and spatial demand distribution influence store capacity and delivery feasibility?

**RQ3 – Delivery-partner allocation**

How do store-anchored, zone-based pooled, and dynamically repositioned delivery-partner strategies affect delivery times, utilization, and fulfillment performance?

**RQ4 – Economic feasibility**

How do the different strategies compare in operating cost per order, delivery efficiency, and estimated break-even requirements?

---

# 3. SCOPE AND LIMITATIONS

## 3.1 Geographic scope

The project will focus on a smaller, clearly defined study area within Fulton County, Georgia.

Buckhead, Atlanta, is the provisional study area.

Do not assume that a geocoded search result for "Buckhead" is an official or exact neighborhood boundary.

First, identify a defensible geographic boundary using available official geographic data, such as City of Atlanta neighborhood boundaries or relevant planning boundaries.

If the official boundary does not align with the intended research area, create a clearly documented study polygon.

The final study boundary must be saved and reused consistently throughout the project.

## 3.2 Store scope

Target approximately 5–10 existing supermarkets, depending on the availability and geographic distribution of suitable stores.

Do not force the project to include exactly ten stores.

A store should only be included if its location and identity can be reasonably validated.

Maintain separate classifications for:

- Confirmed stores.
- Potential stores requiring verification.
- Excluded or duplicate locations.

## 3.3 Operating model

Use the following hypothetical operating model:

- Existing supermarkets function as fulfillment hubs.
- Store employees or dedicated pickers prepare orders.
- Orders are assigned to an eligible store.
- Delivery partners are allocated according to the selected operating strategy.
- Delivery partners collect prepared orders and deliver them to synthetic household locations.
- Driver availability, store workload, travel time, and order readiness influence dispatch decisions.

Do not assume that actual retailers currently permit this arrangement.

Do not claim access to proprietary retailer data.

## 3.4 What this project will include

- Geographic data collection.
- Supermarket location analysis.
- Road-network extraction.
- Census demographic analysis.
- Residential building analysis.
- Synthetic household generation.
- Synthetic order generation.
- Store assignment.
- Service-area analysis.
- Driver allocation.
- Dispatch optimization.
- Route optimization.
- Order batching.
- Dynamic driver repositioning.
- Discrete-event simulation.
- Financial analysis.
- Strategy comparison.
- Sensitivity analysis.
- Visualization and reporting.

## 3.5 What this project will not include

Do not expand the project into the following:

- A production grocery delivery application.
- A consumer ordering website.
- A real payment system.
- Real-time integration with Walmart, Publix, or other retailers.
- Access to confidential retailer order data.
- Actual driver GPS tracking.
- A real-time traffic prediction system.
- Machine-learning demand prediction unless justified by available data and research objectives.
- A full commercial logistics platform.
- A mobile application.
- Unnecessary cloud infrastructure.
- Unverified claims about actual retailer operating costs.

The focus is on a research prototype, not commercial deployment.

---

# 4. TECHNICAL ARCHITECTURE

Develop the project as a modular Python application.

The main processing pipeline should be:

**Data Collection → Data Cleaning → GIS Analysis → Demand Modeling → Store Assignment → Dispatch Optimization → Simulation → Cost Analysis → Evaluation → Dashboard**

## 4.1 Technology stack

Use the following tools unless there is a strong technical reason to recommend an alternative.

| Component | Technology |
|---|---|
| IDE | Cursor |
| Programming language | Python 3.12 |
| GIS processing | GeoPandas, Shapely |
| Geographic data | OpenStreetMap |
| Road networks | OSMnx, NetworkX |
| Demographic data | US Census ACS |
| Optimization | Google OR-Tools, SciPy |
| Simulation | SimPy |
| Data analysis | Pandas, NumPy |
| Visualization | Folium, Matplotlib, Plotly |
| Dashboard | Streamlit |
| GIS inspection | QGIS |
| Testing | Pytest |
| Version control | Git |
| Configuration | YAML |
| Documentation | Markdown |

Do not add unnecessary dependencies.

Before installing a new package, explain why it is needed.

## 4.2 Expected folder structure

Create and maintain this structure:

```text
Rapid_Grocery_Delivery/
│
├── config/
│   ├── study_area.yaml
│   ├── data_sources.yaml
│   ├── demand.yaml
│   ├── operations.yaml
│   ├── simulation.yaml
│   └── costs.yaml
│
├── data/
│   ├── raw/
│   │   ├── boundaries/
│   │   ├── stores/
│   │   ├── roads/
│   │   ├── census/
│   │   └── buildings/
│   │
│   ├── processed/
│   │   ├── boundaries/
│   │   ├── stores/
│   │   ├── roads/
│   │   ├── households/
│   │   ├── orders/
│   │   └── matrices/
│   │
│   └── synthetic/
│
├── src/
│   ├── data_collection/
│   ├── preprocessing/
│   ├── gis/
│   ├── demand/
│   ├── optimization/
│   ├── simulation/
│   ├── economics/
│   ├── evaluation/
│   ├── visualization/
│   └── utils/
│
├── notebooks/
│
├── results/
│   ├── maps/
│   ├── charts/
│   ├── tables/
│   ├── simulation/
│   └── reports/
│
├── dashboard/
│
├── documentation/
│   ├── data_sources.csv
│   ├── assumptions.md
│   ├── methodology.md
│   ├── limitations.md
│   └── technical_documentation.md
│
├── tests/
│
├── logs/
│
├── requirements.txt
├── README.md
├── PROJECT_SPECIFICATION.md
└── .gitignore
```

Adjust the structure only when necessary and document any changes.

---

# 5. DATA REQUIREMENTS AND SOURCES

All external data must have documented sources.

Create a data-source register containing:

- Dataset name.
- Source organization.
- Source URL.
- Date accessed.
- Geographic coverage.
- Data year.
- License or usage conditions.
- Processing performed.
- Known limitations.

## 5.1 Supermarket locations

Primary source: OpenStreetMap.

Use the OSM tag:

`shop=supermarket`

Potential supplementary sources:

- Walmart Store Finder.
- Publix Store Locator.
- Kroger Store Locator.
- Other official retailer store locators.

Required fields:

- store_id
- osm_type
- osm_id
- name
- brand
- operator
- address
- latitude
- longitude
- geometry
- verification_status

Requirements:

- Handle point and polygon geometries.
- Remove duplicate records.
- Preserve original OSM identifiers.
- Validate selected stores against available official retailer information.
- Do not infer missing brands.
- Do not invent store locations.
- Preserve excluded candidates and explain exclusions.

## 5.2 Road network

Primary source: OpenStreetMap.

Use OSMnx to retrieve the driving road network.

Required attributes:

- Node identifiers.
- Edge lengths.
- Road types.
- Directionality.
- Estimated speeds.
- Estimated travel times.

Requirements:

- Download a driving network covering the study area and an appropriate surrounding buffer.
- Preserve network connectivity.
- Calculate travel times using road-network paths.
- Save the graph in GraphML format.
- Validate that selected stores and household points can connect to the network.

Important limitation:

OSMnx-derived travel times are estimates. They are not live traffic observations.

Use configurable traffic multipliers or scenarios to represent slower traffic conditions.

Do not describe these estimates as actual traffic measurements.

## 5.3 Census demographics

Use the American Community Survey 5-year dataset.

Preferred initial dataset: 2024 ACS 5-year estimates, subject to availability and consistency with the project's data collection date.

Sources:

- https://www.census.gov/programs-surveys/acs/data/data-via-api.html
- https://api.census.gov/data/2024/acs/acs5.html
- https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html

Potential variables:

| Variable | Meaning |
|---|---|
| B01003 | Total population |
| B11001 | Household counts |
| B19013 | Median household income |
| B25003 | Tenure |
| B25044 | Vehicles available |
| B11016 | Household size |

Requirements:

- Use census block groups as the initial geographic unit.
- Join data using geographic identifiers.
- Preserve margins of error where available.
- Handle missing values transparently.
- Save source data and cleaned outputs.
- Create demographic maps.

Do not treat income or vehicle ownership as direct proof of grocery delivery demand.

Use demographic characteristics as contextual demand-model inputs, not as observed orders.

## 5.4 Residential buildings

Use OpenStreetMap building footprints where available.

Identify residential buildings using available building tags and classification information.

Requirements:

- Preserve OSM identifiers.
- Clean invalid geometries.
- Remove duplicate features.
- Calculate building areas in a suitable projected coordinate system.
- Associate buildings with census block groups.
- Document incomplete OSM building coverage.

Do not classify every building as residential.

## 5.5 Synthetic household data

Actual household-level customer information is not required.

Generate synthetic households using:

- Residential building locations.
- Census household counts.
- Household size distributions.
- Income bands.
- Vehicle availability distributions.
- Spatial population density.

Each household must have:

- household_id
- latitude
- longitude
- block_group
- household_size
- income_band
- vehicle_availability
- demand_weight

Requirements:

- Use synthetic identifiers.
- Do not create real people's names.
- Do not generate or expose real household addresses.
- Use fixed random seeds.
- Calibrate household counts to available aggregate census information.
- Document every synthetic-data assumption.

Do not use only block-group centroids to represent households. Use building-based spatial distribution where the data allows it.

## 5.6 Synthetic order data

Generate synthetic orders based on configurable demand assumptions.

Required fields:

- order_id
- household_id
- order_timestamp
- assigned_store_id
- basket_value
- item_count
- estimated_pick_time
- priority
- demand_scenario

Model at least three demand scenarios:

1. Low demand.
2. Medium demand.
3. High demand.

Start with configurable hourly arrival patterns and a Poisson arrival process where appropriate.

Treat the arrival model as a modeling assumption, not observed retailer demand.

Use fixed random seeds to make experiments reproducible.

## 5.7 Operating cost data

Use publicly available sources where possible.

Potential sources:

- Bureau of Labor Statistics: https://www.bls.gov/oes/
- BLS Occupational Outlook Handbook: https://www.bls.gov/OOH/transportation-and-material-moving/delivery-truck-drivers-and-driver-sales-workers.htm
- Energy Information Administration: https://www.eia.gov/petroleum/gasdiesel/
- Environmental Protection Agency: https://www.epa.gov/

Potential cost components:

- Driver wages.
- Picker wages.
- Fuel.
- Vehicle maintenance.
- Insurance.
- Vehicle depreciation or leasing.
- Packaging.
- Dispatch technology.
- Administrative overhead.

Requirements:

- Record the source and date for every sourced cost.
- Clearly label estimated or assumed values.
- Keep assumptions configurable.
- Do not present estimated costs as confidential or actual retailer costs.
- Distinguish merchant delivery fees from internal delivery operating costs.

---

# 6. OPERATIONAL STRATEGIES TO COMPARE

Implement three delivery-partner strategies.

These strategies must be evaluated using the same study area, demand assumptions, store set, and simulation conditions.

## Strategy A: Store-anchored drivers

Description:

- Drivers are assigned to individual stores.
- Drivers wait at their assigned store when idle.
- Orders from that store are assigned to available drivers.
- After delivery, drivers return to their assigned store.

Purpose:

Establish a baseline operating strategy.

## Strategy B: Zone-based pooled drivers

Description:

- Divide the study area into operational zones.
- Drivers are shared across multiple eligible stores within a zone.
- Dispatch considers driver location, order readiness, store workload, and delivery travel time.
- Drivers may serve different stores within their eligible zone.

Purpose:

Evaluate whether pooled driver allocation improves utilization and reduces idle time.

This should be the primary alternative to the store-anchored baseline.

## Strategy C: Dynamic driver repositioning

Description:

- Drivers may be repositioned based on expected demand and store workload.
- Candidate repositioning locations may include stores or selected zone locations.
- Repositioning decisions must consider travel time, operational cost, and the opportunity cost of making a driver unavailable.
- Drivers already delivering an order must not be treated as available.

Purpose:

Evaluate whether proactive positioning improves future order fulfillment.

Do not assume that dynamic repositioning is automatically superior.

All strategies must be implemented using transparent rules and measurable outcomes.

---

# 7. PHASE-BY-PHASE IMPLEMENTATION PLAN

Implement the following phases in order.

Do not begin the next phase until the current phase has been tested and reviewed.

---

# PHASE 0 – PROJECT ENVIRONMENT AND FOUNDATION

## Objective

Set up the development environment and establish the project architecture.

## Tasks

1. Inspect the current project folder.
2. Create the required folder structure.
3. Set up Python 3.12 virtual environment.
4. Create `requirements.txt`.
5. Create `.gitignore`.
6. Initialize Git if not already initialized.
7. Create the main README.
8. Create initial YAML configuration files.
9. Add logging utilities.
10. Add a basic test structure.

## Requirements

- Do not install every possible dependency unnecessarily.
- Install only the packages needed for the next implementation phase.
- Ensure Cursor uses the project's virtual environment.
- Verify Python version and package installation.

## Completion criteria

- Project structure exists.
- Python environment works.
- Dependencies install successfully.
- README explains setup.
- Git ignores virtual environments and raw data where appropriate.
- A basic test runs successfully.

---

# PHASE 1 – STUDY AREA AND STORE DATA COLLECTION

## Objective

Define a defensible study boundary and identify existing supermarkets.

## Tasks

1. Retrieve or construct the study-area boundary.
2. Check that the boundary is appropriate for the research.
3. Save the boundary as GeoJSON.
4. Download supermarket features from OpenStreetMap.
5. Extract store names, brands, operators, and available addresses.
6. Handle points and polygon geometries.
7. Generate representative points for polygon stores.
8. Detect duplicates.
9. Create a preliminary store map.
10. Create a store-validation report.

## Required outputs

- `study_area.geojson`
- `stores_raw.geojson`
- `stores_cleaned.geojson`
- `stores.csv`
- `store_validation_report.csv`
- `store_locations_map.html`

## Important limits

- Target 5–10 suitable stores, not an arbitrary fixed number.
- Do not invent or fabricate locations.
- Do not assume every OSM store record is current.
- Do not assume a geocoded Buckhead polygon is an official boundary.
- Preserve unverified candidates separately.

## Completion criteria

The study boundary is documented, candidate stores are mapped, duplicates are reviewed, and the selected store set is defensible.

---

# PHASE 2 – ROAD NETWORK AND GEOGRAPHIC DATA

## Objective

Build the geographic foundation for network-based delivery analysis.

## Tasks

1. Retrieve the driving road network using OSMnx.
2. Include a suitable buffer around the study area.
3. Add or calculate road speeds.
4. Calculate estimated travel times.
5. Validate network connectivity.
6. Snap store representative points to network nodes or edges appropriately.
7. Retrieve ACS demographic data.
8. Retrieve TIGER/Line block-group polygons.
9. Join ACS data to block groups.
10. Retrieve residential building footprints.
11. Clean and classify building features.
12. Create demographic and building maps.

## Required outputs

- `road_network.graphml`
- `road_nodes.csv`
- `road_edges.csv`
- `block_groups.geojson`
- `acs_demographics.csv`
- `residential_buildings.geojson`
- `demographic_maps.html`
- `road_network_map.html`

## Important limits

- Do not use straight-line distance as a substitute for road travel time.
- Do not claim live traffic accuracy.
- Do not silently discard missing census records.
- Do not treat all buildings as residential.
- Use an appropriate projected CRS for area and distance calculations.
- Record the CRS of every spatial dataset.

## Completion criteria

The network is connected sufficiently for the study, store locations can be associated with the network, and demographic and residential datasets are cleaned and documented.

---

# PHASE 3 – SYNTHETIC HOUSEHOLD AND DEMAND GENERATION

## Objective

Generate realistic but explicitly synthetic spatial households and grocery orders.

## Tasks

1. Associate residential buildings with block groups.
2. Estimate household counts using census data.
3. Generate household points within or around suitable residential buildings.
4. Generate synthetic household attributes.
5. Define demand weights.
6. Create configurable order-arrival patterns.
7. Generate low-, medium-, and high-demand scenarios.
8. Generate basket values and item counts.
9. Estimate order-picking times.
10. Validate generated data.
11. Produce maps and descriptive statistics.

## Required outputs

- `synthetic_households.csv`
- `synthetic_households.geojson`
- `synthetic_orders.csv`
- `demand_summary.csv`
- `demand_distribution_map.html`
- `hourly_demand_chart.html`

## Important limits

- All household and order records must be identified as synthetic.
- Do not imply that simulated data represents real customers.
- Do not use personal identifying information.
- Use configurable assumptions and fixed random seeds.
- Explain how census totals influence household generation.
- Avoid unsupported demographic-to-purchasing behavior assumptions.

## Completion criteria

Synthetic households are spatially distributed, order scenarios can be reproduced, and the generated demand is documented and validated.

---

# PHASE 4 – GIS SERVICE AREAS AND STORE ASSIGNMENT

## Objective

Determine which households and orders can be served by each store.

## Tasks

1. Snap household points to the road network.
2. Snap stores to suitable network access points.
3. Calculate shortest network travel times.
4. Generate a store-to-household travel-time matrix.
5. Identify eligible stores for each household.
6. Assign households to stores based on travel time and configurable capacity.
7. Identify unserved households.
8. Generate network-based service areas.
9. Calculate coverage at 10, 15, 20, and 30 minutes.
10. Calculate population and synthetic-demand coverage.
11. Identify underserved locations.
12. Generate maps and coverage reports.

## Required outputs

- `store_household_travel_times.csv`
- `household_store_assignment.csv`
- `store_service_areas.geojson`
- `coverage_summary.csv`
- `unserved_households.csv`
- `service_area_map.html`
- `coverage_comparison.html`

## Important limits

- Do not use circular buffers as a substitute for road-network isochrones.
- Do not assign households using Euclidean distance alone.
- Keep travel-time thresholds configurable.
- Account for stores with insufficient capacity.
- Make unserved households visible in results.

## Completion criteria

Every household has a documented assignment status, travel-time matrix, coverage statistics, and service-area visualization.

---

# PHASE 5 – DELIVERY ZONES AND DRIVER MODEL

## Objective

Create the operational model for delivery partners.

## Tasks

1. Define operational zones.
2. Assign stores to eligible zones.
3. Define configurable driver counts.
4. Define driver shifts and working hours.
5. Define driver starting locations.
6. Define driver capacity.
7. Define driver availability.
8. Implement driver states.
9. Implement the three delivery strategies.

Required driver states:

- Available.
- Assigned.
- Waiting for order readiness.
- Delivering.
- Returning.
- Repositioning.
- Off shift.

## Required outputs

- `delivery_zones.geojson`
- `driver_config.yaml`
- `driver_state_model.py`
- `zone_store_assignment.csv`
- `driver_strategy_config.yaml`

## Important limits

- A driver cannot receive two simultaneous deliveries.
- A driver cannot be assigned while off shift.
- A driver must have a valid location.
- A driver must not be treated as available while delivering.
- Store and driver capacity constraints must be respected.

## Completion criteria

Zones, drivers, availability, and all three strategies can be represented consistently.

---

# PHASE 6 – DISPATCH, ROUTING, AND ORDER BATCHING

## Objective

Build the optimization algorithms for assigning orders to drivers.

## Tasks

1. Implement a baseline dispatch algorithm.
2. Implement zone-based pooled dispatch.
3. Implement dynamic repositioning.
4. Consider order readiness.
5. Consider driver availability.
6. Consider driver location.
7. Consider store workload.
8. Consider delivery travel time.
9. Consider delivery deadlines.
10. Implement single-order delivery.
11. Implement batching for two or three orders where feasible.
12. Calculate optimized delivery routes.
13. Compare dispatch results.

Use OR-Tools or SciPy when appropriate.

## Required optimization considerations

A dispatch decision may consider:

- Estimated travel time to the store.
- Order readiness.
- Delivery travel time.
- Driver workload.
- Driver shift availability.
- Order deadline.
- Batch compatibility.
- Repositioning cost.

Develop an explicit mathematical formulation for the optimization problem.

A possible objective is:

Minimize:

`Total operating cost + delivery delay penalties + unserved-order penalties`

Subject to:

- Driver capacity.
- Driver availability.
- Store eligibility.
- Order readiness.
- Delivery time constraints.
- Driver shift constraints.
- Feasible routes.

The exact formulation should be justified and documented.

## Required outputs

- `dispatch_results.csv`
- `driver_assignments.csv`
- `delivery_routes.csv`
- `batching_results.csv`
- `dispatch_comparison.csv`
- `dispatch_map.html`

## Important limits

- Do not optimize using straight-line distance alone.
- Do not assume batching always improves performance.
- Do not assign an order to an unavailable driver.
- Do not ignore order preparation time.
- Do not claim a globally optimal solution unless the solver and formulation support that claim.
- Record solver status, objective value, and computational time.

## Completion criteria

The dispatch algorithms produce feasible assignments and pass tests for capacity, availability, routing, and delivery constraints.

---

# PHASE 7 – DISCRETE-EVENT SIMULATION

## Objective

Simulate the complete order fulfillment and delivery process over time.

Use SimPy.

## Tasks

Model the following events:

1. Order arrival.
2. Store assignment.
3. Order picking.
4. Order packing and staging.
5. Driver dispatch.
6. Driver travel to store.
7. Order collection.
8. Customer delivery.
9. Driver return or repositioning.
10. Driver shift completion.

Simulate the three strategies under identical demand conditions.

Run repeated experiments with fixed and recorded random seeds.

## Required metrics

- Orders received.
- Orders completed.
- Orders unserved.
- Order waiting time.
- Picking time.
- Driver waiting time.
- Delivery time.
- Total fulfillment time.
- Driver utilization.
- Driver idle time.
- Store workload.
- Orders per driver-hour.
- Percentage delivered within the target SLA.
- Average and percentile delivery time.

## Required outputs

- `simulation_events.csv`
- `simulation_summary.csv`
- `driver_utilization.csv`
- `store_workload.csv`
- `strategy_performance.csv`
- Simulation charts.

## Important limits

- Do not use a simple static calculation as a replacement for discrete-event simulation.
- Drivers must change state consistently.
- Orders must follow a valid sequence of events.
- Picking capacity must be modeled.
- Driver and store capacity must be respected.
- Use the same input conditions when comparing strategies.
- Distinguish simulation estimates from real operational measurements.

## Completion criteria

The simulation runs for configurable periods, produces reproducible outputs, and passes tests for event sequencing and resource constraints.

---

# PHASE 8 – OPERATING COST AND FINANCIAL MODEL

## Objective

Estimate operating costs and compare the economic implications of each strategy.

This phase supports the technical research. It must not replace the GIS and optimization contribution.

## Cost categories

### A. Store fulfillment

- Picker wages.
- Packing labor.
- Order staging.
- Store-related operating overhead.

### B. Last-mile delivery

- Driver wages.
- Paid idle time.
- Fuel.
- Vehicle maintenance.
- Insurance.
- Vehicle depreciation or leasing.

### C. Other operating costs

- Dispatch technology.
- Administrative overhead.
- Customer support.
- Other justified operating expenses.

## Tasks

1. Build a configurable cost model.
2. Calculate driver labor cost.
3. Calculate picker labor cost.
4. Calculate fuel consumption and cost.
5. Calculate maintenance and vehicle costs.
6. Calculate total daily cost.
7. Calculate monthly cost under documented operating assumptions.
8. Calculate cost per completed order.
9. Calculate cost per mile.
10. Calculate contribution margin under explicit revenue assumptions.
11. Estimate break-even order volume.
12. Compare costs across the three strategies.

## Required metrics

- Total operating cost.
- Cost per received order.
- Cost per completed order.
- Driver labor cost.
- Picker labor cost.
- Fuel cost.
- Vehicle cost.
- Operating cost per mile.
- Revenue assumptions.
- Contribution per order.
- Break-even order volume.

## Required outputs

- `cost_breakdown.csv`
- `strategy_cost_comparison.csv`
- `break_even_analysis.csv`
- `financial_summary.html`

## Important limits

- Clearly distinguish sourced values from assumptions.
- Record the date and geographic context of wage and fuel benchmarks.
- Do not claim to know the actual internal cost structure of Walmart, Publix, Instacart, or other companies.
- A public delivery fee is not the same as internal fulfillment cost.
- Do not treat merchant commission as a delivery operating cost.
- Do not present an assumed revenue figure as actual revenue.

## Completion criteria

Every cost calculation is traceable to a source or documented assumption, and results can be recalculated by changing configuration values.

---

# PHASE 9 – STRATEGY COMPARISON

## Objective

Compare alternative operating models using consistent assumptions.

Compare:

1. Store-anchored drivers.
2. Zone-based pooled drivers.
3. Dynamic repositioning.
4. A retailer-operated reference scenario.
5. A third-party delivery reference scenario.

The last two are benchmark scenarios, not claims of access to actual company operating data.

## Tasks

1. Use identical demand scenarios.
2. Use identical geography.
3. Use comparable service targets.
4. Document differences in operating assumptions.
5. Compare delivery efficiency.
6. Compare driver utilization.
7. Compare store workload.
8. Compare operating cost.
9. Compare coverage.
10. Identify trade-offs.

## Required comparison metrics

- Average delivery time.
- 90th percentile delivery time.
- SLA attainment.
- Completed orders.
- Unserved orders.
- Driver utilization.
- Orders per driver-hour.
- Cost per completed order.
- Coverage percentage.
- Estimated break-even demand.

## Required outputs

- `final_strategy_comparison.csv`
- `strategy_comparison_charts.html`
- `strategy_comparison_report.md`

## Important limits

- Do not compare strategies using different demand inputs.
- Do not treat public fees as actual internal company costs.
- Do not fabricate benchmark data.
- Explain differences between simulated strategies and external reference scenarios.
- Clearly label unavailable or estimated benchmark metrics.

## Completion criteria

The comparison is reproducible, transparent, and supported by the same underlying experimental assumptions.

---

# PHASE 10 – SENSITIVITY ANALYSIS AND OPTIMIZATION EXPERIMENTS

## Objective

Determine which parameters have the greatest influence on operational feasibility.

## Parameters to vary

- Daily order volume.
- Hourly demand distribution.
- Number of stores.
- Number of drivers.
- Driver wages.
- Picker wages.
- Fuel prices.
- Picking capacity.
- Picking time.
- Travel-time thresholds.
- Traffic multiplier.
- Batch size.
- Driver repositioning frequency.
- Store capacity.

## Tasks

1. Define low, medium, and high parameter values.
2. Run repeated simulations.
3. Compare outcomes.
4. Calculate means and standard deviations.
5. Calculate confidence intervals where appropriate.
6. Identify the parameters with the greatest impact.
7. Estimate minimum viable demand under the modeled assumptions.
8. Identify operational bottlenecks.
9. Compare optimized and baseline results.
10. Record computational time and solver performance.

## Required outputs

- `sensitivity_results.csv`
- `optimization_results.csv`
- `sensitivity_charts.html`
- `experiment_summary.md`

## Important limits

- Do not draw conclusions from one simulation run.
- Do not imply statistical significance without appropriate analysis.
- Do not hide unfavorable results.
- Do not assume the optimized strategy always wins.
- Explain uncertainty and parameter assumptions.

## Completion criteria

The analysis identifies meaningful trade-offs and explains the conditions under which each strategy performs well or poorly.

---

# PHASE 11 – STREAMLIT DASHBOARD

## Objective

Develop an academic research dashboard to explore the outputs.

The dashboard is a visualization layer. It must not replace the underlying Python modules.

## Required sections

### 1. Study Area

- Study boundary.
- Store locations.
- Road network.
- Residential buildings.
- Census demographics.

### 2. Demand Analysis

- Household distribution.
- Synthetic demand.
- Hourly order arrivals.
- Low-, medium-, and high-demand scenarios.

### 3. Geographic Coverage

- Store service areas.
- Travel-time maps.
- Household-to-store assignments.
- Unserved households.
- Coverage comparisons.

### 4. Operational Simulation

- Driver availability.
- Driver utilization.
- Store workload.
- Delivery time.
- Completed and unserved orders.
- Strategy comparisons.

### 5. Financial Analysis

- Cost breakdown.
- Cost per order.
- Cost per mile.
- Break-even analysis.
- Sensitivity results.

### 6. Strategy Comparison

- Store-anchored.
- Zone-based pooled.
- Dynamic repositioning.
- Reference benchmark scenarios.

## Requirements

- Use existing project outputs.
- Add configurable filters and scenario selectors.
- Display units and assumptions.
- Show whether a value is observed, sourced, synthetic, derived, or assumed.
- Handle missing outputs gracefully.
- Keep the interface suitable for an academic presentation.

Do not build unnecessary user accounts, payment features, or consumer ordering functionality.

## Completion criteria

The dashboard runs locally and presents validated results without changing the underlying research calculations.

---

# PHASE 12 – TESTING, DOCUMENTATION, AND REPRODUCIBILITY

## Objective

Ensure that the complete project is technically sound and reproducible.

## Tasks

1. Review all Python modules.
2. Review data schemas.
3. Review coordinate reference systems.
4. Review spatial joins.
5. Review road-network calculations.
6. Review shortest-path calculations.
7. Review store assignments.
8. Review dispatch constraints.
9. Review simulation event logic.
10. Review financial formulas.
11. Run all unit tests.
12. Run an end-to-end pipeline test.
13. Check reproducibility.
14. Update documentation.
15. Document known limitations.

## Required documentation

- Project README.
- Installation instructions.
- Data dictionary.
- Data-source register.
- Assumptions document.
- Methodology document.
- Technical architecture.
- Algorithm descriptions.
- Testing report.
- Limitations document.
- Reproduction instructions.

## Completion criteria

Another student should be able to understand the methodology, install the dependencies, reproduce the experiment, and interpret the outputs.

---

# PHASE 13 – FINAL RESEARCH REPORT AND PRESENTATION

## Objective

Prepare the final non-thesis capstone deliverables.

## Research report structure

1. Abstract.
2. Introduction.
3. Problem statement.
4. Research objectives.
5. Research questions.
6. Background and literature review.
7. Study area.
8. Data sources.
9. Data preprocessing.
10. Synthetic household and demand generation.
11. GIS methodology.
12. Store assignment methodology.
13. Delivery optimization methodology.
14. Simulation methodology.
15. Cost model.
16. Experimental design.
17. Results.
18. Strategy comparison.
19. Sensitivity analysis.
20. Discussion.
21. Limitations.
22. Conclusion.
23. Future work.
24. References.
25. Appendices.

## Presentation requirements

Create a concise academic presentation containing:

- Research problem.
- Motivation.
- Research objectives.
- Study area map.
- Data sources.
- Technical architecture.
- GIS analysis.
- Optimization methodology.
- Simulation design.
- Key results.
- Strategy comparison.
- Cost analysis.
- Limitations.
- Conclusion.

Use actual project maps, charts, and results.

Do not create fictional results or illustrative charts that could be mistaken for actual experimental findings.

Clearly communicate the Computer Science contribution: spatial optimization, dispatch algorithms, routing, and simulation.

---

# 8. REQUIRED MATHEMATICAL AND TECHNICAL CONTRIBUTION

The project must have a clear Computer Science contribution beyond mapping and financial calculations.

Develop and document the following technical components.

## 8.1 Spatial store assignment

Calculate network travel times between stores and households.

Use these travel times to identify eligible stores and assign demand while considering capacity and service constraints.

## 8.2 Delivery-partner assignment

Develop a dispatch algorithm that assigns eligible orders to available delivery partners.

A candidate objective function is:

Minimize:

`Dispatch cost + delivery delay penalty + workload imbalance penalty`

The actual mathematical formulation must be documented, including:

- Decision variables.
- Objective function.
- Constraints.
- Input parameters.
- Output variables.
- Solver approach.

## 8.3 Route optimization

Calculate feasible delivery routes using the road network.

Consider:

- Travel time.
- Delivery deadlines.
- Driver capacity.
- Order compatibility.
- Return or repositioning requirements.

## 8.4 Dynamic repositioning

Develop a decision rule or optimization model that considers predicted demand and driver availability.

Evaluate whether repositioning produces measurable improvements after accounting for its travel and opportunity costs.

## 8.5 Discrete-event simulation

Model the interaction between orders, stores, pickers, drivers, and delivery routes over time.

Compare operational strategies under controlled experimental conditions.

## 8.6 Performance evaluation

Evaluate algorithms using:

- Runtime.
- Feasibility.
- Objective value.
- Service-level performance.
- Delivery efficiency.
- Driver utilization.
- Cost per completed order.

Do not claim that an algorithm is optimal merely because it produces a good result. Explain the solver's guarantees and limitations.

---

# 9. GLOBAL DATA AND RESEARCH INTEGRITY RULES

These rules apply to every phase.

## 9.1 Data classification

Every dataset or result must be classified as one of:

- Public source data.
- Derived data.
- Synthetic data.
- Assumed input.
- Estimated value.
- Simulated result.

## 9.2 Data provenance

Every external dataset must have a source record.

Every derived dataset must document the transformation applied.

Every synthetic dataset must document its generation process and random seed.

## 9.3 No fabricated results

Never:

- Invent store locations.
- Invent demographic values.
- Invent traffic measurements.
- Invent retailer operating costs.
- Invent research findings.
- Invent citations or publications.
- Claim that a simulation represents real-world performance.

If data cannot be obtained, report the limitation.

## 9.4 Coordinate systems

Use WGS84 (EPSG:4326) for latitude/longitude exchange and web mapping.

Use a suitable projected coordinate system for local distance and area calculations.

Verify the chosen projected CRS for the actual study area before performing measurements.

Record CRS information in outputs and documentation.

## 9.5 Reproducibility

- Fix random seeds.
- Store configuration values.
- Record package versions.
- Preserve experiment inputs.
- Save experiment outputs.
- Document how to rerun each experiment.

## 9.6 Performance

The project should run on a standard personal laptop.

Avoid unnecessary large-scale data processing.

Use the selected study area rather than downloading entire metropolitan or national datasets when they are not required.

Cache expensive external data retrievals.

Do not repeatedly download unchanged datasets.

---

# 10. PROJECT-WIDE ACCEPTANCE CRITERIA

The project is considered technically complete only when the following are satisfied.

| Area | Acceptance criteria |
|---|---|
| Geographic boundary | Defensible and documented |
| Store data | Validated and mapped |
| Road network | Connected and travel-time enabled |
| Demographics | Joined and documented |
| Buildings | Cleaned and classified |
| Households | Synthetic and reproducible |
| Orders | Configurable demand scenarios |
| Store assignment | Network-based and capacity-aware |
| Service areas | Network-based coverage |
| Driver model | Three strategies implemented |
| Dispatch | Feasible assignments and constraints |
| Routing | Network-based routes |
| Batching | Feasibility and performance evaluated |
| Simulation | Reproducible discrete-event model |
| Cost model | Traceable inputs and formulas |
| Comparison | Same conditions across strategies |
| Sensitivity | Repeated experiments and uncertainty |
| Dashboard | Displays validated results |
| Testing | Automated tests and end-to-end checks |
| Documentation | Complete and reproducible |
| Research integrity | No fabricated claims or results |

---

# 11. HOW TO EXECUTE THIS SPECIFICATION IN CURSOR

Follow these instructions.

## Step 1 – Save this specification

Save the complete document in the project root as:

`PROJECT_SPECIFICATION.md`

## Step 2 – Open Cursor Agent

Open the project folder in Cursor.

Use Agent mode so Cursor can inspect and create project files.

## Step 3 – Give Cursor this initial instruction

Paste the following prompt:

**INITIAL CURSOR PROMPT**

Read the entire `PROJECT_SPECIFICATION.md` file in the project root.

This document is the authoritative specification for the complete research project.

Do not begin implementing all phases.

First, analyze the specification and produce:

1. A summary of the project.
2. A proposed technical architecture.
3. A detailed dependency map between phases.
4. A proposed folder and module structure.
5. A list of required Python packages.
6. A list of external data sources.
7. A list of major technical risks.
8. A list of assumptions that require confirmation.
9. A phase-by-phase implementation checklist.
10. A recommended execution order.

Then implement **PHASE 0 ONLY**.

Do not start Phase 1 until Phase 0 has been completed, tested, and reviewed.

Follow all development constraints and research-integrity requirements in `PROJECT_SPECIFICATION.md`.

## Step 4 – Execute phases one at a time

After Cursor finishes a phase, review its response and execute the generated code.

Then give Cursor this prompt:

**PHASE COMPLETION REVIEW PROMPT**

Review the current implementation against the corresponding phase in `PROJECT_SPECIFICATION.md`.

Do not start the next phase yet.

Check:

1. Whether every required task was implemented.
2. Whether the expected output files were generated.
3. Whether the code executes successfully.
4. Whether the data is valid.
5. Whether the algorithms are correct.
6. Whether the implementation follows the project architecture.
7. Whether the tests pass.
8. Whether assumptions and limitations are documented.
9. Whether any requirements were skipped.
10. Whether the phase is genuinely ready for the next phase.

Fix identified issues, rerun relevant tests, and provide a completion report.

Do not mark the phase complete if important issues remain.

## Step 5 – Continue to the next phase

Once the phase passes review, use:

**NEXT PHASE PROMPT**

The previous phase has been reviewed and accepted.

Read `PROJECT_SPECIFICATION.md` again and implement the next incomplete phase only.

Inspect the existing code and reuse working modules.

Do not unnecessarily rewrite completed phases.

Follow the required outputs, constraints, testing requirements, and completion criteria.

Explain the implementation and provide execution commands.

At the end, provide the phase completion report.

Do not start any additional phase.

## Step 6 – Debugging prompt

Whenever Cursor generates code that fails, use:

**DEBUGGING PROMPT**

Investigate the error in the current project.

First identify the root cause.

Then:

1. Explain why the error occurs.
2. Identify the affected files.
3. Fix the issue without unnecessarily changing the architecture.
4. Preserve existing data and outputs.
5. Add or update tests.
6. Run the affected module again.
7. Confirm whether the issue is resolved.
8. Document any remaining limitations.

Do not use fake data or hardcoded outputs to hide an error.

## Step 7 – Algorithm explanation prompt

Use whenever Cursor implements a major algorithm:

**ALGORITHM EXPLANATION PROMPT**

Explain the algorithm implemented in this project.

Include:

1. The problem being solved.
2. Why the algorithm is needed.
3. Mathematical formulation.
4. Inputs and outputs.
5. Decision variables.
6. Objective function.
7. Constraints.
8. Step-by-step execution.
9. Computational complexity where applicable.
10. Assumptions.
11. Limitations.
12. Alternative algorithms.
13. Why the selected approach is appropriate.

Use the actual project code and configuration. Do not provide a generic explanation unrelated to the implementation.

---

# 12. FINAL INSTRUCTION TO CURSOR

This project is intended to demonstrate graduate-level Computer Science research through the integration of geospatial data processing, network optimization, algorithm development, and discrete-event simulation.

Prioritize technical correctness, reproducibility, explainability, and research integrity over building a large application.

The project should answer the research questions using measurable experimental results.

Do not optimize for visual appearance at the expense of correct calculations.

Do not add features outside the defined scope unless they are necessary and justified.

**Always work phase by phase. Generate complete modules, explain them, test them, and review them before proceeding.**

The final result must be a working, documented, reproducible research prototype that can be demonstrated and defended in an M.S. Computer Science capstone presentation.
