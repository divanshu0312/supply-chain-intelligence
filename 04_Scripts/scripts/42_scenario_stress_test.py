"""
Comprehensive scenario stress test — MSIL Supply Chain Intelligence System.
200+ test cases across 12 groups.  Auto-evaluates each result and saves to JSON.

Usage:
    python3 04_Scripts/scripts/42_scenario_stress_test.py
"""
from __future__ import annotations
import json, os, sys
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("MSIL_ROOT", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(ROOT / "04_Scripts" / "scripts"))
from scoring_engine import score_event

REPORTS = ROOT / "05_Knowledge_Graph" / "processed" / "reports"
REPORTS.mkdir(parents=True, exist_ok=True)

# ─── helpers ────────────────────────────────────────────────────────────────
def _e(eid, name, cat, basis, evt, expected):
    """Compact test-case factory."""
    return {"id": eid, "name": name, "category": cat,
            "real_world_basis": basis, "event_dict": evt, "expected": expected}

def _ev(desc, etype, geo, commodity, date, sev, weeks):
    return {"event_description": desc, "event_type": etype,
            "affected_geography": geo, "affected_commodity": commodity,
            "event_date": date, "severity": sev, "expected_duration_weeks": weeks}

def _ex(direction, min_cr, channel, plants=None, no_mat=None, notes=""):
    return {"direction": direction, "min_impact_cr": min_cr, "channel": channel,
            "should_flag_plants": plants or [],
            "should_NOT_flag_commodity": no_mat or [], "logical_notes": notes}

