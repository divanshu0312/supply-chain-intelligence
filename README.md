![Supply Chain Intelligence](docs/banner.jpg)

# Supply Chain Intelligence
### An early warning system for Maruti Suzuki's supply chain, built entirely on public data

**Type any world event in plain English. In seconds, see which materials, suppliers, plants and car models it touches, how many rupees are at risk, and who should do what by when.**

A working proof of concept, built during my MBA summer internship (2026). Every company, supplier, plant and financial figure in it comes from publicly available sources, listed [below](#data-sources-and-disclaimer).

![Demo](docs/demo.gif)

> 2-minute walkthrough with voiceover: [`docs/demo.mp4`](docs/demo.mp4) · Sample board report: [`docs/sample_board_report.pdf`](docs/sample_board_report.pdf)

---

## The problem

Car makers, Maruti Suzuki included, usually react to supply disruptions after they land. A war in the Middle East, a truckers' strike, a palladium price spike or a GST change hits the plant floor weeks later, and by then the options are expensive: spot buys, premium freight, idle lines.

Three things make this hard:

- **Too much noise.** Thousands of global news events a day, and only a handful matter to a car plant.
- **Hidden chains.** The damage travels event → commodity → material → supplier → plant → car model → revenue. Nobody sees the whole chain at once.
- **The wrong audience for model output.** Plant heads and finance teams need "what do we do, and what is it worth?", not a probability distribution.

## What the system does

| Page | What it answers |
|---|---|
| **Daily Intelligence** | Pulls yesterday's and the last 7 days' global events (GDELT + news feeds), filters them for automotive relevance and ranks them by estimated ₹ impact. |
| **Event Impact Scorer** | Type any event. The system classifies it, walks it through the supply-chain knowledge graph, runs 10,000 Monte Carlo trials and returns a one-page decision brief: what happened, why it matters, where the exposure sits, ₹ and vehicles at risk, named suppliers to call, and an owner-by-deadline action plan. Exports a board-ready PDF. |
| **12-Week Risk Outlook** | Forward view of raw-material risk from commodity price forecasts, including falling prices worth locking in. |
| **Commodity Forecasts** | 12-month (Prophet) and 4-week (LSTM) price forecasts for 9 commodities: crude oil, natural gas, copper, aluminium, nickel, zinc, lead, rubber and iron ore. |
| **Daily Alerts** | Price-shock and event alerts crossing set thresholds. |
| **Validation Lab** | Health checks, stress tests and consistency tests, so a user can see how far to trust the output. |

### Walkthrough

| | |
|---|---|
| ![Daily intelligence](docs/screenshots/06_daily_intelligence.jpg) **1. Daily news, ranked.** Global events filtered for relevance and ranked by estimated ₹ impact. One click sends any headline to the scorer. | ![Gemini check](docs/screenshots/01_gemini_check.jpg) **2. Type any event, and Gemini checks it.** Here it corrects "labour strike" to "logistics disruption". One click applies the fix. |
| ![Decision brief](docs/screenshots/02_decision_brief.jpg) **3. Decision brief.** What happened, why it matters, how it travels, where the exposure is, ₹ impact, time window, owner. | ![Financial impact](docs/screenshots/03_financial_impact.jpg) **4. ₹, vehicles and EBITDA at risk** across 7 supply-chain dimensions. |
| ![Consequence ribbon](docs/screenshots/04_consequence_ribbon.jpg) **5. Where the impact concentrates:** event → material → supplier → plant → ₹. | ![Supplier actions](docs/screenshots/05_supplier_actions.jpg) **6. Named suppliers** with material link, risk, owner, deadline and the proof to ask for. |
| ![Propagation map](docs/screenshots/07_propagation_map.jpg) **7. Interactive propagation map** through the supply network. | ![Monte Carlo](docs/screenshots/08_monte_carlo.jpg) **8. 10,000-trial Monte Carlo** range, plus plant and material exposure. |
| ![Risk outlook](docs/screenshots/09_risk_outlook.jpg) **9. 12-week forward risk** from commodity forecasts. | ![Validation](docs/screenshots/10_validation_lab.jpg) **10. Validation Lab:** health checks, 204 stress scenarios, 339 extended checks. |

Every assessment exports as a board-ready PDF. See the 16-page [sample report](docs/sample_board_report.pdf) for the truckers' strike scenario above.

---

## How it works

```mermaid
flowchart LR
    A[Event text<br/>or live news feed] --> B[Event parser<br/>type · geography · severity · duration]
    B --> C[Relevance filter<br/>auto-relevant or not]
    C --> D[Knowledge graph walk<br/>189 nodes · 1,062 edges]
    D --> E[Exposure scores<br/>materials · suppliers · plants · models]
    E --> F[Monte Carlo<br/>10,000 trials]
    F --> G[Decision brief<br/>₹ at risk · actions · owners]
    G --> H[Dashboard + board PDF]
    I[Commodity prices · FX · freight · fuel] --> J[Prophet + LSTM forecasts]
    J --> E
    G -. optional .-> K[Gemini writes the<br/>plain-English narrative]
```

1. **Event parser.** Classifies free text into one of 19 event types (armed conflict, commodity price shock, logistics disruption, labour disruption, natural disaster, government policy, financial shock, and more), and extracts geography, severity and duration.
2. **Knowledge graph.** A directed graph (NetworkX) linking event types → commodities → materials → suppliers → plants → vehicle models. Edges carry properties such as dependency strength, substitutability, lag and a source-confidence grade. Built from annual reports, industry data and trade data.
3. **Risk propagation.** Walks the event through the graph and scores every material, supplier and plant it reaches (risk and exposure indices).
4. **Monte Carlo.** 10,000 trials sample severity, duration, commodity price moves, the chance of finding a substitute and partial supplier output. They give a best-to-worst range of vehicles, revenue and EBITDA at risk.
5. **Demand channel.** Some events hit demand, not supply (a GST cut, a repo-rate move, fuel prices). A separate module scores those, including upside opportunities.
6. **Reasoning and actions.** Turns the numbers into management answers: what, why, how, where, how much, by when, and who owns it. Every number is traced back to its path through the graph.
7. **Narrative.** If a Gemini API key is present, Gemini writes the board narrative from the computed results, which are passed to it as structured data. Without a key, a deterministic template writes it. All scoring runs locally either way.

---

## Validation

The system ships its own evidence, on the Validation Lab page and in `05_Knowledge_Graph/processed/reports/`:

| Test | Result |
|---|---|
| Historical backtest: 15 real events reverse-engineered (COVID lockdown, the chip shortage, IL&FS, Russia–Ukraine, the Manesar labour unrest, Red Sea attacks, repo and GST changes, and others) | 60 / 60 criteria passed (impact direction, minimum magnitude, the right materials and plants flagged) |
| Scenario stress test: geopolitical, commodity, logistics, policy, domestic, competitor, cyber, labour and boundary cases | 204 / 204 scenarios, 837 / 837 individual checks |
| False-alarm audit: 20 events unrelated to autos | 0 false alarms |
| Direction audit: 50 positive events (rate cuts, tax cuts, competitor exits) | 0 read as risks |
| Proportionality: higher severity, longer duration, peak season | ₹ impact rises in every case |
| Extended logic validation: manual plus live-news scenarios | 339 / 339 complete management answers |
| Repeatability: same input, same output | 24 scenarios re-run, 0 unstable |
| System health check: files, data freshness, graph integrity | 43 pass, 0 fail |

**What these tests do and don't prove.** They check that the logic is consistent: the direction is right, the size is plausible, and the right plants and materials get flagged. They do not measure forecast accuracy against real internal outcomes. The first 5 backtest cases and their pass criteria were locked before the engine was tuned, to avoid fitting to the answers (see [`BACKTESTING_PLAN.md`](05_Knowledge_Graph/BACKTESTING_PLAN.md)). The other 10 were added later, so treat those as in-sample. Real accuracy would need internal data (bill of materials, supplier master, inventory cover), which a public-data build can't use.

---

## Tech stack

| Layer | Tools |
|---|---|
| Core | Python, pandas, NumPy, SciPy |
| Graph | NetworkX (knowledge graph and propagation) |
| Simulation | Monte Carlo (NumPy) |
| Forecasting | Prophet (12-month), PyTorch LSTM (4-week) |
| Experimental | Graph Attention Network (PyTorch Geometric) that learns edge weights, trained on backtest events. Not used in the live scoring path. |
| AI | Google Gemini API: narrative writing and input validation, with a template fallback |
| App | Streamlit, Plotly, custom HTML/JS propagation map |
| Reporting | ReportLab (board PDF) |
| Data collection | requests, pdfplumber, Selenium (MCX), public APIs and RSS |

## Data sources and disclaimer

**Everything in this project comes from public sources.** No confidential, internal or non-public Maruti Suzuki data was used.

| What | Public source |
|---|---|
| Plants, capacity, financials, material-cost ratio, named subsidiaries and JVs (SMG, TDSG, and others) | Maruti Suzuki Integrated Annual Report 2023-24, with page references stored in the data files |
| Monthly production and model volumes | Maruti Suzuki monthly production filings on BSE; SIAM data |
| Retail sales | FADA monthly retail data |
| Supplier companies: names, locations, listing codes, product categories | The suppliers' own public disclosures and BSE listing data (Bosch, Motherson, Minda, Exide, Tata Steel, MRF and others) |
| Commodity prices | World Bank Pink Sheet, MCX, FRED |
| FX, rates, fuel, freight | FRED, Yahoo Finance, RBI, PPAC, Baltic Dry Index |
| Trade flows | UN Comtrade |
| Global events | GDELT and Google News RSS |

**How to read the supplier links.** Six entities are named directly in Maruti Suzuki's annual report. For the other supplier companies, the company facts are public, but their link *to Maruti Suzuki* is a public-data inference (industry knowledge, component category, location) rather than a disclosed contract. The dashboard and the PDF label these "public-data proxy". Tiers, substitutability, cost shares and buffer stocks are analyst estimates, documented in the code.

**What the numbers are.** ₹ and vehicle figures are model estimates for ranking and prioritising risk, not forecasts of actual results and not company figures.

**Affiliation.** This is an independent proof of concept. It is not an official Maruti Suzuki product, and it is not endorsed by Maruti Suzuki or any supplier named. Company names are used only to identify the public information they refer to. How each dataset was collected (URLs, parameters, schemas) is documented in [`METHODOLOGY.md`](METHODOLOGY.md).

---

## Run it

```bash
git clone https://github.com/divanshu0312/supply-chain-intelligence.git
cd supply-chain-intelligence
pip install -r requirements.txt
streamlit run 04_Scripts/scripts/app.py
```

The repo includes a data snapshot from 23 Sep 2026, so the dashboard opens with data straight away. Click **Update public data** to pull fresh events and prices.

**Optional:** copy `.env.template` to `.env` and add a free Google AI Studio key to turn on Gemini narratives. Retraining the forecasts or the GAT model needs `pip install -r requirements-advanced-ml.txt`.

## Repository layout

```
04_Scripts/scripts/     pipeline and dashboard (see the README in that folder)
05_Knowledge_Graph/
  seed/, schema/        event taxonomy, material-commodity links, node/edge schemas
  kg/                   knowledge graph (nodes, edges, .graphml, .pkl) + GAT weights
  raw_data/             public source files
  processed/            cleaned tables, forecasts, live cache, validation reports
docs/                   demo video, screenshots, sample board report
METHODOLOGY.md          data-collection methodology
```

## Limitations

- **Public data only.** Supplier-to-plant links, cost shares and buffer stocks are estimates from annual reports and industry sources, not Maruti Suzuki's internal bill of materials or supplier master. Plugging in internal data would be the step from proof of concept to production.
- **₹ figures are scenario estimates**, meant for ranking and prioritising, not for accounting.
- **The event classifier is rule-based,** with an optional LLM check. Unusual wording can be misclassified; the user can override the category.

---

**Author:** Divanshu Jha, MBA, SBM NMIMS Mumbai

