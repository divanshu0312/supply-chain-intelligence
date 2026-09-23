# Scripts

Numbered scripts run in rough pipeline order. Files without a number (`scoring_engine.py`, `monte_carlo.py`, and so on) are thin importable wrappers around the numbered modules, because Python can't import a module whose name starts with a digit. `config.py` holds the shared paths.

## 1. Data collection (public sources)

| Script | Source |
|---|---|
| `02_worldbank_commodity.py`, `06_process_worldbank_pinksheet.py` | World Bank Pink Sheet commodity prices |
| `03_un_comtrade.py` | UN Comtrade: India import flows by HS code |
| `04_mcx_merge.py`, `05_mcx_selenium_download.py` | MCX commodity futures (Selenium) |
| `08_msil_annual_report_extract.py` | Annual report tables (pdfplumber) |
| `09_rbi_fx_download.py`, `13_jpy_inr_fx.py` | USD/INR and JPY/INR exchange rates |
| `10_ppac_fuel_prices.py` | PPAC retail fuel prices |
| `11_siam_msil_production.py`, `17_siam_all_oem.py` | Monthly production from BSE filings and SIAM |
| `12_fada_retail_data.py` | FADA monthly retail sales |
| `14_pgm_prices.py` | Palladium and platinum (FRED) |
| `15_freight_index.py` | Freight cost proxy (Baltic Dry Index) |
| `16_gdelt_historical.py`, `29_gdelt_daily.py` | GDELT global event feed, historical and daily |
| `18_rbi_repo_rate.py` | RBI repo rate |
| `44_update_public_data.py` | One-command refresh of all of the above |

## 2. Knowledge graph

| Script | Role |
|---|---|
| `19_supplier_enrichment.py` | Supplier attributes from public sources |
| `20_kg_nodes.py`, `21_kg_edges.py` | Build node and edge tables |
| `22_kg_build_graph.py` | Assemble the NetworkX graph (`.pkl` and `.graphml`) |

## 3. Scoring engine

| Script | Layer |
|---|---|
| `23_event_parser.py` | Free-text event → type, geography, severity, duration |
| `30_relevance_filter.py` | Is this event relevant to the auto supply chain? |
| `24_risk_propagation.py` | Graph walk: risk and exposure scores for materials, suppliers and plants |
| `25_monte_carlo.py` | 10,000-trial P10/P50/P90 impact ranges |
| `28_demand_impact.py` | Demand-side channel (policy, rates, fuel prices), including upside |
| `26_scoring_engine.py` | Orchestrates the layers into one result |
| `40_reasoning_engine.py` | Plain-English "why" behind every number |
| `37_narrative_engine.py` | Board narrative (Gemini, or a template fallback) |
| `38_board_pdf.py` | Board-ready PDF report |

## 4. Forecasting and monitoring

| Script | Role |
|---|---|
| `32_prophet_forecast.py` | 12-month commodity forecasts |
| `33_lstm_forecast.py` | 4-week LSTM forecasts |
| `34_price_shock_detector.py` | Flags commodities whose P90 forecast breaks a threshold |
| `35_risk_outlook.py` | 12-week forward risk outlook |
| `31_alert_engine.py` | Daily alerts from news plus the scoring engine |
| `36_gat_model.py` | Experimental graph attention network (not in the live path) |

## 5. Validation

| Script | Role |
|---|---|
| `27_backtesting.py` | Historical backtest (plan: `05_Knowledge_Graph/BACKTESTING_PLAN.md`) |
| `39_e2e_test.py` | End-to-end: event text in, PDF out |
| `41_system_health_check.py` | File, data-freshness and graph-integrity checks |
| `42_scenario_stress_test.py` | 204-scenario stress test with audits |
| `43_extended_validation.py` | 339-scenario logic and completeness validation |

## 6. App

`app.py` is the Streamlit dashboard. `live_data_manager.py` and `update_job_manager.py` handle the daily cache and background refresh.
