# Backtesting Plan — MSIL Supply Chain Intelligence System
# Created: 2026-05-23 | To be executed: Phase 3
# DO NOT MODIFY test cases after this date — locked to prevent calibration bias

## Purpose
Validate that the impact scoring engine produces directionally correct predictions
for known historical disruption events. Compare predicted impact to actual MSIL outcome.

## Test Cases (locked)

### BT-001: COVID-19 National Lockdown
- Event date: 2020-03-24 (Lockdown 1.0 announced)
- Event type: epidemic_health_domestic + government_policy_domestic
- Expected outcome: MSIL production drops ~97% in April 2020, recovery begins June 2020
- Ground truth source: BSE SEBI LODR filings (in processed/siam_msil_model_volumes.csv)
- Validation metric: Model should predict >70% production drop within 2-week lag

### BT-002: Global Semiconductor Shortage
- Event date: 2021-01-01 (shortage became acute in Q1 FY22)
- Event type: technology_shortage
- Expected outcome: MSIL lost ~200,000 units in FY22 vs planned; multiple model shutdowns
- Ground truth source: MSIL FY22 Annual Report + BSE filings
- Validation metric: Model should predict >10% annual production shortfall; multi-month duration

### BT-003: NBFC / IL&FS Credit Crisis
- Event date: 2018-09-21 (IL&FS default)
- Event type: financial_credit_shock
- Expected outcome: Passenger vehicle retail fell ~13% YoY in H2 FY19; MSIL volumes declined
- Ground truth source: FADA retail data (in processed/fada_msil_retail_monthly.csv)
- Validation metric: Model should predict negative demand impact within 1-3 months

### BT-004: Russia-Ukraine War — Commodity Spike
- Event date: 2022-02-24 (invasion begins)
- Event type: armed_conflict + commodity_price_shock
- Expected outcome: Nickel +250%, aluminium +40%, palladium +60% in March 2022; input cost pressure
- Ground truth source: MCX / World Bank Pink Sheet data (in processed/)
- Validation metric: Model should flag material cost increase >15% for at least 3 MSIL materials

### BT-005: Manesar Plant Labor Violence
- Event date: 2012-07-18
- Event type: company_specific_event + labor_disruption
- Expected outcome: Manesar plant shut ~1 month; MSIL lost ~30,000 units
- Ground truth source: MSIL Annual Report FY13 + news archives
- Note: GDELT data only goes to 2020, so event text must come from news search for this one
- Validation metric: Model should predict plant-level shutdown → production loss

## Scoring Rubric (for Phase 3)
- Direction correct (positive/negative impact): 1 point
- Magnitude in right order of magnitude (within 3x): 1 point
- Affected commodities/geographies correctly identified: 1 point
- Timing lag within 4 weeks of actual: 1 point
- Maximum score per test case: 4 points | Total: 20 points
- Minimum acceptable: 14/20 (70%) before Phase 4 begins