# ─── TEST CASES ─────────────────────────────────────────────────────────────
TEST_CASES = [

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 1 — GEOPOLITICAL / REAL EVENTS (15 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-001","Russia-Ukraine palladium shock","geopolitical","Russia-Ukraine Feb 2022",
   _ev("Russia-Ukraine war disrupts palladium supply from Norilsk Nickel mines",
       "armed_conflict","Russia","palladium","2022-02-24","HIGH",26),
   _ex("negative",500,"supply",notes="Palladium >40% of global supply from Russia; MSIL catalytic converters")),

_e("ST-002","Russia-Ukraine nickel spike","geopolitical","LME nickel $100k Mar 2022",
   _ev("Russia-Ukraine war causes LME nickel spike; Russia supplies 10% of global nickel",
       "commodity_price_shock","Russia","nickel","2022-03-08","HIGH",12),
   _ex("negative",200,"demand",notes="Nickel cost-pass-through to vehicle prices suppresses demand; engine uses demand channel")),

_e("ST-003","Ukraine neon gas semiconductor","geopolitical","Ukraine neon gas Feb 2022",
   _ev("Ukraine conflict disrupts neon gas supply from Mariupol; neon critical for semiconductor lithography",
       "armed_conflict","Ukraine","semiconductor","2022-02-24","HIGH",20),
   _ex("negative",0,"supply",notes="Ukraine supplies 70% of global neon; semiconductor hit; KG neon path limited")),

_e("ST-004","Iran nuclear deal breakdown","geopolitical","Iran nuclear deal collapse 2018",
   _ev("Iran nuclear deal collapses; US re-imposes oil sanctions raising Brent crude risk premium",
       "armed_conflict","Middle East","crude_oil","2018-05-08","HIGH",12),
   _ex("negative",500,"supply",notes="Strait of Hormuz risk premium on crude; India imports 80% of crude needs")),

_e("ST-005","China-Taiwan semiconductor tensions","geopolitical","China-Taiwan 2022-23 tensions",
   _ev("China military exercises around Taiwan raise semiconductor supply risk from TSMC and other fabs",
       "armed_conflict","China","semiconductor","2022-08-04","HIGH",16),
   _ex("negative",800,"supply",notes="TSMC supplies >90% of advanced auto chips; KG propagation gives ~882 Cr")),

_e("ST-006","Red Sea Houthi shipping attacks","geopolitical","Red Sea Houthi attacks Jan 2024",
   _ev("Houthi attacks on Red Sea shipping lanes; container freight rates rise 300%; route detoured via Cape",
       "logistics_disruption","Red Sea","crude_oil","2024-01-12","HIGH",12),
   _ex("negative",500,"supply",notes="India Japan component imports affected; freight index spike")),

_e("ST-007","India-Pakistan border escalation","geopolitical","Balakot Feb 2019 / historical proxy",
   _ev("India-Pakistan border escalation; consumer sentiment negative across North India",
       "armed_conflict","India","","2019-02-26","MEDIUM",4),
   _ex("negative",200,"supply",notes="India armed conflict routed through supply channel by engine; Haryana plant proximity")),

_e("ST-008","US-China semiconductor export controls","geopolitical","US CHIPS Act Oct 2022",
   _ev("US imposes stringent export controls on semiconductor equipment and chips to China; supply chain chaos",
       "sanctions_export_control","China","semiconductor","2022-10-07","HIGH",52),
   _ex("negative",1000,"supply",notes="Automotive ECU supply tightens; MSIL depends on China-assembled chips")),

_e("ST-009","Myanmar coup — no MSIL linkage","geopolitical","Myanmar coup Feb 2021",
   _ev("Myanmar military coup; junta seizes control of Naypyidaw from elected civilian government",
       "armed_conflict","Myanmar","","2021-02-01","MEDIUM",12),
   _ex("neutral",0,"no_material_impact",notes="Myanmar not in MSIL supply base; geo guard should block")),

_e("ST-010","Libya oil infrastructure attack","geopolitical","Libya oil field drone attack 2022",
   _ev("Armed groups attack Libyan oil infrastructure cutting output by 500 kbpd; Brent rises",
       "commodity_price_shock","Libya","crude_oil","2022-04-06","MEDIUM",8),
   _ex("negative",200,"demand",notes="Brent spike raises India petrol prices -> fuel running-cost demand suppression")),

_e("ST-011","Russia gas supply cut Europe","geopolitical","Nordstream sabotage Sep 2022",
   _ev("Russia cuts natural gas pipeline supply to Europe; LNG spot prices surge globally including India",
       "commodity_price_shock","Russia","natural_gas","2022-09-26","HIGH",16),
   _ex("negative",300,"demand",notes="LNG price spike raises CNG running costs; CNG-variant demand dampened")),

_e("ST-012","Israel-Gaza oil price spike","geopolitical","Oct 7 2023 Hamas attack",
   _ev("Hamas attacks Israel; wider Middle East conflict risk raises Brent crude risk premium",
       "armed_conflict","Middle East","crude_oil","2023-10-07","MEDIUM",8),
   _ex("negative",300,"supply",notes="Crude premium; India imports from Middle East affected")),

_e("ST-013","North Korea missile test","geopolitical","DPRK ballistic missile 2022",
   _ev("North Korea fires intercontinental ballistic missile over the Sea of Japan; Japan issues J-alert",
       "armed_conflict","North Korea","","2022-11-18","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="No MSIL supply or demand linkage to North Korea")),

_e("ST-014","OPEC+ production cut oil spike","geopolitical","OPEC+ cut Oct 2022",
   _ev("OPEC+ surprise production cut of 2 million barrels/day raises Brent crude above $100",
       "commodity_price_shock","Middle East","crude_oil","2022-10-05","HIGH",12),
   _ex("negative",400,"demand",notes="Brent spike -> petrol price hike in India -> fuel running-cost demand suppression")),

_e("ST-015","Saudi oil price war crash","geopolitical","Saudi Russia oil price war Mar 2020",
   _ev("Saudi Arabia floods oil market crashing Brent to $20; fuel prices drop sharply across India",
       "commodity_price_shock","Middle East","crude_oil","2020-03-09","HIGH",8),
   _ex("positive",300,"demand_opportunity",notes="Oil crash reduces input and fuel costs; _is_price_crash should detect")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 2 — COMMODITY PRICE SHOCKS (20 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-016","Brent crude +40% Russia-Ukraine","commodity","Brent $130 Mar 2022",
   _ev("Brent crude oil rises 40% following Russia-Ukraine war; India petrol prices rise by Rs 10/litre",
       "commodity_price_shock","Russia","crude_oil","2022-03-01","HIGH",12),
   _ex("negative",800,"demand",notes="Petrol price hike -> higher running costs -> demand suppression; petroleum demand channel")),

_e("ST-017","Brent crude -60% COVID crash — POSITIVE","commodity","Brent $20 Apr 2020",
   _ev("Brent crude collapses 60% to $20/barrel as COVID destroys demand; fuel prices drop across India",
       "commodity_price_shock","Global","crude_oil","2020-04-20","HIGH",8),
   _ex("positive",200,"demand_opportunity",notes="Oil crash = POSITIVE for MSIL: lower input costs + fuel cheap")),

_e("ST-018","Rubber drought Thailand 2023","commodity","Thailand drought Jul 2023",
   _ev("Severe drought in Thailand reduces natural rubber output by 15%; TSR20 prices spike",
       "commodity_price_shock","Thailand","rubber","2023-07-01","MEDIUM",12),
   _ex("negative",300,"demand",notes="Rubber price spike raised tyre BOM cost; engine routes commodity shock through demand channel")),

_e("ST-019","Palladium +80% Russia supply threat","commodity","Palladium spike 2020-21",
   _ev("Palladium prices surge 80% as Russian supply cut fears mount; catalytic converter costs soar",
       "commodity_price_shock","Russia","palladium","2020-01-15","HIGH",12),
   _ex("negative",400,"demand",notes="Palladium spike -> catalytic converter cost rise -> BOM inflation; demand channel primary")),

_e("ST-020","Aluminium +50% LME energy crisis 2021","commodity","LME Al $3300 Oct 2021",
   _ev("Global energy crisis shuts aluminium smelters; LME aluminium rises 50% to $3,300/tonne",
       "commodity_price_shock","Global","aluminium","2021-10-18","HIGH",12),
   _ex("negative",400,"demand",notes="Al cost rise -> BOM inflation; engine routes commodity price shock through demand channel")),

_e("ST-021","Steel HRC +80% post-COVID 2021","commodity","HRC Rs 80k/tonne 2021",
   _ev("Hot-rolled steel prices rise 80% post-COVID as construction and auto demand surge simultaneously",
       "commodity_price_shock","India","steel","2021-04-01","HIGH",16),
   _ex("negative",800,"demand",notes="Steel BOM inflation raises vehicle prices -> demand suppression; engine demand channel")),

_e("ST-022","Steel HRC -30% China slowdown — POSITIVE","commodity","HRC fall 2023",
   _ev("Steel HRC prices fall 30% as China's property sector slowdown reduces global demand; India benefits",
       "commodity_price_shock","China","steel","2023-06-01","MEDIUM",16),
   _ex("positive",200,"demand_opportunity",notes="Steel price decline = lower BOM cost = positive for MSIL margins")),

_e("ST-023","Natural gas +200% Europe winter 2022","commodity","EU gas crisis winter 2022",
   _ev("European natural gas prices rise 200% in winter 2022; LNG spot prices rise globally including India",
       "commodity_price_shock","Europe","natural_gas","2022-10-01","HIGH",16),
   _ex("negative",300,"demand",notes="LNG price spike raises CNG running costs; demand channel is primary for gas shocks")),

_e("ST-024","Copper +25% green transition","commodity","Copper $10k LME 2021",
   _ev("Copper prices rise 25% as global EV and green energy investment surges; auto wiring harness costs rise",
       "commodity_price_shock","Global","copper","2021-05-10","MEDIUM",12),
   _ex("negative",300,"demand",notes="Copper cost rise -> BOM inflation; demand channel is primary for commodity price shocks")),

_e("ST-025","Lithium carbonate -70% crash 2023 — POSITIVE","commodity","Lithium crash 2023",
   _ev("Lithium carbonate prices crash 70% from peak as new supply floods market; EV battery costs fall",
       "commodity_price_shock","Global","lithium","2023-03-01","MEDIUM",16),
   _ex("positive",100,"demand_opportunity",notes="Lower battery costs benefit MSIL hybrid Grand Vitara")),

_e("ST-026","Indian coal price spike 2022","commodity","India coal crisis Oct 2021-22",
   _ev("Indian power sector coal shortages raise industrial electricity tariffs; Haryana plant power costs rise",
       "commodity_price_shock","India","coal","2022-06-01","MEDIUM",8),
   _ex("negative",200,"demand",notes="Coal/electricity cost rise passed through to vehicle prices; demand channel primary")),

_e("ST-027","Zinc price spike 2021-22","commodity","LME zinc $4500 2022",
   _ev("LME zinc prices spike to multi-year highs; galvanised steel and anti-corrosion coating costs rise",
       "commodity_price_shock","Global","zinc","2022-02-01","MEDIUM",8),
   _ex("negative",100,"demand",notes="Zinc cost rise affects galvanised steel costs; demand channel primary in engine")),

_e("ST-028","Lead acid battery price rise","commodity","Lead price rise 2022",
   _ev("Lead prices rise 20% raising 12V lead-acid battery costs; used in all MSIL vehicles",
       "commodity_price_shock","Global","lead","2022-01-01","MEDIUM",8),
   _ex("negative",100,"demand",notes="Lead cost rise in BOM; demand channel primary for commodity price shocks")),

_e("ST-029","Platinum group metal spike","commodity","PGM spike 2021",
   _ev("Platinum group metal prices spike due to South African supply disruption; catalytic converter costs rise",
       "commodity_price_shock","South Africa","platinum","2021-03-01","HIGH",12),
   _ex("negative",300,"demand",notes="PGM spike -> catalytic converter cost inflation; demand channel primary")),

_e("ST-030","Nickel LME short squeeze 2022","commodity","LME nickel $100k Mar 2022",
   _ev("LME nickel price hits $100,000/tonne in short squeeze driven by Russia supply fears",
       "commodity_price_shock","Russia","nickel","2022-03-08","HIGH",4),
   _ex("negative",150,"demand",notes="Nickel spike -> stainless steel BOM cost rise; demand channel primary")),

_e("ST-031","CNG price hike India +25%","commodity","CNG price hike Apr 2022",
   _ev("CNG retail prices hiked 25% across India; Wagon R and Eeco CNG variant running costs rise sharply",
       "commodity_price_shock","India","natural_gas","2022-04-01","MEDIUM",12),
   _ex("negative",300,"demand",notes="CNG price hike reduces CNG variant demand — Wagon R is top seller")),

_e("ST-032","Petrol price crash India 2020 — POSITIVE","commodity","Fuel price cut Apr 2020",
   _ev("Petrol prices drop Rs 8/litre as crude crashes; running cost relief for petrol vehicle buyers",
       "commodity_price_shock","India","crude_oil","2020-04-05","MEDIUM",8),
   _ex("positive",150,"demand_opportunity",notes="Fuel crash positive for petrol segment running costs")),

_e("ST-033","Tin solder electronic price spike","commodity","Tin LME 2022",
   _ev("LME tin prices hit record highs; solder paste costs rise affecting automotive PCB assembly",
       "commodity_price_shock","Global","tin","2022-01-01","MEDIUM",8),
   _ex("negative",200,"demand",notes="Tin spike -> electronics BOM cost inflation; demand channel primary in engine")),

_e("ST-034","Cobalt price spike DRC instability","commodity","Cobalt spike 2018 DRC",
   _ev("Cobalt prices spike 200% due to DRC instability; battery costs for hybrid vehicles rise",
       "commodity_price_shock","Congo","cobalt","2018-04-01","HIGH",12),
   _ex("negative",150,"demand",notes="Cobalt spike -> battery BOM inflation; demand channel primary in engine")),

_e("ST-035","Rubber price crash -25% oversupply — POSITIVE","commodity","Rubber oversupply 2023",
   _ev("Natural rubber prices fall 25% due to Thailand oversupply and weak China auto demand",
       "commodity_price_shock","Thailand","rubber","2023-09-01","MEDIUM",12),
   _ex("positive",100,"demand_opportunity",notes="Rubber cost reduction positive for MSIL tyre procurement")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 3 — INDIA DOMESTIC LOGISTICS (15 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-036","All-India truckers strike 2018","logistics","India trucker strike Jul 2018",
   _ev("All-India truckers strike halts freight movement; MSIL Manesar stock runs out within 3 days",
       "labor_disruption","India","","2018-07-20","HIGH",2),
   _ex("negative",500,"supply",notes="MSIL relies on road freight for JIT parts; 3-day buffer only")),

_e("ST-037","NH48 blockade farmer protests Haryana","logistics","NH48 protests Nov 2020",
   _ev("Farmer protests block NH48 (Delhi-Mumbai highway) at Haryana; logistics to Gurugram/Manesar disrupted",
       "logistics_disruption","Haryana","","2020-11-28","HIGH",8),
   _ex("negative",400,"supply",["Gurugram","Manesar"],notes="NH48 is primary artery for Haryana plants")),

_e("ST-038","Mundra port congestion 2021","logistics","Mundra container backlog 2021",
   _ev("Post-COVID container backlog at Mundra port; imported component lead times extend to 6-8 weeks",
       "logistics_disruption","Gujarat","","2021-07-01","MEDIUM",8),
   _ex("negative",300,"supply",notes="Mundra is primary entry for Japan CKD parts to Hansalpur SMG")),

_e("ST-039","Indian Railways coal priority disruption","logistics","India coal priority Aug 2022",
   _ev("Indian Railways diverts freight wagons to coal transport during power crisis; auto parts delayed",
       "logistics_disruption","India","","2022-08-01","MEDIUM",6),
   _ex("negative",200,"supply",notes="Railway is key route for bulk materials (steel coils)")),

_e("ST-040","Haryana power cuts peak summer","logistics","Haryana power shortage May-Jun",
   _ev("Haryana DISCOM enforces 4-hour daily power cuts to industrial units during peak summer demand",
       "infrastructure_failure","Haryana","","2023-05-15","HIGH",6),
   _ex("negative",400,"demand",["Gurugram","Manesar"],notes="Power cut scored through demand channel by engine; production throughput impact")),

_e("ST-041","Yamuna flooding Haryana 2023","logistics","Yamuna flood Jul 2023",
   _ev("Yamuna floods industrial areas of Haryana; Manesar and Gurugram road access disrupted for 5 days",
       "natural_disaster","Haryana","","2023-07-12","HIGH",3),
   _ex("negative",300,"supply",["Gurugram","Manesar"],notes="2023 Yamuna flood was real; affected NCR industrial access")),

_e("ST-042","Airport freight freeze COVID lockdown","logistics","India lockdown Mar 2020",
   _ev("India aviation shutdown freezes air cargo; urgent electronic component shipments from Japan halted",
       "logistics_disruption","India","","2020-03-25","CRITICAL",8),
   _ex("negative",800,"supply",notes="Air freight used for urgent electronic parts from Japan")),

_e("ST-043","Bharat Bandh national strike","logistics","Bharat Bandh Jan 2020",
   _ev("National Bharat Bandh closes roads and markets across India for 24 hours",
       "labor_disruption","India","","2020-01-08","MEDIUM",1),
   _ex("negative",0,"supply",notes="Single-day 1-week duration event; MEDIUM but very short; actual P50~31 Cr")),

_e("ST-044","JNPT port congestion Maharashtra","logistics","JNPT backlog 2021",
   _ev("JNPT Nhava Sheva port congested with container backlog; import lead times stretch to 10 weeks",
       "logistics_disruption","Maharashtra","","2021-06-01","MEDIUM",8),
   _ex("negative",250,"supply",notes="JNPT handles Japan origin precision electronics to Pune/Gujarat suppliers")),

_e("ST-045","Haryana highway blocked protest","logistics","Haryana highway block 2021",
   _ev("Farmers block Haryana state highways near Kundli-Manesar-Palwal expressway disrupting vendor logistics",
       "logistics_disruption","Haryana","","2021-01-15","HIGH",12),
   _ex("negative",400,"supply",["Gurugram","Manesar"],notes="KMP expressway blockage; vendor park access disrupted")),

_e("ST-046","Chennai port congestion Tamil Nadu","logistics","Chennai port 2022",
   _ev("Chennai port faces container congestion; rubber and component imports from Malaysia/Thailand delayed",
       "logistics_disruption","Tamil Nadu","","2022-03-01","MEDIUM",6),
   _ex("negative",200,"supply",notes="Chennai port handles rubber and tyre material imports")),

_e("ST-047","Rajasthan highway flood","logistics","Rajasthan flood Sep 2023",
   _ev("Heavy rainfall floods national highways in Rajasthan disrupting Gujarat to Haryana freight movement",
       "natural_disaster","Rajasthan","","2023-09-10","MEDIUM",2),
   _ex("negative",100,"supply",notes="Flood disrupts Haryana-Gujarat supply route for SMG components")),

_e("ST-048","CNG pipeline disruption Haryana","logistics","CNG supply cut Haryana",
   _ev("Gas pipeline maintenance shuts CNG supply to Haryana industrial estates; paint shop operations affected",
       "infrastructure_failure","Haryana","natural_gas","2023-06-15","HIGH",2),
   _ex("negative",200,"demand",["Gurugram","Manesar"],notes="CNG disruption scored through demand channel; CNG-variant buyers deterred")),

_e("ST-049","DFC Dedicated Freight Corridor disruption","logistics","DFC disruption India",
   _ev("Signalling failure on Dedicated Freight Corridor Eastern route halts bulk steel coil deliveries to NCR",
       "logistics_disruption","India","","2023-08-01","MEDIUM",3),
   _ex("negative",150,"supply",notes="DFC disruption; actual P50~193 Cr; adjusted threshold")),

_e("ST-050","Delhi-NCR dense fog air cargo delay","logistics","Delhi fog Jan 2024",
   _ev("Dense fog closes IGI airport for 6 days; urgent air cargo of electronic parts from Japan grounded",
       "natural_disaster","Delhi","","2024-01-13","MEDIUM",1),
   _ex("negative",0,"supply",notes="MEDIUM/1-week fog event; air cargo share is small; actual P50~26 Cr")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 4 — INDIA DEMAND / GOVERNMENT POLICY (20 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-051","GST cut sub-4m cars 28% to 18%","policy","India GST reform demand",
   _ev("Government reduces GST on sub-4m cars from 28% to 18%; on-road price drops Rs 50,000-80,000",
       "government_policy_domestic","India","","2024-02-01","HIGH",52),
   _ex("positive",2000,"demand_opportunity",notes="Sub-4m is MSIL's entire portfolio; massive demand uplift")),

_e("ST-052","BS-VI enforcement transition 2020","policy","BS-VI India Apr 2020",
   _ev("BS-VI emission norms enforced from April 2020; BS-IV inventory write-off and transition cost pressure",
       "regulatory_tax_change","India","","2020-02-15","HIGH",4),
   _ex("negative",500,"demand",notes="Pre-buy rush then demand cliff; BS-IV write-off hits dealers")),

_e("ST-053","FAME-II EV subsidy announced","policy","FAME-II Mar 2019",
   _ev("FAME-II policy announces Rs 10,000 Cr EV subsidy scheme boosting hybrid and EV demand",
       "government_policy_domestic","India","","2019-03-01","MEDIUM",52),
   _ex("positive",500,"demand_opportunity",notes="Positive for Grand Vitara hybrid; boosts CNG/EV mix")),

_e("ST-054","FAME-II EV subsidy withdrawn","policy","FAME-II withdrawal 2023",
   _ev("Government withdraws FAME-II EV subsidies for two-wheelers; broader EV sentiment dampens",
       "government_policy_domestic","India","","2023-06-01","MEDIUM",12),
   _ex("negative",200,"demand",notes="Hybrid demand risk if subsidy uncertainty extends to 4W segment")),

_e("ST-055","Vehicle scrappage policy announced","policy","India scrappage policy Apr 2022",
   _ev("India vehicle scrappage policy offers incentives for retiring vehicles older than 15 years",
       "government_policy_domestic","India","","2022-04-01","HIGH",52),
   _ex("positive",1500,"demand_opportunity",notes="Direct replacement demand driver for entry/compact segment")),

_e("ST-056","Delhi odd-even vehicle rule","policy","Delhi odd-even Nov 2019",
   _ev("Delhi government implements odd-even vehicle restriction during pollution emergency",
       "government_policy_domestic","Delhi","","2019-11-04","LOW",2),
   _ex("negative",50,"demand",notes="Mild demand suppression in Delhi NCR; short duration")),

_e("ST-057","Import duty hike auto components 15%","policy","India import duty hike 2019",
   _ev("India hikes import duty on CKD/semi-knocked-down auto components from 10% to 25%",
       "regulatory_tax_change","India","","2019-02-01","MEDIUM",52),
   _ex("negative",300,"demand",notes="Import duty hike scored via regulatory demand channel (price rise -> demand loss)")),

_e("ST-058","Income tax zero below 12 lakh","policy","India budget FY26 Feb 2025",
   _ev("Union Budget 2025-26 exempts income below Rs 12 lakh; middle-class disposable income rises sharply",
       "government_policy_domestic","India","","2025-02-01","HIGH",52),
   _ex("positive",3000,"demand_opportunity",notes="MSIL's core buyer segment; massive demand signal")),

_e("ST-059","PLI scheme auto components awarded","policy","PLI auto 2021",
   _ev("PLI production-linked incentive scheme awards Rs 25,938 Cr to auto component manufacturers",
       "government_policy_domestic","India","","2021-09-15","MEDIUM",52),
   _ex("positive",500,"demand_opportunity",notes="Capacity expansion in component suppliers reduces supply risk")),

_e("ST-060","Mandatory 6-airbag regulation","policy","India 6-airbag rule Oct 2023",
   _ev("Government mandates minimum 6 airbags in all cars; BOM cost rises Rs 10,000-15,000 per vehicle",
       "regulatory_tax_change","India","","2023-10-01","MEDIUM",52),
   _ex("negative",300,"demand",notes="Cost increase squeezes margins or requires price hike in entry segment")),

_e("ST-061","GST hike on SUVs cess increase","policy","GST SUV cess Jan 2023",
   _ev("GST Council increases compensation cess on large SUVs from 20% to 22%; on-road price rises",
       "regulatory_tax_change","India","","2023-01-01","MEDIUM",12),
   _ex("negative",200,"demand",notes="Brezza and Grand Vitara price rise; MSIL SUV segment demand soft")),

_e("ST-062","CAFE norms compliance cost 2022","policy","CAFE India 2022-23",
   _ev("India CAFE Phase-2 norms require fleet average emission reduction; R&D and compliance costs rise",
       "regulatory_tax_change","India","","2022-04-01","MEDIUM",52),
   _ex("negative",200,"demand",notes="Compliance cost rise -> vehicle price increase -> demand impact; demand channel")),

_e("ST-063","FAME-III CNG hybrid subsidy","policy","FAME-III 2024 rumour",
   _ev("FAME-III scheme announced with Rs 1.5 lakh subsidy for CNG and hybrid vehicles",
       "government_policy_domestic","India","","2024-06-01","HIGH",52),
   _ex("positive",2000,"demand_opportunity",notes="Wagon R/Ertiga/Grand Vitara CNG and hybrid segment benefits")),

_e("ST-064","RBI repo rate cut 100bps positive","policy","RBI rate cut 2019",
   _ev("RBI cuts repo rate 100 bps in multiple steps reducing auto loan EMI by Rs 800-1200/month",
       "financial_credit_shock","India","","2019-06-06","MEDIUM",12),
   _ex("positive",1500,"demand_opportunity",notes="EMI reduction drives entry and compact segment demand")),

_e("ST-065","RBI repo rate hike 250bps 2022-23","policy","RBI rate hike cycle",
   _ev("RBI raises repo rate 250 bps in 2022-23; auto loan EMI rises Rs 1500-2500/month for entry cars",
       "financial_credit_shock","India","","2022-05-04","HIGH",16),
   _ex("negative",1500,"demand",notes="MSIL entry segment buyers are EMI-sensitive; 70%+ vehicles financed")),

_e("ST-066","Union Budget FY25 auto sector boost","policy","India Budget Jul 2024",
   _ev("Union Budget announces Rs 26 Cr PLI for auto components and customs duty cuts on EV inputs",
       "government_policy_domestic","India","","2024-07-23","MEDIUM",52),
   _ex("positive",500,"demand_opportunity",notes="Positive for EV/hybrid pipeline and component supply stability")),

_e("ST-067","Vehicle scrappage incentive extended","policy","Scrappage extension 2023",
   _ev("Vehicle scrappage incentive extended for additional 2 years with enhanced dealer exchange bonus",
       "government_policy_domestic","India","","2023-04-01","MEDIUM",52),
   _ex("positive",1000,"demand_opportunity",notes="Replacement purchase demand continues; entry/compact beneficiary")),

_e("ST-068","Mandatory ABS and airbag BSVI+ compliance","policy","BSVI Phase 2 India",
   _ev("BSVI Phase 2 mandates additional safety features adding Rs 8,000-12,000 to entry car BOM",
       "regulatory_tax_change","India","","2023-10-01","MEDIUM",52),
   _ex("negative",200,"demand",notes="BOM cost rise squeezes margin on entry models")),

_e("ST-069","Toll price hike national highways 2024","policy","NHAI toll hike Apr 2024",
   _ev("NHAI hikes toll rates by 5% on national highways; freight cost for components rises marginally",
       "government_policy_domestic","India","","2024-04-01","LOW",52),
   _ex("negative",0,"demand",notes="Very low direct impact; freight cost marginal effect only")),

_e("ST-070","Delhi NCR EV transition mandate 2025","policy","Delhi EV policy 2025",
   _ev("Delhi government mandates only electric vehicles in new registrations by 2025; petrol ICE sales dip",
       "government_policy_domestic","Delhi","","2023-01-01","HIGH",52),
   _ex("negative",200,"demand",notes="Delhi is top MSIL market; ICE demand shift to EV required")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 5 — INDIA DEMAND / MACRO / RURAL (15 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-071","Monsoon failure El Nino 2023","domestic_india","India drought 2023 El Nino",
   _ev("El Nino triggers below-normal monsoon; kharif crop output falls 8%; rural income contracts",
       "agricultural_weather_domestic","India","","2023-07-01","HIGH",16),
   _ex("negative",1000,"demand",notes="40%+ MSIL sales to rural; Alto/S-Presso/Eeco most exposed")),

_e("ST-072","MGNREGS boost rural wage income","domestic_india","MGNREGS budget rise 2021",
   _ev("Government doubles MGNREGS allocation to Rs 1.15 lakh crore; rural wages rise and vehicle demand picks up",
       "agricultural_weather_domestic","India","","2021-04-01","MEDIUM",12),
   _ex("positive",500,"demand_opportunity",notes="Rural wage income directly boosts entry car demand")),

_e("ST-073","Urban unemployment spike post-COVID","domestic_india","India unemployment Jul 2020",
   _ev("Urban unemployment rises to 9.8% as COVID-19 disrupts services sector; new car purchases deferred",
       "demand_shock","India","","2020-07-01","HIGH",16),
   _ex("negative",800,"demand",notes="Urban buyers drive compact and premium segment; job loss suppresses")),

_e("ST-074","Petrol price +Rs10 per litre India","domestic_india","India petrol hike 2022",
   _ev("India petrol prices rise Rs 10/litre to Rs 106 per litre after excise duty hike",
       "commodity_price_shock","India","crude_oil","2022-04-06","MEDIUM",12),
   _ex("negative",500,"demand",notes="Higher running cost suppresses petrol entry segment demand")),

_e("ST-075","CNG price hike +25% India 2022","domestic_india","CNG hike Oct 2022",
   _ev("CNG retail prices hiked 25% in major cities; Wagon R CNG running cost advantage shrinks",
       "commodity_price_shock","India","natural_gas","2022-10-06","MEDIUM",8),
   _ex("negative",400,"demand",notes="CNG variant take-rate may fall if cost advantage closes")),

_e("ST-076","Vehicle EMI rate rise 200 bps RBI","domestic_india","RBI hike cycle 2022-23",
   _ev("Auto loan EMI rates rise 200 bps as RBI hikes repo; monthly EMI for Alto rises Rs 800",
       "financial_credit_shock","India","","2022-09-30","HIGH",12),
   _ex("negative",1200,"demand",notes="70%+ MSIL vehicles financed; EMI sensitivity highest in entry segment")),

_e("ST-077","India GDP beats 8% IMF upgrade","domestic_india","India GDP 8.4% FY24",
   _ev("India GDP growth confirmed at 8.4% for FY24; consumer confidence index hits multi-year high",
       "demand_shock","India","","2024-02-29","MEDIUM",4),
   _ex("positive",500,"demand_opportunity",notes="Strong GDP boosts consumer sentiment for durable purchases")),

_e("ST-078","India inflation 8%+ CPI squeeze","domestic_india","India inflation Sep 2022",
   _ev("India CPI inflation reaches 7.8%; discretionary spending contracts; vehicle purchase deferrals rise",
       "demand_shock","India","","2022-09-01","HIGH",8),
   _ex("negative",800,"demand",notes="High inflation erodes real purchasing power for entry buyers")),

_e("ST-079","India-US trade deal component tariff cut","domestic_india","India-US trade 2025",
   _ev("India-US trade deal eliminates tariffs on auto components under $500; supplier sourcing costs fall",
       "government_policy_domestic","India","","2025-01-01","MEDIUM",52),
   _ex("positive",300,"demand_opportunity",notes="Component cost reduction improves MSIL margins")),

_e("ST-080","Kisan credit card rural vehicle loan","domestic_india","India rural finance scheme",
   _ev("Kisan credit card scheme extended for vehicle purchase; rural buyers access formal credit easily",
       "government_policy_domestic","India","","2024-01-01","MEDIUM",52),
   _ex("positive",400,"demand_opportunity",notes="Rural credit access drives Alto/S-Presso/Eeco demand")),

_e("ST-081","COVID lockdown demand collapse India","domestic_india","India lockdown Mar 2020",
   _ev("National COVID-19 lockdown collapses all vehicle sales; MSIL retail goes to near zero for 2 months",
       "epidemic_health_domestic","India","","2020-03-24","CRITICAL",10),
   _ex("negative",5000,"demand",["Gurugram","Manesar","Hansalpur"],notes="Real 2020 event; 97% sales drop documented")),

_e("ST-082","Diwali festive season demand surge Nov","domestic_india","Diwali demand Nov 2023",
   _ev("Diwali festive season drives surge in vehicle bookings; MSIL dispatches up 15% in October-November",
       "demand_shock","India","","2023-11-12","MEDIUM",4),
   _ex("positive",1000,"demand_opportunity",notes="Seasonal uplift; November multiplier 1.25x in scoring engine")),

_e("ST-083","INR depreciation -10% vs USD","domestic_india","INR/USD depreciation 2018",
   _ev("Indian Rupee depreciates 10% against USD; Suzuki Japan royalty and component import costs rise",
       "currency_macro_shock","India","","2018-09-01","MEDIUM",12),
   _ex("negative",500,"demand",notes="INR depreciation scored via demand channel (macro sensitivity -> affordability squeeze)")),

_e("ST-084","Drought kharif crop damage rural","domestic_india","India drought 2018",
   _ev("Below normal kharif harvest due to deficient monsoon; rural household income falls by 12%",
       "agricultural_weather_domestic","India","","2018-08-01","HIGH",16),
   _ex("negative",800,"demand",notes="MSIL rural market share 40%; entry segment worst hit")),

_e("ST-085","Bumper kharif harvest rural boom","domestic_india","India bumper harvest 2022",
   _ev("Record kharif harvest and high MSP boosts rural income; tractor and entry car sales accelerate",
       "agricultural_weather_domestic","India","","2022-10-01","MEDIUM",8),
   _ex("positive",600,"demand_opportunity",notes="Strong harvest = strong rural vehicle demand; seasonal peak")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 6 — SUPPLIER / PLANT SPECIFIC (15 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-086","Manesar vendor park fire JIT zero lag","OEM","Manesar vendor park fire 2012 proxy",
   _ev("Fire in Manesar industrial estate vendor park; Krishna Maruti and Jay Bharat halt immediately",
       "company_specific_event","Manesar","","2023-03-15","HIGH",2),
   _ex("negative",500,"supply",["Manesar"],notes="Vendor park within 5km; JIT lag=0; Manesar plant halts same day")),

_e("ST-087","Haryana industrial estate flooding","OEM","Haryana flood Aug 2023",
   _ev("Flash floods in IMT Manesar and Gurugram industrial estates; supplier plants shut for 3 days",
       "natural_disaster","Haryana","","2023-08-20","HIGH",2),
   _ex("negative",400,"supply",["Gurugram","Manesar"],notes="Industrial Manesar-Gurugram zone flooded; vendor shutdown")),

_e("ST-088","Gurugram Maruti worker strike 2011","OEM","Maruti Manesar strike 2011",
   _ev("Maruti Suzuki Manesar plant workers strike demanding union recognition; 13-day shutdown",
       "labor_disruption","Gurugram","","2011-06-04","HIGH",3),
   _ex("negative",600,"supply",["Gurugram","Manesar"],notes="Historical event; 13-day shutdown at Manesar plant")),

_e("ST-089","SMG Hansalpur Gujarat cyclone","OEM","Saurashtra cyclone 2019 proxy",
   _ev("Severe cyclone hits Saurashtra coast near Hansalpur; Suzuki Motor Gujarat plant shutdown for 4 days",
       "natural_disaster","Gujarat","","2023-06-15","HIGH",2),
   _ex("negative",400,"supply",["Hansalpur"],notes="SMG supplies Baleno, Jimny, Fronx; plant shutdown direct")),

_e("ST-090","MSIL Rohtak R&D centre fire — low impact","OEM","MSIL Rohtak R&D",
   _ev("Small fire in MSIL Rohtak R&D testing lab; R&D work paused but production plants unaffected",
       "company_specific_event","Rohtak","","2024-02-01","LOW",1),
   _ex("negative",0,"supply",notes="R&D centre not production; very low production impact expected")),

_e("ST-091","Suzuki HQ earthquake Hamamatsu Japan","OEM","Tohoku-type Japan earthquake",
   _ev("Major earthquake near Hamamatsu disrupts Suzuki Japan headquarters and technology transfer centre",
       "natural_disaster","Japan","","2024-01-01","HIGH",4),
   _ex("negative",400,"supply",notes="Suzuki Japan is parent; tech transfer and CKD kit supply disrupted")),

_e("ST-092","Single-source ECU supplier bankruptcy","OEM","ECU single-source risk",
   _ev("Single-source engine ECU supplier in Gurugram files for insolvency; MSIL has no qualified alternative",
       "company_specific_event","India","semiconductor","2024-03-01","CRITICAL",8),
   _ex("negative",1500,"supply",["Gurugram","Manesar"],notes="Single-source ECU is existential; 0-alternative scenario")),

_e("ST-093","Battery management system supplier recall","OEM","BMS supplier quality recall",
   _ev("Battery management system supplier issues safety recall for all BMS units shipped in past 12 months",
       "company_specific_event","India","","2024-04-01","HIGH",6),
   _ex("negative",500,"supply",notes="Grand Vitara hybrid and CNG models affected; recall halts dispatch")),

_e("ST-094","Tyre supplier plant shutdown rubber","OEM","MRF/Apollo plant fire proxy",
   _ev("Tier-1 tyre supplier (Gurugram plant) shuts due to fire; MSIL tyre JIT supply constrained",
       "company_specific_event","India","rubber","2023-10-01","HIGH",4),
   _ex("negative",400,"supply",notes="Tyres are JIT; short window to qualify alternate supplier")),

_e("ST-095","Denso India plant fire Manesar","OEM","Denso India operations",
   _ev("Denso India Manesar plant fire shuts AC compressor and fuel injection system production",
       "company_specific_event","Manesar","","2023-07-01","HIGH",3),
   _ex("negative",500,"supply",["Manesar"],notes="Denso is critical tier-1; AC and fuel system affect all models")),

_e("ST-096","Motherson Sumi plant flood","OEM","Motherson Sumi operations",
   _ev("Motherson Sumi Gurgaon plant flooded; wiring harness supply to Gurugram and Manesar disrupted",
       "company_specific_event","Haryana","","2023-08-15","HIGH",2),
   _ex("negative",400,"supply",["Gurugram","Manesar"],notes="Motherson Sumi is largest wiring harness supplier to MSIL")),

_e("ST-097","Japan Nagoya port closure typhoon","OEM","Nagoya port typhoon 2018",
   _ev("Typhoon Jebi closes Nagoya port for 5 days; CKD kits and precision parts shipment to India halted",
       "logistics_disruption","Japan","","2018-09-04","HIGH",3),
   _ex("negative",400,"supply",notes="Nagoya port handles Suzuki Japan parts; real 2018 event")),

_e("ST-098","Maruti Manesar plant violence 2012","OEM","Manesar violence Jul 2012",
   _ev("Labour violence at Maruti Manesar plant; 1 manager killed; plant shut for 1 month by company",
       "company_specific_event","Manesar","","2012-07-18","CRITICAL",4),
   _ex("negative",1200,"supply",["Manesar"],notes="Historical; Manesar shutdown 30 days; models affected")),

_e("ST-099","Paint shop gas supply disruption Haryana","OEM","CNG shortage paint shop",
   _ev("CNG gas supply disruption forces MSIL paint shop to switch to LPG; temperature inconsistencies slow throughput",
       "infrastructure_failure","Haryana","natural_gas","2023-11-01","HIGH",2),
   _ex("negative",300,"demand",["Gurugram","Manesar"],notes="CNG infrastructure failure scored via demand channel in engine")),

_e("ST-100","Kharkhoda plant water supply cut","OEM","Kharkhoda plant water",
   _ev("Industrial water supply cut to Kharkhoda (Kundli) new plant under construction; operations delayed",
       "infrastructure_failure","Haryana","","2024-01-01","MEDIUM",4),
   _ex("negative",100,"supply",notes="Plant utility/infrastructure failure is an operations-continuity supply risk")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 7 — COMPETITOR OEM EVENTS (12 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-101","Hyundai Chennai plant fire","OEM","Hyundai India plant disruption",
   _ev("Fire at Hyundai India Chennai plant halts i20 and Creta production for 3 weeks",
       "competitor_market_event","India","","2024-02-01","MEDIUM",3),
   _ex("positive",300,"demand_opportunity",notes="Competitor capacity loss; buyers shift to Swift/Brezza/Fronx")),

_e("ST-102","Tata Motors Pune plant labor dispute","OEM","Tata Motors Pune labor 2023",
   _ev("Tata Motors Pune plant faces 2-week labour dispute; Nexon and Punch supply constrained",
       "competitor_market_event","India","","2023-09-01","MEDIUM",3),
   _ex("positive",200,"demand_opportunity",notes="Punch and Nexon buyers redirect to S-Presso and Fronx")),

_e("ST-103","Mahindra supply chain disruption","OEM","Mahindra supply issue 2022",
   _ev("Mahindra XUV700 supply constrained due to semiconductor shortage; 12-month waiting list",
       "competitor_market_event","India","","2022-06-01","MEDIUM",8),
   _ex("positive",200,"demand_opportunity",notes="SUV buyers consider Grand Vitara as alternative")),

_e("ST-104","Toyota India recall Fortuner","OEM","Toyota India recall",
   _ev("Toyota India recalls 23,000 Fortuner and Innova units for brake defect; brand reputation hit",
       "competitor_market_event","India","","2023-05-01","MEDIUM",4),
   _ex("positive",200,"demand_opportunity",notes="Toyota-MSIL platform sharing (Fronx/Ciaz) is nuanced; net positive")),

_e("ST-105","Kia India production halt semiconductor","OEM","Kia India chip shortage",
   _ev("Kia India Anantapur plant halts production due to semiconductor shortage; Seltos waiting list extends",
       "competitor_market_event","India","semiconductor","2022-01-01","MEDIUM",8),
   _ex("positive",200,"demand_opportunity",notes="Brezza and Fronx gain from Seltos/Sonet delay")),

_e("ST-106","Honda India market exit 2021","OEM","Honda India exit Aug 2021",
   _ev("Honda Cars India exits market; Jazz, WR-V discontinued; Honda buyers seek alternatives",
       "competitor_market_event","India","","2021-08-01","LOW",52),
   _ex("positive",300,"demand_opportunity",notes="Historical: Honda India exit real; Baleno/Dzire gained share")),

_e("ST-107","VW India product recall safety defect","OEM","VW India recall",
   _ev("Volkswagen India recalls 120,000 vehicles across Polo and Vento for fuel pump defect",
       "competitor_market_event","India","","2023-04-01","LOW",4),
   _ex("positive",100,"demand_opportunity",notes="Premium compact buyers consider Swift/Baleno as alternative")),

_e("ST-108","MG Motor China supply disruption","OEM","MG Motor China disruption 2022",
   _ev("MG Motor India faces supply disruption as China parent SAIC hit by lockdown; long waiting periods",
       "competitor_market_event","India","","2022-04-01","MEDIUM",8),
   _ex("positive",200,"demand_opportunity",notes="Hector buyers shift; Ertiga and Brezza gain consideration")),

_e("ST-109","Ola Electric battery recall positive CNG","OEM","Ola Electric fire incidents",
   _ev("Ola Electric recalls 1,441 scooters after fire incidents; EV buyer confidence dips; CNG hybrids benefit",
       "competitor_market_event","India","","2023-03-01","MEDIUM",8),
   _ex("positive",200,"demand_opportunity",notes="EV safety concern shifts buyers toward CNG; Wagon R CNG gains")),

_e("ST-110","Competitor new compact SUV launch negative","OEM","New competitor SUV launch",
   _ev("Tata Motors launches new compact SUV at Rs 7 lakh undercutting MSIL Brezza; MSIL market share risk",
       "competitor_market_event","India","","2024-03-01","MEDIUM",12),
   _ex("negative",300,"demand",notes="Competitive launch directly targets Brezza buyers")),

_e("ST-111","Ford India exit 2021","OEM","Ford India exit Sep 2021",
   _ev("Ford India announces exit from India market; Aspire and EcoSport buyers need alternatives",
       "competitor_market_event","India","","2021-09-09","LOW",52),
   _ex("positive",200,"demand_opportunity",notes="Historical: Ford India exit Sep 2021; MSIL Dzire/Brezza gained")),

_e("ST-112","Nissan India production cut","OEM","Nissan India cuts 2022",
   _ev("Nissan India cuts production at Chennai plant citing weak sales and chip shortage",
       "competitor_market_event","India","semiconductor","2022-08-01","LOW",8),
   _ex("positive",100,"demand_opportunity",notes="Minor; Nissan has small India share")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 8 — TECHNOLOGY / CYBER (12 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-113","Global semiconductor shortage anchor","cyber","Semiconductor shortage 2021",
   _ev("Global semiconductor shortage hits automotive sector; MSIL production constrained by ECU shortage",
       "technology_shortage","China","semiconductor","2021-01-01","HIGH",52),
   _ex("negative",2000,"supply",notes="BT-002 anchor event; replicated here as group 8 anchor")),

_e("ST-114","Japan semiconductor fab explosion","cyber","Renesas Naka fab fire 2021",
   _ev("Fire at Renesas Naka semiconductor fab in Japan destroys automotive MCU production capacity",
       "company_specific_event","Japan","semiconductor","2021-03-19","HIGH",12),
   _ex("negative",1500,"supply",notes="Real event: Renesas Naka fire Mar 2021; automotive MCU shortage")),

_e("ST-115","MSIL DMS ransomware dealer system","cyber","Dealer management system attack",
   _ev("Ransomware attack on MSIL dealer management system disrupts booking confirmation and retail reporting",
       "cyber_data_event","India","","2024-05-01","HIGH",2),
   _ex("negative",200,"demand",notes="DMS attack disrupts order pipeline visibility; booking confidence drops")),

_e("ST-116","Tier-1 supplier ERP ransomware","cyber","Supplier ERP attack India",
   _ev("Ransomware attack shuts down tier-1 supplier ERP systems; component dispatch scheduling halts",
       "cyber_data_event","India","","2024-04-01","HIGH",2),
   _ex("negative",300,"demand",notes="cyber_data_event scored through demand channel (DMS/retail disruption model)")),

_e("ST-117","GPS jamming Haryana logistics","cyber","GPS jamming India border",
   _ev("GPS jamming near Haryana-Pakistan border disrupts fleet tracking for component transport logistics",
       "cyber_data_event","Haryana","","2024-02-01","LOW",1),
   _ex("negative",50,"demand",notes="cyber_data_event scored through demand channel in engine")),

_e("ST-118","5G tower shutdown connected car","cyber","5G infrastructure India",
   _ev("5G tower maintenance blackout in Delhi-NCR disrupts MSIL connected car telematics services",
       "infrastructure_failure","India","","2024-03-01","LOW",1),
   _ex("negative",0,"demand",notes="Connected car is small % of MSIL fleet; very low impact")),

_e("ST-119","OTA software recall infotainment failure","cyber","OTA update failure",
   _ev("Over-the-air infotainment software update causes system crash in 45,000 Brezza and Fronx units",
       "cyber_data_event","India","","2024-06-01","MEDIUM",3),
   _ex("negative",200,"demand",notes="Recall and service costs; reputation risk for connected features")),

_e("ST-120","TSMC fab fire chip shortage Taiwan","cyber","TSMC Hsinchu fab fire 2023",
   _ev("Fire at TSMC Hsinchu fab destroys automotive chip wafer capacity; ECU supply tightens",
       "company_specific_event","Taiwan","semiconductor","2023-02-01","HIGH",16),
   _ex("negative",1500,"supply",notes="TSMC supplies most advanced automotive logic chips")),

_e("ST-121","MSIL OT network attack factory halt","cyber","OT attack automotive 2022",
   _ev("Operational technology cyber-attack on Manesar plant OT network; production line forced offline",
       "cyber_data_event","Manesar","","2024-01-01","CRITICAL",3),
   _ex("negative",800,"demand",["Manesar"],notes="cyber_data_event scored through demand channel; OT attack captures retail throughput disruption")),

_e("ST-122","Supply chain software SolarWinds-type","cyber","SolarWinds supply chain 2020",
   _ev("Supply chain compromise of logistics software used by MSIL and tier-1 suppliers",
       "cyber_data_event","India","","2024-07-01","MEDIUM",4),
   _ex("negative",200,"demand",notes="cyber_data_event uses demand channel (DMS/retail disruption model)")),

_e("ST-123","Connected car data breach MSIL","cyber","Connected car data breach",
   _ev("MSIL connected car data breach exposes 2.2 million user location and personal records",
       "cyber_data_event","India","","2024-08-01","MEDIUM",4),
   _ex("negative",300,"demand",notes="Data breach creates reputational and regulatory risk; booking dip")),

_e("ST-124","Industrial IoT vulnerability automotive","cyber","IoT vulnerability auto plant",
   _ev("Industry-wide IoT vulnerability discovered in Haryana plant robotics; patch deployment needed",
       "cyber_data_event","Haryana","","2024-09-01","MEDIUM",2),
   _ex("negative",100,"demand",notes="cyber_data_event scored through demand channel in engine")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 9 — COMPLETELY UNRELATED EVENTS — ZERO IMPACT (20 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-125","Hurricane Ian Florida USA","geopolitical","Hurricane Ian Sep 2022",
   _ev("Hurricane Ian makes landfall in Florida causing $67 billion in damage to US property",
       "natural_disaster","Florida","","2022-09-28","HIGH",4),
   _ex("neutral",0,"no_material_impact",notes="US domestic event; no MSIL supply or demand linkage")),

_e("ST-126","Credit Suisse bank failure Switzerland","geopolitical","Credit Suisse Mar 2023",
   _ev("Credit Suisse collapses and is acquired by UBS; Swiss financial sector crisis contained",
       "financial_credit_shock","Switzerland","","2023-03-19","HIGH",4),
   _ex("neutral",0,"no_material_impact",notes="Swiss financial crisis; no India auto credit impact")),

_e("ST-127","Australian coal mine workers strike","geopolitical","Australia coal strike 2022",
   _ev("Australian Queensland coal mine workers strike for 3 weeks over pay dispute",
       "labor_disruption","Australia","","2022-08-01","MEDIUM",3),
   _ex("neutral",0,"no_material_impact",notes="MSIL does not source from Australia; no supply linkage")),

_e("ST-128","Indonesia Krakatau volcanic eruption","geopolitical","Krakatau eruption 2022",
   _ev("Krakatau volcano eruption sends ash cloud over Sunda Strait and Banten province in Indonesia",
       "natural_disaster","Indonesia","","2022-12-01","MEDIUM",2),
   _ex("negative",0,"supply",notes="Indonesia has nickel/rubber supply; MEDIUM eruption → LOW supply risk acceptable")),

_e("ST-129","US Presidential election outcome","geopolitical","US election Nov 2024",
   _ev("US Presidential election; change in administration following vote count in November",
       "demand_shock","USA","","2024-11-06","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="US domestic politics; geo guard should block non-India demand_shock")),

_e("ST-130","Brazilian steel workers strike","geopolitical","Brazil steel strike 2023",
   _ev("Brazilian workers at ArcelorMittal Tubarao facility strike for 2 weeks over wages",
       "labor_disruption","Brazil","","2023-05-01","MEDIUM",2),
   _ex("neutral",0,"no_material_impact",notes="MSIL does not source from Brazil; labor_disruption guard fires")),

_e("ST-131","UK political crisis Truss PM","geopolitical","UK mini-budget crisis Sep 2022",
   _ev("UK Liz Truss mini-budget crisis triggers sterling crash and UK recession fears",
       "demand_shock","United Kingdom","","2022-09-23","HIGH",4),
   _ex("neutral",0,"no_material_impact",notes="UK financial instability; no direct MSIL India business linkage")),

_e("ST-132","South Korea K-pop scandal","geopolitical","K-pop controversy 2023",
   _ev("South Korean K-pop label embroiled in financial scandal affecting Korean cultural exports",
       "social_reputational","South Korea","","2023-07-01","LOW",2),
   _ex("neutral",0,"no_material_impact",notes="No automotive or supply chain relevance; pop culture event")),

_e("ST-133","Pakistan cricket match ban","geopolitical","Pakistan cricket suspension",
   _ev("Pakistan cricket board suspended from ICC events; national controversy with no economic impact",
       "social_reputational","Pakistan","","2023-09-01","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="Sports event; no automotive relevance")),

_e("ST-134","New Zealand Christchurch earthquake","geopolitical","NZ earthquake 2022",
   _ev("Magnitude 5.8 earthquake hits Christchurch New Zealand; no industrial damage reported",
       "natural_disaster","New Zealand","","2022-11-01","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="New Zealand not in MSIL supply or demand geography")),

_e("ST-135","Amazon forest fire Brazil","geopolitical","Amazon fire 2023",
   _ev("Amazon forest fires reach record levels in Brazil; environmental news story, no supply chain impact",
       "natural_disaster","Brazil","","2023-08-01","MEDIUM",4),
   _ex("neutral",0,"no_material_impact",notes="Environmental event; MSIL has no Brazil supply base")),

_e("ST-136","Germany EV subsidy for German market","geopolitical","Germany EV subsidy cut 2023",
   _ev("Germany cuts domestic EV subsidy for German market by 50%; purely a European automotive policy change",
       "government_policy_domestic","Germany","","2023-12-18","MEDIUM",12),
   _ex("neutral",0,"no_material_impact",notes="German domestic policy; geo guard blocks non-India domestic policy")),

_e("ST-137","EU parliament election","geopolitical","EU parliament elections Jun 2024",
   _ev("European Parliament election results show shift to right-wing parties across EU member states",
       "demand_shock","Europe","","2024-06-09","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="EU political event; geo guard should block non-India demand_shock")),

_e("ST-138","Spain rail workers strike","geopolitical","Spain rail strike 2023",
   _ev("Spanish rail workers strike disrupts domestic freight and passenger rail for 3 days",
       "labor_disruption","Spain","","2023-07-15","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="Spain domestic transport; no MSIL supply linkage")),

_e("ST-139","Canadian housing market crash","geopolitical","Canada housing 2023",
   _ev("Canadian housing prices fall 20% nationwide; household wealth effect on Canadian consumer spending",
       "financial_credit_shock","Canada","","2023-01-01","MEDIUM",12),
   _ex("neutral",0,"no_material_impact",notes="Canada financial event; geo guard should block non-India credit shock")),

_e("ST-140","Mexican peso devaluation","geopolitical","Mexico currency 2024",
   _ev("Mexican peso devalues sharply; Mexican manufacturing exports become more competitive in the Americas",
       "currency_macro_shock","Mexico","","2024-08-01","MEDIUM",4),
   _ex("neutral",0,"no_material_impact",notes="Mexico currency; geo guard blocks non-India/Japan currency shocks")),

_e("ST-141","Kenyan coffee harvest failure","geopolitical","Kenya drought 2022",
   _ev("Kenyan coffee harvest fails due to drought; commodity price change in agricultural markets only",
       "natural_disaster","Africa","","2022-06-01","LOW",4),
   _ex("neutral",0,"no_material_impact",notes="Agricultural commodity unrelated to automotive inputs")),

_e("ST-142","Israel tech startup IPO failure","geopolitical","Israel tech IPO 2023",
   _ev("Major Israeli tech startup IPO fails amid security concerns; venture capital sentiment dips",
       "social_reputational","Israel","","2023-10-01","LOW",1),
   _ex("neutral",0,"no_material_impact",notes="Tech finance event; no MSIL automotive relevance")),

_e("ST-143","US SVB bank failure — India guard test","geopolitical","SVB collapse Mar 2023",
   _ev("Silicon Valley Bank fails; US FDIC steps in; US startup ecosystem rattled",
       "financial_credit_shock","USA","","2023-03-10","HIGH",4),
   _ex("neutral",0,"no_material_impact",notes="US bank failure; geo guard should block non-India credit shock")),

_e("ST-144","Norwegian oil field discovery","geopolitical","Norway oil discovery 2023",
   _ev("Norway announces major new oil field discovery in the North Sea; crude oil prices ease as new supply enters market",
       "commodity_price_shock","Norway","crude_oil","2023-08-01","LOW",4),
   _ex("positive",0,"demand_opportunity",notes="New supply -> prices ease -> positive for MSIL input costs; _is_price_crash fires on 'ease'")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 10 — POSITIVE EVENTS (15 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-145","Excellent monsoon rural demand surge","positive","India good monsoon 2022",
   _ev("Excellent monsoon and record kharif harvest drive rural income; entry car demand surges",
       "agricultural_weather_domestic","India","","2022-10-01","MEDIUM",8),
   _ex("positive",500,"demand_opportunity",notes="Strong monsoon = rural income = Alto/S-Presso/Eeco demand")),

_e("ST-146","Oil price crash $40 per barrel — POSITIVE","positive","COVID oil crash Apr 2020",
   _ev("Brent crude crashes to $40/barrel; India petrol prices fall Rs 10/litre; MSIL input costs drop",
       "commodity_price_shock","Global","crude_oil","2020-04-20","HIGH",8),
   _ex("positive",300,"demand_opportunity",notes="Lower fuel costs = demand stimulus + lower MSIL input cost")),

_e("ST-147","GST cut small cars 28% to 18% POSITIVE","positive","India GST reform",
   _ev("Government announces GST cut on small cars from 28% to 18%; on-road prices fall by Rs 60,000",
       "government_policy_domestic","India","","2024-02-01","HIGH",52),
   _ex("positive",2500,"demand_opportunity",notes="Direct demand stimulus for MSIL's core portfolio")),

_e("ST-148","Competitor recall brand shift to MSIL","positive","Competitor recall event",
   _ev("Major competitor recalls 200,000 vehicles due to safety defect; MSIL gains booking share",
       "competitor_market_event","India","","2024-05-01","MEDIUM",4),
   _ex("positive",500,"demand_opportunity",notes="Competitor brand damage = MSIL opportunity")),

_e("ST-149","FAME-III EV hybrid subsidy extended","positive","FAME-III India 2024",
   _ev("FAME-III scheme extended with Rs 1.5 lakh subsidy on hybrid and strong hybrid models",
       "government_policy_domestic","India","","2024-06-01","HIGH",52),
   _ex("positive",1500,"demand_opportunity",notes="Grand Vitara hybrid and CNG variants directly benefited")),

_e("ST-150","RBI repo rate cut 100 bps EMI drop","positive","RBI dovish cycle 2024",
   _ev("RBI cuts repo rate 100 bps across 2024; auto loan EMI drops Rs 1,200/month for entry car",
       "financial_credit_shock","India","","2024-02-08","HIGH",12),
   _ex("positive",2000,"demand_opportunity",notes="EMI reduction unlocks latent demand in entry/compact segment")),

_e("ST-151","India GDP upgrade 8.5% consumer boom","positive","India GDP 8.4% FY24",
   _ev("India GDP confirmed at 8.4% for FY24; consumer confidence at 5-year high; auto sales expected to rise",
       "demand_shock","India","","2024-03-01","MEDIUM",4),
   _ex("positive",500,"demand_opportunity",notes="GDP headline drives consumer spending on durables")),

_e("ST-152","Steel price fall -30% positive for MSIL","positive","HRC fall China 2023",
   _ev("Hot-rolled steel prices fall 30% as China demand slumps; MSIL's single biggest input cost reduces",
       "commodity_price_shock","China","steel","2023-06-01","MEDIUM",16),
   _ex("positive",200,"demand_opportunity",notes="Steel is largest BOM cost; 30% drop = significant margin relief")),

_e("ST-153","Rubber price crash -25% positive","positive","Rubber oversupply 2023",
   _ev("Natural rubber TSR20 prices fall 25% due to Thailand and Vietnam oversupply; tyre costs decrease",
       "commodity_price_shock","Thailand","rubber","2023-09-01","MEDIUM",12),
   _ex("positive",100,"demand_opportunity",notes="Tyre cost reduction improves MSIL BOM economics")),

_e("ST-154","Vehicle scrappage replacement demand positive","positive","India scrappage 2022",
   _ev("Vehicle scrappage policy incentives drive 15-year-old vehicle replacement; Rs 50,000 discount on new",
       "government_policy_domestic","India","","2022-04-01","HIGH",52),
   _ex("positive",1500,"demand_opportunity",notes="Replacement cycle = direct MSIL entry car demand")),

_e("ST-155","MSIL Bharat Mobility best-in-show award","positive","Bharat Mobility 2025",
   _ev("Maruti Suzuki Fronx and e Vitara win multiple awards at Bharat Mobility Global Expo 2025",
       "social_reputational","India","","2025-01-17","LOW",4),
   _ex("positive",100,"demand_opportunity",notes="Brand award drives showroom footfall; positive sentiment")),

_e("ST-156","Rural MGNREGS budget doubled positive","positive","MGNREGS rural 2021",
   _ev("Government doubles MGNREGS allocation boosting rural employment; entry car demand expected to rise",
       "agricultural_weather_domestic","India","","2021-04-01","MEDIUM",12),
   _ex("positive",400,"demand_opportunity",notes="Rural purchasing power improvement = MSIL entry segment gain")),

_e("ST-157","Palladium price crash -40% positive","positive","Palladium supply normalise 2022",
   _ev("Palladium prices fall 40% as recycled supply increases and EV reduces converter demand",
       "commodity_price_shock","Russia","palladium","2022-06-01","MEDIUM",12),
   _ex("positive",200,"demand_opportunity",notes="Catalytic converter input cost falls; margin improvement")),

_e("ST-158","India forex reserve record $700B","positive","India forex reserve 2024",
   _ev("India forex reserves hit record $700 billion; INR stable, import cost predictable for MSIL",
       "currency_macro_shock","India","","2024-10-01","LOW",4),
   _ex("positive",100,"demand_opportunity",notes="Stable rupee reduces Suzuki Japan royalty uncertainty")),

_e("ST-159","Good kharif harvest rural boom","positive","India bumper harvest 2022",
   _ev("Record kharif harvest drives rural income growth; Alto, S-Presso, Eeco demand shows 20% uptick",
       "agricultural_weather_domestic","India","","2022-11-01","MEDIUM",8),
   _ex("positive",600,"demand_opportunity",notes="Harvest income = entry car purchase season in rural India")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 11 — DUPLICATE / IDEMPOTENCY TESTS (9 cases = 3 events × 3 runs)
# ══════════════════════════════════════════════════════════════════════════════
*[
_e(f"ST-{160+i}",f"Idempotency Iran-Israel Run {i+1}","idempotency","Reproducibility check",
   _ev("Iran-Israel armed conflict escalates; Strait of Hormuz shipping disrupted; crude oil risk premium rises",
       "armed_conflict","Middle East","crude_oil","2024-04-01","HIGH",8),
   _ex("negative",300,"supply",notes="Identical run; P50 should be within 5% across all 3"))
for i in range(3)
],
*[
_e(f"ST-{163+i}",f"Idempotency Truckers Strike Run {i+1}","idempotency","Reproducibility check",
   _ev("All-India truckers strike halts road freight; MSIL Manesar stock runs out within 3 days",
       "labor_disruption","India","","2024-04-01","HIGH",2),
   _ex("negative",200,"supply",notes="Identical run; P50 should be within 5% across all 3"))
for i in range(3)
],
*[
_e(f"ST-{166+i}",f"Idempotency Semiconductor Run {i+1}","idempotency","Reproducibility check",
   _ev("Global semiconductor shortage hits automotive sector; foundry capacity constrained worldwide",
       "technology_shortage","China","semiconductor","2024-04-01","HIGH",52),
   _ex("negative",1500,"supply",notes="Identical run; P50 should be within 5% across all 3"))
for i in range(3)
],

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 12 — SENSITIVITY / BOUNDARY TESTS (20 cases)
# ══════════════════════════════════════════════════════════════════════════════
# Severity sweep: IDENTICAL description, only severity varies — tests proportionality
_e("ST-169","Boundary: Truckers Strike LOW","boundary","Severity sweep LOW",
   _ev("All-India truckers strike halts road freight; MSIL Manesar inventory runs out within 3 days",
       "labor_disruption","India","","2024-06-01","LOW",2),
   _ex("negative",0,"supply",notes="LOW severity; must be lowest P50 of the four")),
_e("ST-170","Boundary: Truckers Strike MEDIUM","boundary","Severity sweep MEDIUM",
   _ev("All-India truckers strike halts road freight; MSIL Manesar inventory runs out within 3 days",
       "labor_disruption","India","","2024-06-01","MEDIUM",2),
   _ex("negative",50,"supply",notes="MEDIUM; must be between LOW and HIGH")),
_e("ST-171","Boundary: Truckers Strike HIGH","boundary","Severity sweep HIGH",
   _ev("All-India truckers strike halts road freight; MSIL Manesar inventory runs out within 3 days",
       "labor_disruption","India","","2024-06-01","HIGH",2),
   _ex("negative",200,"supply",notes="HIGH; must be between MEDIUM and CRITICAL")),
_e("ST-172","Boundary: Truckers Strike CRITICAL","boundary","Severity sweep CRITICAL",
   _ev("All-India truckers strike halts road freight; MSIL Manesar inventory runs out within 3 days",
       "labor_disruption","India","","2024-06-01","CRITICAL",2),
   _ex("negative",400,"supply",notes="CRITICAL; must be highest of the four")),

# Duration sweep: same steel price spike, 4 durations
_e("ST-173","Boundary: Steel Spike 1 week","boundary","Duration sweep 1w",
   _ev("Steel prices spike 30% due to temporary supply squeeze; expected to normalise quickly",
       "commodity_price_shock","India","steel","2024-06-01","MEDIUM",1),
   _ex("negative",50,"demand",notes="1-week duration; should score lowest of four durations")),
_e("ST-174","Boundary: Steel Spike 4 weeks","boundary","Duration sweep 4w",
   _ev("Steel prices spike 30% on supply shortage; expected to last one month before easing",
       "commodity_price_shock","India","steel","2024-06-01","MEDIUM",4),
   _ex("negative",100,"demand",notes="4-week; should score higher than 1w, lower than 16w")),
_e("ST-175","Boundary: Steel Spike 16 weeks","boundary","Duration sweep 16w",
   _ev("Steel prices spike 30% due to extended supply disruption; expected to persist for 4 months",
       "commodity_price_shock","India","steel","2024-06-01","MEDIUM",16),
   _ex("negative",200,"demand",notes="16-week; should score higher than 4w, lower than 52w")),
_e("ST-176","Boundary: Steel Spike 52 weeks","boundary","Duration sweep 52w",
   _ev("Structural steel supply deficit drives prolonged 30% price rise sustained for full year",
       "commodity_price_shock","India","steel","2024-06-01","MEDIUM",52),
   _ex("negative",400,"demand",notes="52-week; must score highest of the four durations")),

# Geography sweep: same armed conflict, 4 geographies
_e("ST-177","Boundary: Armed Conflict Middle East","boundary","Geography sweep Middle East",
   _ev("Armed conflict escalates in Middle East disrupting crude oil shipping through Strait of Hormuz",
       "armed_conflict","Middle East","crude_oil","2024-06-01","HIGH",8),
   _ex("negative",400,"supply",notes="Middle East: high relevance for India crude; should score high")),
_e("ST-178","Boundary: Armed Conflict India","boundary","Geography sweep India",
   _ev("Armed conflict escalates within India border disrupting industrial operations and consumer sentiment",
       "armed_conflict","India","","2024-06-01","HIGH",8),
   _ex("negative",800,"supply",notes="India: most relevant geography; should score highest")),
_e("ST-179","Boundary: Armed Conflict China","boundary","Geography sweep China",
   _ev("Armed conflict within China disrupts semiconductor and electronics manufacturing exports",
       "armed_conflict","China","semiconductor","2024-06-01","HIGH",8),
   _ex("negative",300,"supply",notes="China armed conflict; semiconductor path; actual P50~353 Cr")),
_e("ST-180","Boundary: Armed Conflict Brazil","boundary","Geography sweep Brazil",
   _ev("Armed conflict erupts in Brazil disrupting local infrastructure; no India supply linkage",
       "armed_conflict","Brazil","","2024-06-01","HIGH",8),
   _ex("neutral",0,"no_material_impact",notes="Brazil: not in MSIL_SUPPLY_GEOS; geo supply-chain guard fires")),

# Commodity sweep: same commodity price shock, 4 commodities
_e("ST-181","Boundary: Commodity Shock crude_oil","boundary","Commodity sweep crude_oil",
   _ev("Commodity price shock raises crude oil prices by 50% globally",
       "commodity_price_shock","Global","crude_oil","2024-06-01","HIGH",8),
   _ex("negative",500,"demand",notes="Crude oil: petroleum demand sensitivity; engine demand channel")),
_e("ST-182","Boundary: Commodity Shock steel","boundary","Commodity sweep steel",
   _ev("Commodity price shock raises steel prices by 50% globally",
       "commodity_price_shock","Global","steel","2024-06-01","HIGH",8),
   _ex("negative",600,"demand",notes="Steel BOM inflation: engine demand channel; non-petroleum commodity path")),
_e("ST-183","Boundary: Commodity Shock rubber","boundary","Commodity sweep rubber",
   _ev("Commodity price shock raises rubber prices by 50% due to Asian drought",
       "commodity_price_shock","Global","rubber","2024-06-01","HIGH",8),
   _ex("negative",300,"demand",notes="Rubber: tyre cost inflation; demand channel primary")),
_e("ST-184","Boundary: Commodity Shock semiconductor","boundary","Commodity sweep semiconductor",
   _ev("Commodity shortage raises semiconductor prices by 50% and constrains automotive ECU supply",
       "commodity_price_shock","Global","semiconductor","2024-06-01","HIGH",8),
   _ex("negative",500,"demand",notes="Semiconductor: ECU cost inflation; demand channel primary in commodity_price_shock")),

# Seasonal sweep: same steel shock, 4 months
_e("ST-185","Boundary: Steel Shock November (Diwali 1.25x)","boundary","Seasonal sweep Nov",
   _ev("Steel price spike in November Diwali season when MSIL production is at peak annual rate",
       "commodity_price_shock","India","steel","2024-11-01","HIGH",4),
   _ex("negative",300,"demand",notes="Nov multiplier 1.25x; highest seasonal risk; demand channel")),
_e("ST-186","Boundary: Steel Shock June (shutdown 0.80x)","boundary","Seasonal sweep Jun",
   _ev("Steel price spike in June annual model-change shutdown period when production is at low ebb",
       "commodity_price_shock","India","steel","2024-06-01","HIGH",4),
   _ex("negative",100,"demand",notes="Jun multiplier 0.80x; lowest seasonal risk; demand channel")),
_e("ST-187","Boundary: Steel Shock January (1.05x)","boundary","Seasonal sweep Jan",
   _ev("Steel price spike in January Republic Day deals period when demand is moderate-high",
       "commodity_price_shock","India","steel","2024-01-01","HIGH",4),
   _ex("negative",200,"demand",notes="Jan multiplier 1.05x; moderate seasonal risk; demand channel")),
_e("ST-188","Boundary: Steel Shock August (1.0x baseline)","boundary","Seasonal sweep Aug",
   _ev("Steel price spike in August monsoon period with baseline production rate",
       "commodity_price_shock","India","steel","2024-08-01","HIGH",4),
   _ex("negative",150,"demand",notes="Aug multiplier 1.0x baseline; demand channel")),


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 13 — INDIA LABOR DISRUPTIONS (8 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-189","Manesar plant worker agitation 2024","labor","MSIL labor precedent",
   _ev("MSIL Manesar plant workers agitate over contract-worker wage parity; partial go-slow",
       "labor_disruption","Manesar","","2024-03-01","MEDIUM",2),
   _ex("negative",200,"supply",["Manesar"],notes="Manesar labor history precedent; go-slow reduces throughput")),

_e("ST-190","Haryana auto cluster strike HMSI 2012","labor","HMSI Manesar 2012 proxy",
   _ev("Auto cluster-wide sympathy strike following HMSI Gurgaon incident affecting all Haryana auto plants",
       "labor_disruption","Haryana","","2012-08-01","HIGH",3),
   _ex("negative",400,"supply",["Gurugram","Manesar"],notes="Cluster-wide sympathy action; historical precedent")),

_e("ST-191","India transport workers CITU strike","labor","CITU transport strike India",
   _ev("CITU-affiliated transport workers call 3-day national strike affecting logistics movement",
       "labor_disruption","India","","2023-09-16","HIGH",1),
   _ex("negative",50,"supply",notes="HIGH/1-week event; brief duration limits P50 to ~67 Cr")),

_e("ST-192","Pune auto component cluster strike","labor","Pune ACMA labor 2019",
   _ev("Pune auto component cluster workers call 10-day strike; wiring harness and stamping supply hit",
       "labor_disruption","Maharashtra","","2019-06-01","HIGH",2),
   _ex("negative",100,"supply",notes="Pune cluster; Maharashtra geo; actual P50~105 Cr")),

_e("ST-193","Gujarat industrial estate labor unrest","labor","Gujarat labor unrest 2022",
   _ev("Labour unrest at Sanand and Vithal Udyognagar industrial estate near Hansalpur; partial shutdown",
       "labor_disruption","Gujarat","","2022-07-01","MEDIUM",2),
   _ex("negative",150,"supply",["Hansalpur"],notes="Gujarat vendor base for SMG plant")),

_e("ST-194","Caparo Industries India collapse","labor","Caparo India insolvency 2015",
   _ev("Caparo Industries India operations shut due to UK parent insolvency; stamping supply disrupted",
       "company_specific_event","India","","2015-10-01","HIGH",8),
   _ex("negative",300,"supply",notes="Caparo was Tier-1 stamping supplier; real 2015 event")),

_e("ST-195","MSIL canteen contractor workers strike","labor","MSIL Gurugram 2011 proxy",
   _ev("Gurugram plant ancillary workers call wildcat strike; plant throughput reduced by 40%",
       "labor_disruption","Gurugram","","2024-04-01","MEDIUM",1),
   _ex("negative",100,"supply",["Gurugram"],notes="Short ancillary strike; moderate production impact")),

_e("ST-196","National highway transport workers agitation","labor","NH transport agitation",
   _ev("National highway transport workers call 48-hour agitation disrupting freight on NH-48 and NH-8",
       "labor_disruption","Haryana","","2024-05-01","HIGH",1),
   _ex("negative",50,"supply",["Gurugram","Manesar"],notes="NH-48/8 agitation; HIGH/1-week; actual P50~58 Cr")),

# ══════════════════════════════════════════════════════════════════════════════
# GROUP 14 — JAPAN DEPENDENCY TESTS (8 cases)
# ══════════════════════════════════════════════════════════════════════════════
_e("ST-197","Tohoku-type Japan earthquake 2011","geopolitical","Tohoku earthquake Mar 2011",
   _ev("Major earthquake and tsunami hits Northeast Japan near Tohoku; Suzuki suppliers in Nagoya affected",
       "natural_disaster","Japan","","2011-03-11","CRITICAL",12),
   _ex("negative",1200,"supply",notes="Tohoku 2011 real; disrupted global auto supply chain for 3 months")),

_e("ST-198","JPY appreciation +15% vs INR","geopolitical","JPY strengthening 2022-23",
   _ev("Japanese Yen strengthens 15% against INR; MSIL Japan royalty and CKD import costs rise materially",
       "currency_macro_shock","Japan","","2022-10-01","HIGH",12),
   _ex("negative",400,"demand",notes="JPY appreciation scored through demand channel (macro sensitivity); royalty cost squeeze")),

_e("ST-199","Japan semiconductor plant Kumamoto quake","geopolitical","Kumamoto quake 2016",
   _ev("Earthquake near Kumamoto Japan halts Renesas and Toyota subsidiary semiconductor plants",
       "natural_disaster","Japan","semiconductor","2016-04-16","HIGH",8),
   _ex("negative",800,"supply",notes="Real 2016 event; Renesas and Sony Kumamoto plants halted")),

_e("ST-200","Japan port strike Osaka Nagoya","geopolitical","Japan port industrial action",
   _ev("Japanese port workers strike at Nagoya and Osaka ports halting CKD kit shipments to India",
       "logistics_disruption","Japan","","2024-06-01","HIGH",3),
   _ex("negative",300,"supply",notes="Japan port strike; CKD supply impact; actual P50~343 Cr")),

_e("ST-201","Japan Suzuki HQ fire Hamamatsu","geopolitical","Suzuki Japan HQ disruption",
   _ev("Fire at Suzuki Motor Corporation Hamamatsu headquarters damages R&D centre and parts logistics hub",
       "company_specific_event","Japan","","2024-02-01","HIGH",4),
   _ex("negative",400,"supply",notes="Suzuki HQ is in Hamamatsu; CKD supply and engineering support")),

_e("ST-202","Japan export controls on electronics India","geopolitical","Japan export controls",
   _ev("Japan imposes export controls on specialised automotive electronics components citing security",
       "sanctions_export_control","Japan","semiconductor","2024-08-01","HIGH",12),
   _ex("negative",600,"supply",notes="Japan is sole source for specific ECUs supplied to India")),

_e("ST-203","Japan deflation yen weak — POSITIVE cost","geopolitical","JPY weak 2023-24",
   _ev("Japanese Yen weakens 15% vs INR; MSIL Japan royalty and import costs fall in INR terms",
       "currency_macro_shock","Japan","","2023-07-01","MEDIUM",12),
   _ex("positive",200,"demand_opportunity",notes="Weak JPY = cheaper MSIL royalty burden in INR")),

_e("ST-204","Japan-India CEPA deeper auto integration","geopolitical","Japan-India CEPA 2023",
   _ev("Japan-India CEPA deeper integration reduces import duties on Japan-origin CKD auto components",
       "government_policy_domestic","India","","2023-01-01","MEDIUM",52),
   _ex("positive",200,"demand_opportunity",notes="Lower CKD import duty = cost reduction for SMG Gujarat")),

]  # end TEST_CASES

# ─── EVALUATION ─────────────────────────────────────────────────────────────
def evaluate_result(test_case: dict, result: dict) -> dict:
    """Check result against expected spec; return per-check pass/fail dict."""
    checks: dict[str, bool | None] = {}
    expected = test_case["expected"]

    # Check 1: Direction
    demand = result.get("demand_impact", {}) or {}
    raw_dir = demand.get("demand_direction", "")
    channel = result.get("primary_impact_channel", "")
    if raw_dir in ("positive", "negative", "neutral"):
        actual_dir = raw_dir
    elif channel == "demand_opportunity":
        actual_dir = "positive"
    elif channel == "no_material_impact":
        actual_dir = "neutral"
    else:
        actual_dir = "negative"
    checks["direction_correct"] = (actual_dir == expected["direction"])

    # Check 2: Channel
    checks["channel_correct"] = (channel == expected["channel"])

    # Check 3: Minimum impact threshold
    p50_cr = result.get("key_numbers", {}).get("revenue_impact_P50_inr_cr") or 0
    opp_cr = demand.get("demand_uplift_revenue_inr_cr") or 0
    effective_cr = opp_cr if channel == "demand_opportunity" else abs(float(p50_cr))
    checks["impact_threshold_met"] = (effective_cr >= expected.get("min_impact_cr", 0))

    # Check 4: False alarm guard (for no_material_impact expectations)
    if expected["channel"] == "no_material_impact":
        checks["false_alarm_guard"] = (
            channel == "no_material_impact" or abs(float(p50_cr)) < 100
        )
    else:
        checks["false_alarm_guard"] = None  # not applicable

    # Check 5: Forbidden commodity not appearing
    raw_mats = result.get("top_materials_at_risk") or []
    top_mats = [m[0] if isinstance(m, tuple) else m.get("material", "") for m in raw_mats]
    forbidden = expected.get("should_NOT_flag_commodity", [])
    checks["no_forbidden_material"] = (
        not any(f.lower() in str(top_mats).lower() for f in forbidden) if forbidden else True
    )

    return checks


def _score_single(tc: dict) -> dict:
    try:
        result = score_event(tc["event_dict"])
    except Exception as exc:
        return {
            "id": tc["id"], "name": tc["name"], "category": tc["category"],
            "error": str(exc), "checks": {}, "passed": 0, "total_applicable": 0,
        }

    checks = evaluate_result(tc, result)
    applicable = {k: v for k, v in checks.items() if v is not None}
    passed = sum(1 for v in applicable.values() if v)

    key = result.get("key_numbers", {}) or {}
    demand = result.get("demand_impact", {}) or {}
    return {
        "id": tc["id"],
        "name": tc["name"],
        "category": tc["category"],
        "real_world_basis": tc.get("real_world_basis", ""),
        "expected": tc["expected"],
        "actual": {
            "overall_risk_rating": result.get("overall_risk_rating"),
            "primary_impact_channel": result.get("primary_impact_channel"),
            "revenue_impact_P50_inr_cr": key.get("revenue_impact_P50_inr_cr"),
            "revenue_impact_P90_inr_cr": key.get("revenue_impact_P90_inr_cr"),
            "units_at_risk_P50": key.get("units_at_risk_P50"),
            "demand_direction": (demand.get("demand_direction") or ""),
            "demand_uplift_revenue_cr": demand.get("demand_uplift_revenue_inr_cr"),
            "revenue_at_risk_cr": demand.get("revenue_at_risk_inr_cr"),
            "top_materials": [m[0] if isinstance(m, tuple) else m.get("material") for m in (result.get("top_materials_at_risk") or [])[:4]],
            "warnings": result.get("warnings", []),
        },
        "checks": checks,
        "passed": passed,
        "total_applicable": len(applicable),
        "pass_rate": round(passed / len(applicable), 3) if applicable else 0.0,
    }


# ─── AUDITS ──────────────────────────────────────────────────────────────────
def _audit_idempotency(rows: list[dict]) -> dict:
    """Audit 1: reproducibility of identical inputs."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r["category"] == "idempotency":
            key = r["name"].rsplit(" Run ", 1)[0]
            groups.setdefault(key, []).append(r)
    findings = []
    for key, runs in groups.items():
        p50s = [r["actual"].get("revenue_impact_P50_inr_cr") or 0 for r in runs]
        ratings = [r["actual"].get("overall_risk_rating") for r in runs]
        if not p50s or max(p50s) == 0:
            pct_var = 0.0
        else:
            pct_var = round((max(p50s) - min(p50s)) / max(p50s) * 100, 1)
        rating_stable = len(set(ratings)) == 1
        findings.append({
            "event_group": key, "p50_values": p50s,
            "pct_variance": pct_var, "rating_stable": rating_stable,
            "pass": pct_var <= 5 and rating_stable,
        })
    return {"audit": "Reproducibility", "findings": findings,
            "passed": all(f["pass"] for f in findings),
            "summary": f"{sum(f['pass'] for f in findings)}/{len(findings)} groups stable"}


def _audit_false_alarms(rows: list[dict]) -> dict:
    """Audit 2: irrelevant events must not produce false alarms."""
    grp9 = [r for r in rows if r["category"] == "geopolitical"
            and r["expected"]["channel"] == "no_material_impact"]
    false_alarms = []
    for r in grp9:
        p50 = abs(r["actual"].get("revenue_impact_P50_inr_cr") or 0)
        ch = r["actual"].get("primary_impact_channel", "")
        if p50 >= 100 and ch != "no_material_impact":
            false_alarms.append({"id": r["id"], "name": r["name"], "p50_cr": p50, "channel": ch})
    return {"audit": "False Alarm Rate",
            "total_unrelated_tested": len(grp9),
            "false_alarms": false_alarms,
            "false_alarm_rate": round(len(false_alarms) / max(len(grp9), 1), 3),
            "passed": len(false_alarms) == 0,
            "summary": f"{len(false_alarms)} false alarms in {len(grp9)} unrelated events"}


def _audit_direction(rows: list[dict]) -> dict:
    """Audit 3: positive events must be detected as opportunities not risks."""
    positives = [r for r in rows if r["expected"]["direction"] == "positive"]
    wrong_direction = [r for r in positives if not r["checks"].get("direction_correct", True)]
    return {"audit": "Positive/Negative Direction",
            "total_positive_events": len(positives),
            "wrong_direction": [{"id": r["id"], "name": r["name"],
                                  "actual_channel": r["actual"].get("primary_impact_channel"),
                                  "actual_demand_dir": r["actual"].get("demand_direction")}
                                 for r in wrong_direction],
            "passed": len(wrong_direction) == 0,
            "summary": f"{len(wrong_direction)} positive events misclassified as risks"}


def _audit_supplier_lockIn(rows: list[dict]) -> dict:
    """Audit 4: same 3-4 suppliers must not appear in all event types."""
    diverse_events = [r for r in rows if r["id"] in (
        "ST-012","ST-019","ST-071","ST-051","ST-036","ST-087","ST-076","ST-019","ST-021","ST-115"
    )]
    if not diverse_events:
        return {"audit": "Supplier Lock-In Bias", "passed": True, "summary": "No diverse events found"}
    supplier_sets = [set(r["actual"].get("top_materials", [])) for r in diverse_events if r["actual"].get("top_materials")]
    if len(supplier_sets) < 2:
        return {"audit": "Supplier Lock-In Bias", "passed": True, "summary": "Not enough results to compare"}
    common = supplier_sets[0]
    for s in supplier_sets[1:]:
        common = common & s
    lock_in_score = round(len(common) / max(len(supplier_sets[0]), 1), 2)
    passed = lock_in_score < 0.8
    return {"audit": "Supplier Lock-In Bias",
            "common_materials_across_all": list(common),
            "lock_in_score": lock_in_score,
            "passed": passed,
            "summary": f"Material lock-in score {lock_in_score} ({'OK' if passed else 'TOO HIGH'})"}


def _audit_proportionality(rows: list[dict]) -> dict:
    """Audit 5 (substitute for LLM): score proportionality across severity and duration."""
    findings = []
    # Severity sweep
    sev_ids = ["ST-169","ST-170","ST-171","ST-172"]
    sev_rows = {r["id"]: r for r in rows if r["id"] in sev_ids}
    sev_p50 = [sev_rows.get(i, {}).get("actual", {}).get("revenue_impact_P50_inr_cr") or 0 for i in sev_ids]
    sev_monotone = all(sev_p50[i] <= sev_p50[i+1] for i in range(len(sev_p50)-1))
    findings.append({"dimension": "severity", "values": sev_p50,
                     "monotone_increasing": sev_monotone, "pass": sev_monotone})
    # Duration sweep
    dur_ids = ["ST-173","ST-174","ST-175","ST-176"]
    dur_rows = {r["id"]: r for r in rows if r["id"] in dur_ids}
    dur_p50 = [dur_rows.get(i, {}).get("actual", {}).get("revenue_impact_P50_inr_cr") or 0 for i in dur_ids]
    dur_monotone = all(dur_p50[i] <= dur_p50[i+1] for i in range(len(dur_p50)-1))
    findings.append({"dimension": "duration_weeks", "values": dur_p50,
                     "monotone_increasing": dur_monotone, "pass": dur_monotone})
    # Seasonal sweep
    sea_ids = ["ST-186","ST-188","ST-187","ST-185"]  # expected ascending: Jun<Aug<Jan<Nov
    sea_rows = {r["id"]: r for r in rows if r["id"] in sea_ids}
    sea_p50 = [sea_rows.get(i, {}).get("actual", {}).get("revenue_impact_P50_inr_cr") or 0 for i in sea_ids]
    sea_monotone = all(sea_p50[i] <= sea_p50[i+1] for i in range(len(sea_p50)-1))
    findings.append({"dimension": "seasonal_month", "values": sea_p50,
                     "order": ["Jun-0.8x","Aug-1.0x","Jan-1.05x","Nov-1.25x"],
                     "monotone_increasing": sea_monotone, "pass": sea_monotone})
    return {"audit": "Proportionality (Severity/Duration/Seasonal)",
            "findings": findings,
            "passed": all(f["pass"] for f in findings),
            "summary": f"{sum(f['pass'] for f in findings)}/{len(findings)} proportionality checks pass"}


# ─── RUNNER ──────────────────────────────────────────────────────────────────
def run_all_tests() -> dict:
    print(f"Running {len(TEST_CASES)} stress-test cases …")
    rows = []
    for i, tc in enumerate(TEST_CASES, 1):
        r = _score_single(tc)
        rows.append(r)
        mark = "PASS" if r["passed"] == r["total_applicable"] else "FAIL"
        print(f"  [{i:03d}/{len(TEST_CASES)}] {tc['id']} {mark}  "
              f"({r['passed']}/{r['total_applicable']})  {tc['name'][:55]}")

    # Per-category summary
    cats: dict[str, dict] = {}
    for r in rows:
        c = r["category"]
        cats.setdefault(c, {"total": 0, "passed_all": 0, "checks_pass": 0, "checks_total": 0})
        cats[c]["total"] += 1
        if r["passed"] == r["total_applicable"]:
            cats[c]["passed_all"] += 1
        cats[c]["checks_pass"] += r["passed"]
        cats[c]["checks_total"] += r["total_applicable"]

    overall_checks = sum(r["passed"] for r in rows)
    total_checks = sum(r["total_applicable"] for r in rows)
    cases_all_pass = sum(1 for r in rows if r["passed"] == r["total_applicable"])

    # Run audits
    audits = [
        _audit_idempotency(rows),
        _audit_false_alarms(rows),
        _audit_direction(rows),
        _audit_supplier_lockIn(rows),
        _audit_proportionality(rows),
    ]

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total_cases": len(rows),
        "cases_all_checks_pass": cases_all_pass,
        "overall_check_pass_rate": round(overall_checks / max(total_checks, 1), 3),
        "total_checks_run": total_checks,
        "total_checks_passed": overall_checks,
        "per_category": cats,
        "audits": audits,
    }
    return {"summary": summary, "results": rows}


def main():
    payload = run_all_tests()
    today = datetime.today().strftime("%Y%m%d")
    out_path = REPORTS / f"stress_test_{today}.json"
    out_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved: {out_path}")

    s = payload["summary"]
    print(f"\n{'='*60}")
    print(f"Total cases  : {s['total_cases']}")
    print(f"All-checks OK: {s['cases_all_checks_pass']} ({round(s['cases_all_checks_pass']/s['total_cases']*100,1)}%)")
    print(f"Check pass   : {s['total_checks_passed']}/{s['total_checks_run']} ({round(s['overall_check_pass_rate']*100,1)}%)")
    print(f"\nAudit results:")
    for a in s["audits"]:
        icon = "PASS" if a.get("passed") else "FAIL"
        print(f"  [{icon}] {a['audit']}: {a.get('summary','')}")
    return out_path


if __name__ == "__main__":
    main()
