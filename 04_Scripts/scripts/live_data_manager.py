"""
Daily live-data manager for the MSIL dashboard.

This module keeps the dashboard fresh without redownloading public data on every
click. It writes one date-keyed cache per India local day and reuses it across
pages/sessions until the date changes.
"""

from __future__ import annotations

import io
import importlib.util
import contextlib
import json
import math
import os
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import quote_plus, unquote, urlparse
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import requests

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover - Python <3.9 fallback not expected here
    ZoneInfo = None


ROOT = Path(os.environ.get("MSIL_ROOT", Path(__file__).resolve().parents[2]))
SCRIPTS = ROOT / "04_Scripts" / "scripts"
PROCESSED = ROOT / "05_Knowledge_Graph" / "processed"
FORECASTS = PROCESSED / "forecasts"
REPORTS = PROCESSED / "reports"
RAW_GDELT = ROOT / "05_Knowledge_Graph" / "raw_data" / "gdelt_daily"
LIVE_CACHE = PROCESSED / "live_cache"
for _p in (FORECASTS, REPORTS, RAW_GDELT, LIVE_CACHE):
    _p.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPTS))

from relevance_filter import filter_relevant_events, row_has_business_context  # noqa: E402
from scoring_engine import score_event  # noqa: E402


Progress = Callable[[str], None]


GDELT_COLUMNS = [
    "GLOBALEVENTID", "SQLDATE", "MonthYear", "Year", "FractionDate",
    "Actor1Code", "Actor1Name", "Actor1CountryCode", "Actor1KnownGroupCode",
    "Actor1EthnicCode", "Actor1Religion1Code", "Actor1Religion2Code",
    "Actor1Type1Code", "Actor1Type2Code", "Actor1Type3Code",
    "Actor2Code", "Actor2Name", "Actor2CountryCode", "Actor2KnownGroupCode",
    "Actor2EthnicCode", "Actor2Religion1Code", "Actor2Religion2Code",
    "Actor2Type1Code", "Actor2Type2Code", "Actor2Type3Code",
    "IsRootEvent", "EventCode", "EventBaseCode", "EventRootCode",
    "QuadClass", "GoldsteinScale", "NumMentions", "NumSources", "NumArticles",
    "AvgTone", "Actor1Geo_Type", "Actor1Geo_FullName", "Actor1Geo_CountryCode",
    "Actor1Geo_ADM1Code", "Actor1Geo_Lat", "Actor1Geo_Long", "Actor1Geo_FeatureID",
    "Actor2Geo_Type", "Actor2Geo_FullName", "Actor2Geo_CountryCode",
    "Actor2Geo_ADM1Code", "Actor2Geo_Lat", "Actor2Geo_Long", "Actor2Geo_FeatureID",
    "ActionGeo_Type", "ActionGeo_FullName", "ActionGeo_CountryCode",
    "ActionGeo_ADM1Code", "ActionGeo_Lat", "ActionGeo_Long", "ActionGeo_FeatureID",
    "DATEADDED", "SOURCEURL",
]

CAMEO_TAXONOMY_MAP = {
    "143": "labor_disruption",
    "145": "labor_disruption",
    "171": "sanctions_export_control",
    "172": "sanctions_export_control",
    "111": "government_policy_domestic",
    "112": "government_policy_domestic",
    "14": "labor_disruption",
    "17": "sanctions_export_control",
    "18": "armed_conflict",
    "19": "armed_conflict",
    "20": "armed_conflict",
    "80": "epidemic_health_domestic",
    "81": "epidemic_health_domestic",
    "8": "epidemic_health_domestic",
    "11": "government_policy_domestic",
    "12": "government_policy_domestic",
    "13": "government_policy_domestic",
    "15": "logistics_disruption",
    "16": "logistics_disruption",
    "04": "currency_macro_shock",
    "010": "company_specific_event",
}

RELEVANT_COUNTRIES = {
    "IND", "JPN", "CHN", "USA", "RUS", "IRN", "ARE", "SAU", "KOR", "DEU",
    "ZAF", "COD", "CHL", "IDN", "MYS", "THA", "TWN", "VNM", "SGP",
}

COUNTRY_NAMES = {
    "IND": "India", "JPN": "Japan", "CHN": "China", "USA": "United States",
    "RUS": "Russia", "IRN": "Iran", "ARE": "UAE", "SAU": "Saudi Arabia",
    "KOR": "South Korea", "DEU": "Germany", "ZAF": "South Africa",
    "COD": "DRC", "CHL": "Chile", "IDN": "Indonesia", "MYS": "Malaysia",
    "THA": "Thailand", "TWN": "Taiwan", "VNM": "Vietnam", "SGP": "Singapore",
}

DEFAULT_DURATION = {
    "armed_conflict": 12,
    "sanctions_export_control": 26,
    "commodity_price_shock": 8,
    "logistics_disruption": 4,
    "natural_disaster": 6,
    "regulatory_tax_change": 52,
    "labor_disruption": 3,
    "technology_shortage": 16,
    "currency_macro_shock": 8,
    "demand_shock": 12,
    "financial_credit_shock": 16,
    "epidemic_health_domestic": 10,
    "government_policy_domestic": 26,
    "default": 8,
}

COMMODITY_TICKERS = {
    "Crude oil, average": "CL=F",
    "Natural gas, US": "NG=F",
    "Copper": "HG=F",
    "Aluminum": "ALI=F",
    "Nickel": "NICKEL=F",
    "Zinc": None,
    "Lead": None,
    "Rubber, TSR20 **": None,
    "Iron ore, cfr spot": "TIO=F",
}

LSTM_COMMODITIES = {
    "aluminium": "Aluminum",
    "copper": "Copper",
    "crudeoil": "Crude oil, average",
    "zinc": "Zinc",
    "naturalgas": "Natural gas, US",
}

CURATED_NEWS_QUERIES = [
    "Maruti Suzuki India OR MSIL auto news",
    "India automobile industry passenger vehicles Maruti Suzuki",
    "India auto sector rare earth magnets China export controls",
    "India auto industry semiconductor chips supply shortage",
    "India crude oil petrol diesel price auto demand",
    "Strait of Hormuz oil India automobile supply chain",
    "India GST car tax auto industry",
    "RBI repo rate auto loans India vehicle sales",
    "India ports shipping freight auto components",
    "Maruti Suzuki site:timesofindia.indiatimes.com OR site:hindustantimes.com OR site:economictimes.indiatimes.com",
]

TRUSTED_NEWS_DOMAINS = {
    "timesofindia.indiatimes.com": "Times of India",
    "economictimes.indiatimes.com": "Economic Times",
    "hindustantimes.com": "Hindustan Times",
    "business-standard.com": "Business Standard",
    "livemint.com": "Mint",
    "thehindubusinessline.com": "The Hindu BusinessLine",
    "reuters.com": "Reuters",
    "autocarindia.com": "Autocar India",
    "autocarpro.in": "Autocar Professional",
    "etauto.com": "ETAuto",
}

CURATED_SOURCE_ALLOW_TERMS = {
    "times of india", "the times of india", "economic times", "the economic times",
    "hindustan times", "ht auto", "business standard", "mint", "livemint",
    "the hindu businessline", "businessline", "reuters", "autocar india",
    "autocar professional", "etauto", "et auto", "business today",
    "moneycontrol", "financial express", "outlook business", "india today",
    "dd news", "cnbc", "carwale", "auto car professional", "autocarpro",
}

CURATED_LOW_SIGNAL_TERMS = {
    "price 2026: mileage", "mileage, colours", "images, reviews, specs",
    "variant-wise list", "check new variant", "what to expect",
    "top picks", "brokerages see", "market size", "share | cagr",
    "advanced functional material market", "fuel-efficient cng cars",
    "software-defined mobility", "next driver of automotive value creation",
    "can a bank seize your vehicle", "emi default", "automatic (cvt) price",
    "latest news of new & upcoming", "page 134", "news from et-intelligence-group",
    "stocks to buy or sell", "lpg price today", "latest marutisuzuki",
    "information & updates", "latest shareholding pattern",
    "diesel rates", "petrol, diesel prices today", "how costly is fuel",
    "diesel price in", "petrol price in",
    "prince group", "assets seized", "relationship could become world",
    "vehicle theft", "theft gang", "inter state vehicle theft",
    "inter-state vehicle theft", "police arrest", "police arrests",
    "arrest member", "arrested member", "arrested", "stolen vehicle",
    "stolen car", "car theft", "car thief", "robbery", "robbers",
    "crime branch", "criminal gang",
    "how to prepare your car", "essential diy checks", "diy checks",
    "monsoon: essential", "on road price in", "price in kalka",
    "assam state budget", "higher devolution", "tax net widening",
    "tactical suv", "warship paint", "submarine-themed", "off-road tyres",
    "rebrands itself as", "on road price",
    "mileage drop", "owners report", "survey - business standard",
    "sanitation workers", "sanitation worker", "recruitment talks fail",
    "looting and burning tyres", "foreigner intimidation",
    "police defuse incidents", "security patrols",
}


def india_now() -> datetime:
    if ZoneInfo:
        return datetime.now(ZoneInfo("Asia/Kolkata"))
    return datetime.now()


def today_key() -> str:
    return india_now().strftime("%Y%m%d")


def today_display() -> str:
    return india_now().strftime("%d %b %Y")


def manifest_path(key: str | None = None) -> Path:
    return LIVE_CACHE / f"live_manifest_{key or today_key()}.json"


_MANIFEST_PATH_KEYS = ("daily_intelligence_json", "alerts_json", "prophet_csv", "lstm_csv", "risk_outlook_json")


def _resolve_manifest_paths(data: dict) -> dict:
    """Map stored file paths to this checkout, so a cache built on another machine still loads."""
    for k in _MANIFEST_PATH_KEYS:
        v = data.get(k)
        if not v or Path(v).exists():
            continue
        for folder in (LIVE_CACHE, REPORTS, FORECASTS):
            candidate = folder / Path(v).name
            if candidate.exists():
                data[k] = str(candidate)
                break
    return data


def cache_is_fresh(key: str | None = None) -> bool:
    key = key or today_key()
    path = manifest_path(key)
    if not path.exists():
        return False
    try:
        data = _resolve_manifest_paths(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return False
    required = [
        data.get("daily_intelligence_json"),
        data.get("prophet_csv"),
        data.get("lstm_csv"),
        data.get("risk_outlook_json"),
        data.get("alerts_json"),
    ]
    return data.get("cache_date") == key and all(p and Path(p).exists() for p in required)


def load_manifest(key: str | None = None) -> dict:
    path = manifest_path(key)
    if not path.exists():
        return {}
    try:
        return _resolve_manifest_paths(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return {}


def _emit(progress: Progress | None, message: str) -> None:
    if progress:
        progress(message)


def _classify_cameo(code) -> str:
    code_str = "" if pd.isna(code) else str(code)
    for prefix in sorted(CAMEO_TAXONOMY_MAP.keys(), key=len, reverse=True):
        if code_str.startswith(prefix):
            return CAMEO_TAXONOMY_MAP[prefix]
    return "other"


def _fetch_gdelt_day(date_yyyymmdd: str) -> pd.DataFrame:
    out = RAW_GDELT / f"gdelt_{date_yyyymmdd}.csv"
    if out.exists():
        try:
            return pd.read_csv(out, low_memory=False)
        except Exception:
            pass

    urls = [
        f"https://data.gdeltproject.org/events/{date_yyyymmdd}.export.CSV.zip",
        f"http://data.gdeltproject.org/events/{date_yyyymmdd}.export.CSV.zip",
    ]
    last_exc: Exception | None = None
    resp = None
    for url in urls:
        try:
            resp = requests.get(url, timeout=45)
            resp.raise_for_status()
            break
        except Exception as exc:
            last_exc = exc
            resp = None
    if resp is None:
        raise last_exc or RuntimeError(f"Could not fetch GDELT {date_yyyymmdd}")
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as f:
            df = pd.read_csv(
                f, sep="\t", header=None, names=GDELT_COLUMNS,
                dtype=str, low_memory=False,
            )
    for col in ["GoldsteinScale", "NumArticles", "NumMentions", "NumSources"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    mask = (
        (
            df["Actor1CountryCode"].isin(RELEVANT_COUNTRIES)
            | df["Actor2CountryCode"].isin(RELEVANT_COUNTRIES)
            | df["ActionGeo_CountryCode"].isin(RELEVANT_COUNTRIES)
        )
        & (df["NumArticles"].fillna(0) >= 3)
        & (df["GoldsteinScale"].fillna(0).abs() >= 2.0)
    )
    filtered = df[mask].copy()
    filtered["taxonomy_type"] = filtered["EventCode"].apply(_classify_cameo)
    filtered.to_csv(out, index=False)
    return filtered


def _load_latest_cached_gdelt() -> pd.DataFrame:
    files = sorted(RAW_GDELT.glob("*.csv"))
    if not files:
        latest = REPORTS / "gdelt_relevant_latest.csv"
        if latest.exists():
            return pd.read_csv(latest)
        return pd.DataFrame()
    return pd.read_csv(files[-1], low_memory=False)


def _fetch_recent_gdelt(days_back: int, progress: Progress | None = None) -> tuple[pd.DataFrame, list[str], bool]:
    frames: list[pd.DataFrame] = []
    used_dates: list[str] = []
    live_ok = False
    now = india_now()
    for i in range(days_back, 0, -1):
        day = now - timedelta(days=i)
        date_key = day.strftime("%Y%m%d")
        try:
            _emit(progress, f"Downloading GDELT event file for {day.strftime('%d %b %Y')}...")
            df = _fetch_gdelt_day(date_key)
            if len(df):
                frames.append(df)
                used_dates.append(date_key)
                live_ok = True
        except Exception as exc:
            _emit(progress, f"GDELT fetch for {date_key} failed; using available cache where possible ({type(exc).__name__}).")
        time.sleep(0.1)
    if frames:
        return pd.concat(frames, ignore_index=True), used_dates, live_ok
    fallback = _load_latest_cached_gdelt()
    if len(fallback):
        return fallback, ["cached"], False
    return pd.DataFrame(), [], False


def _infer_commodity(text: str) -> str | None:
    t = text.lower()
    rules = [
        (("natural gas", "lng", "cng", "lpg", "gas processing", "gas plant"), "natural_gas"),
        (("crude", "oil", "petrol", "diesel", "fuel", "hormuz", "opec"), "crude_oil"),
        (("steel", "iron ore"), "steel"),
        (("aluminium", "aluminum"), "aluminium"),
        (("copper",), "copper"),
        (("rubber", "tyre", "tire"), "rubber"),
        (("semiconductor", "chip", "microchip"), "semiconductor"),
        (("palladium",), "palladium"),
        (("platinum",), "platinum"),
        (("lithium",), "lithium"),
        (("cobalt",), "cobalt"),
        (("zinc",), "zinc"),
        (("nickel",), "nickel"),
    ]
    for terms, commodity in rules:
        if any(term in t for term in terms):
            return commodity
    return None


def _domain(url: str) -> str:
    try:
        host = urlparse(str(url)).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _event_geo(row: pd.Series) -> str:
    for col in ("ActionGeo_FullName", "Actor1Geo_FullName", "Actor2Geo_FullName"):
        val = str(row.get(col, "") or "").strip()
        if val and val.lower() != "nan":
            return val
    for col in ("ActionGeo_CountryCode", "Actor1CountryCode", "Actor2CountryCode"):
        code = str(row.get(col, "") or "").strip()
        if code and code.lower() != "nan":
            return COUNTRY_NAMES.get(code, code)
    return "Global"


def _event_title(row: pd.Series) -> str:
    a1 = str(row.get("Actor1Name", "") or "").strip()
    a2 = str(row.get("Actor2Name", "") or "").strip()
    if a1.lower() in {"nan", "none", "null"}:
        a1 = ""
    if a2.lower() in {"nan", "none", "null"}:
        a2 = ""
    geo = _event_geo(row)
    etype = str(row.get("taxonomy_type", "event")).replace("_", " ").title()
    if a1 and a2 and a2.lower() != "nan":
        return f"{etype}: {a1.title()} / {a2.title()} in {geo}"
    if a1 and a1.lower() != "nan":
        return f"{etype}: {a1.title()} in {geo}"
    return f"{etype} in {geo}"


def _row_text(row: pd.Series) -> str:
    return " ".join(
        str(row.get(col, "") or "")
        for col in [
            "Actor1Name", "Actor2Name", "ActionGeo_FullName",
            "Actor1Geo_FullName", "Actor2Geo_FullName", "SOURCEURL",
        ]
    ).lower()


def _source_signal_text(row: pd.Series) -> str:
    """Convert a source URL into headline-like words for GDELT quality checks."""
    url = str(row.get("SOURCEURL", "") or "")
    try:
        parsed = urlparse(url)
        parts = [parsed.netloc, parsed.path, parsed.query]
        text = " ".join(parts)
    except Exception:
        text = url
    text = unquote(text)
    text = re.sub(r"[_/\\.\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.lower().strip()


def _source_headline(row: pd.Series) -> str:
    """Build a readable headline from the article URL when GDELT has no title."""
    url = str(row.get("SOURCEURL", "") or "")
    try:
        path = unquote(urlparse(url).path or "")
    except Exception:
        path = url
    stop = {
        "news", "world", "nation", "national", "general", "article", "articles",
        "articleshow", "story", "category", "politics", "business", "cna",
        "html", "ece", "htm", "php", "index",
    }
    best_words: list[str] = []
    for segment in reversed([s for s in path.split("/") if s.strip()]):
        segment = re.sub(r"\.(html?|ece|php)$", "", segment, flags=re.I)
        words = [
            w for w in re.split(r"[^A-Za-z0-9]+", segment.lower())
            if w and not w.isdigit() and not re.fullmatch(r"\d{5,}", w)
            and not re.fullmatch(r"(?=.*\d)[a-f0-9]{4,}", w)
            and w not in stop
        ]
        if len(words) > len(best_words):
            best_words = words
        if len(words) >= 5:
            break
    if len(best_words) < 4:
        return ""
    acronyms = {"us": "US", "uk": "UK", "uae": "UAE", "rbi": "RBI", "gst": "GST"}
    pretty = [acronyms.get(w, w.capitalize()) for w in best_words[:16]]
    return " ".join(pretty)


def _clean_text(text: str) -> str:
    text = unquote(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _trusted_source_name(source: str, url: str = "") -> str:
    source = _clean_text(source)
    host = _domain(url)
    if host in TRUSTED_NEWS_DOMAINS:
        return TRUSTED_NEWS_DOMAINS[host]
    return source or host or "public news"


def _curated_source_allowed(source: str) -> bool:
    s = str(source or "").lower()
    return any(term in s for term in CURATED_SOURCE_ALLOW_TERMS)


def _curated_article_low_signal(title: str) -> bool:
    t = str(title or "").lower()
    return any(term in t for term in CURATED_LOW_SIGNAL_TERMS)


def _google_news_link(link: str) -> str:
    # Google News RSS links are often redirect URLs. Keep them if no direct URL
    # is present; the source label still tells the operator where it came from.
    return str(link or "").strip()


def _parse_pubdate(value: str) -> datetime:
    try:
        parsed = parsedate_to_datetime(str(value or ""))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo("Asia/Kolkata") if ZoneInfo else None)
        return parsed.replace(tzinfo=None)
    except Exception:
        return india_now().replace(tzinfo=None)


def _fetch_curated_news(progress: Progress | None = None) -> list[dict]:
    """Fetch targeted Google News RSS results for Indian auto/business coverage."""
    articles: list[dict] = []
    seen: set[str] = set()
    headers = {"User-Agent": "Mozilla/5.0 MSIL-Supply-Chain-Intelligence/1.0"}
    for query in CURATED_NEWS_QUERIES:
        url = (
            "https://news.google.com/rss/search?"
            f"q={quote_plus(query + ' when:7d')}&hl=en-IN&gl=IN&ceid=IN:en"
        )
        try:
            _emit(progress, f"Checking curated news search: {query[:54]}...")
            resp = requests.get(url, timeout=20, headers=headers)
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception as exc:
            _emit(progress, f"Curated news search failed for '{query[:36]}' ({type(exc).__name__}).")
            continue
        for item in root.findall(".//item"):
            title = _clean_text(item.findtext("title", ""))
            link = _google_news_link(item.findtext("link", ""))
            description = _clean_text(item.findtext("description", ""))
            pub_date = _parse_pubdate(item.findtext("pubDate", ""))
            source_el = item.find("source")
            source = _trusted_source_name(source_el.text if source_el is not None else "", link)
            if not _curated_source_allowed(source):
                continue
            if _curated_article_low_signal(title):
                continue
            key = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
            if not title or key in seen:
                continue
            seen.add(key)
            articles.append({
                "title": title,
                "source": source,
                "source_url": link,
                "description": description,
                "published_at": pub_date,
                "query": query,
            })
    return articles


def _infer_event_type_from_text(text: str, fallback: str = "other") -> str:
    t = f" {str(text or '').lower()} "
    if _curated_article_low_signal(t):
        return "other"
    if any(x in t for x in [" e20 ", "ethanol", "ethanol-blended", "ethanol blended", "blended petrol", "biofuel"]):
        return "government_policy_domestic"
    if any(x in t for x in ["el nino", "el niño", " enso "]):
        return "agricultural_weather_domestic"
    if (
        any(x in t for x in ["fire", "blaze", "explosion", "blast"])
        and any(x in t for x in ["refinery", "petrochemical", "chemical plant", "factory", "plant"])
        and not any(x in t for x in ["missile", "drone", "attack", "war", "strike", "strikes"])
    ):
        return "infrastructure_failure"
    if (
        any(x in t for x in ["ukraine", "ukrainian", "russia", "russian", "yemen", "red sea"])
        and any(x in t for x in ["strike", "strikes", "hit", "hits", "drone", "drones", "missile", "attack", "attacks", "war"])
    ):
        return "armed_conflict"
    if any(x in t for x in ["rare earth", "export control", "export ban", "tariff", "import duty", "customs duty"]):
        return "sanctions_export_control"
    if "sanction" in t and any(x in t for x in [
        " oil ", " crude ", " fuel ", "rare earth", "semiconductor", " chip ",
        "steel", "aluminium", "aluminum", "battery", "automotive", " auto ",
        " vehicle", "supplier", "export", "import", "trade", "iran", "russia",
    ]):
        return "sanctions_export_control"
    if any(x in t for x in ["hormuz", "brent", "crude", "oil price", "petrol", "diesel", "fuel price", "opec"]):
        return "commodity_price_shock"
    if any(x in t for x in ["semiconductor", "chip shortage", "microchip", "tsmc"]):
        return "technology_shortage"
    # Use token-aware matching here: raw substring matching makes "reports"
    # look like "port" and wrongly turns normal sales headlines into
    # logistics disruptions.
    if _text_has_any(t, {"port", "ports", "shipping", "freight", "container", "truck", "rail", "logistics"}):
        return "logistics_disruption"
    if any(x in t for x in ["gst", "tax", "cess", "subsidy", "scrappage", "policy", "regulation"]):
        return "regulatory_tax_change"
    if any(x in t for x in ["repo rate", "rbi", "interest rate", "auto loan", "nbfc", "credit"]):
        return "financial_credit_shock"
    if any(x in t for x in ["war", "missile", "drone strike", "airstrike", "conflict", "ceasefire"]):
        return "armed_conflict"
    if any(x in t for x in ["strike", "union", "workers", "labour", "labor"]):
        return "labor_disruption"
    if any(x in t for x in ["flood", "cyclone", "earthquake"]):
        return "natural_disaster"
    if any(x in t for x in ["drought", "monsoon", "kharif", "rabi", "rainfall deficit", "below-normal monsoon", "below normal monsoon"]):
        return "agricultural_weather_domestic"
    if any(x in t for x in ["hyundai", "tata motors", "mahindra", "kia", "toyota", "honda", "mg motor"]):
        return "competitor_market_event"
    if any(x in t for x in ["maruti", "suzuki", "msil"]):
        return "company_specific_event"
    return fallback


def _infer_geography_from_text(text: str, fallback: str = "Global") -> str:
    t = f" {str(text or '').lower()} "
    if "rare earth" in t and "china" in t:
        return "China"
    if any(x in t for x in [" rs ", " rupee", " rupees", " inr ", "₹"]):
        return "India"
    checks = [
        (("china", "beijing", "shanghai", "tianjin"), "China"),
        (("taiwan", "tsmc"), "Taiwan"),
        (("iran", "hormuz", "middle east", "strait of hormuz"), "Middle East"),
        (("russia", "ukraine", "moscow", "kyiv"), "Russia"),
        (("red sea", "suez", "houthi"), "Red Sea"),
        (("japan", "tokyo", "suzuki motor"), "Japan"),
        (("india", "delhi", "gurugram", "manesar", "kharkhoda", "hansalpur", "gujarat", "haryana"), "India"),
        (("south korea", "korea"), "South Korea"),
    ]
    for terms, geo in checks:
        if any(term in t for term in terms):
            return geo
    return fallback or "Global"


def _article_is_company_watchlist(text: str) -> bool:
    t = f" {str(text or '').lower()} "
    company_terms = ["maruti", "suzuki", "msil"]
    product_terms = [
        "price hike", "costlier", "variant", "facelift", "launch", "range",
        "feature", "booking", "sales", "share price", "stock rises",
        "price", "prices", "increased", "coming", "what to expect",
        "manufacturing labs", "establish", "variant-wise", "mileage",
        "colours", "images", "reviews", "specs", "stock", "nifty auto",
    ]
    shock_terms = [
        "shutdown", "strike", "supply", "shortage", "fire", "recall",
        "export control", "rare earth", "semiconductor", "port", "logistics",
    ]
    return any(x in t for x in company_terms) and any(x in t for x in product_terms) and not any(x in t for x in shock_terms)


def _text_has_any(text: str, terms: Iterable[str]) -> bool:
    haystack = f" {str(text or '').lower()} "
    for term in terms:
        term = str(term or "").strip().lower()
        if not term:
            continue
        if " " in term:
            if term in haystack:
                return True
        elif re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", haystack):
            return True
    return False


def _material_quant_signal(text: str, event_type: str) -> bool:
    """True when a headline contains enough mechanism to attach a rupee estimate.

    Daily intelligence should still show weak/strategic signals as watchlist,
    but the front page must not put big numbers on generic market or diplomacy
    stories. Quantification is reserved for direct material, logistics, policy,
    demand, credit, or company-operational mechanisms.
    """
    t = f" {str(text or '').lower()} "
    if _curated_article_low_signal(t):
        return False

    operational_terms = {
        "auto", "automotive", "vehicle", "car", "passenger vehicle", "msil",
        "maruti", "suzuki", "supplier", "plant", "factory", "production",
        "shutdown", "halt", "recall", "fire", "shortage", "supply disruption",
        "port", "shipping", "freight", "container", "rail", "truck", "route",
        "hormuz", "red sea", "suez", "blockade", "oil refinery", "refinery",
        "rare earth", "semiconductor", "chip", "critical mineral", "magnet",
        "steel", "aluminium", "aluminum", "copper", "rubber", "battery",
        "crude", "oil", "petrol", "diesel", "fuel", "natural gas", "lng", "cng",
    }
    movement_terms = {
        "rise", "rises", "rose", "rising", "surge", "surged", "surges",
        "jump", "jumps", "hike", "hiked", "increase", "increased", "higher",
        "elevated", "fall", "falls", "fell", "falling", "drop", "drops",
        "dropped", "decline", "declines", "declined", "eases", "eased",
        "weak", "slump", "slumps", "slumped", "erases", "volatile",
        "disrupted", "disruption", "closure", "closed", "cuts", "cut",
        "shortage", "shortages", "export controls", "export ban",
    }
    policy_auto_terms = {
        "gst on cars", "gst on vehicles", "car tax", "vehicle tax", "auto tax",
        "automobile gst", "ev subsidy", "scrappage", "cess", "import duty",
        "customs duty", "tariff", "vehicle registration", "road tax",
        "income tax", "salary tax",
    }
    credit_terms = {
        "repo rate", "rate cut", "rate hike", "interest rate", "basis points",
        "bps", "auto loan", "vehicle loan", "car loan", "emi", "nbfc",
        "consumer credit",
    }
    company_operational_terms = {
        "shutdown", "halt", "halts", "strike", "fire", "recall", "shortage",
        "supply disruption", "production cut", "production halt", "plant",
        "factory", "quality issue", "sensor issue",
    }

    if event_type in {"company_specific_event", "competitor_market_event"}:
        return _text_has_any(t, company_operational_terms)
    if event_type == "regulatory_tax_change":
        return _text_has_any(t, policy_auto_terms) or (
            _text_has_any(t, {"gst", "tax", "duty", "tariff", "subsidy"})
            and _text_has_any(t, {"auto", "automobile", "vehicle", "car", "ev"})
        )
    if event_type == "financial_credit_shock":
        return _text_has_any(t, credit_terms)
    if event_type == "sanctions_export_control":
        trade_control_signal = _text_has_any(t, {
            "rare earth", "export control", "export controls", "export ban",
            "import ban", "import duty", "tariff", "customs duty", "embargo",
            "restriction", "restrictions", "sanction", "sanctions",
        })
        material_signal = _text_has_any(t, {
            "rare earth", "semiconductor", "chip", "critical mineral", "magnet",
            "battery", "oil", "crude", "fuel", "steel", "aluminium", "aluminum",
            "rubber", "auto", "automotive", "supplier", "supply chain",
        })
        return trade_control_signal and material_signal
    if event_type == "commodity_price_shock":
        return _text_has_any(t, operational_terms) and (
            _text_has_any(t, movement_terms)
            or _text_has_any(t, {"hormuz", "red sea", "suez", "opec", "war", "conflict"})
        )
    if event_type in {"logistics_disruption", "labor_disruption", "armed_conflict"}:
        return _text_has_any(t, operational_terms) and _text_has_any(t, movement_terms | {
            "war", "conflict", "attack", "strike", "strikes", "drone", "missile",
            "blockade", "shutdown", "halt", "workers", "union",
        })
    if event_type == "natural_disaster":
        return _text_has_any(t, operational_terms)
    return False


def _article_to_event(article: dict, *, weekly: bool = False) -> dict | None:
    title = _clean_text(article.get("title", ""))
    if not title:
        return None
    source = article.get("source", "public news")
    description = article.get("description", "")
    text = f"{title} {description} {source}"
    fallback_type = "company_specific_event" if any(x in text.lower() for x in ["maruti", "suzuki", "msil"]) else "other"
    event_type = _infer_event_type_from_text(text, fallback_type)
    if event_type == "other":
        return None
    geography = _infer_geography_from_text(text, "India" if "india" in text.lower() else "Global")
    commodity = _infer_commodity(text) or ""
    if "rare earth" in text.lower() and not commodity:
        # The current public KG has no rare-earth node. Semiconductor/EV electronics
        # is the closest operational proxy until a rare-earth magnet material node is added.
        commodity = "semiconductor"
    event_date = article.get("published_at", india_now()).strftime("%Y-%m-%d")
    event_dict = {
        "event_description": title,
        "event_type": event_type,
        "affected_geography": geography,
        "affected_commodity": commodity,
        "event_date": event_date,
        "severity": "MEDIUM",
        "expected_duration_weeks": DEFAULT_DURATION.get(event_type, DEFAULT_DURATION["default"]),
    }
    p50 = p90 = units = uplift = 0.0
    rating = "LOW"
    channel = "business_watchlist"
    quantifiable = _material_quant_signal(text, event_type)
    business_watchlist = _article_is_company_watchlist(text) or not quantifiable
    if not business_watchlist:
        try:
            result = score_event(event_dict)
            rating = result.get("overall_risk_rating", "LOW")
            channel = result.get("primary_impact_channel", "watchlist")
            key = result.get("key_numbers", {})
            p50 = float(key.get("revenue_impact_P50_inr_cr", 0) or 0)
            p90 = float(key.get("revenue_impact_P90_inr_cr", 0) or 0)
            units = float(key.get("units_at_risk_P50", 0) or 0)
            uplift = float(key.get("demand_uplift_revenue_inr_cr", 0) or 0)
        except Exception:
            pass
    relevance = 0.74 if source in TRUSTED_NEWS_DOMAINS.values() else 0.62
    if any(x in text.lower() for x in ["maruti", "suzuki", "msil"]):
        relevance += 0.12
    if any(x in text.lower() for x in ["rare earth", "hormuz", "oil", "semiconductor", "gst", "repo", "shipping"]):
        relevance += 0.08
    relevance = min(relevance, 0.95)
    important = quantifiable and ((p50 >= 100 or uplift >= 100) or rating in {"HIGH", "CRITICAL"})
    recommendation = "Important to MSIL" if important else "Watchlist"
    why = (
        "Curated company/market update from a targeted Indian auto/business source; review manually, not treated as quantified supply risk."
        if _article_is_company_watchlist(text) else
        _why_msil(pd.Series(dtype=object), event_dict, relevance, p50, channel, quantifiable=quantifiable, uplift=uplift)
    )
    published = article.get("published_at", india_now())
    return {
        "id": f"curated-{abs(hash(title + source))}",
        "date": published.strftime("%Y%m%d"),
        "title": title,
        "event_type": event_type,
        "geography": geography,
        "commodity": commodity,
        "topic_key": _article_topic_key(title, event_dict),
        "severity": event_dict["severity"],
        "duration_weeks": event_dict["expected_duration_weeks"],
        "msil_relevance_score": round(relevance, 3),
        "recommendation": recommendation,
        "system_selected": important,
        "rating": rating,
        "channel": channel,
        "p50_revenue_impact_inr_cr": round(p50, 1),
        "p90_revenue_impact_inr_cr": round(p90, 1),
        "opportunity_revenue_inr_cr": round(uplift, 1),
        "impact_quantified": bool(quantifiable and (p50 or uplift)),
        "p50_units_at_risk": round(units, 0),
        "num_articles": 1,
        "goldstein": 0.0,
        "source_domain": source,
        "source_url": article.get("source_url", ""),
        "why_msil": why,
        "event_dict": event_dict,
        "source_type": "curated_news",
    }


def _article_topic_key(title: str, event_dict: dict) -> str:
    text = str(title or "").lower()
    if "dzire" in text and "maruti" in text:
        return "maruti_dzire_pricing"
    if "e vitara" in text or "evitara" in text:
        return "maruti_e_vitara"
    if "rare earth" in text:
        return "china_rare_earth_export_controls"
    if "hormuz" in text or ("oil" in text and "iran" in text):
        return "iran_israel_hormuz_risk"
    if "repo" in text or "rbi" in text or "auto loan" in text:
        return "india_credit_auto_demand"
    if "gst" in text or "tax" in text:
        return "india_auto_tax_policy"
    if "semiconductor" in text or "chip" in text:
        return "semiconductor_supply_risk"
    return f"curated_{event_dict.get('event_type','event')}_{_infer_geography_from_text(text).lower().replace(' ', '_')}"


def _rank_curated_articles(articles: list[dict], *, previous_only: bool = False) -> list[dict]:
    rows: list[dict] = []
    yesterday = (india_now() - timedelta(days=1)).date()
    for article in articles:
        published = article.get("published_at", india_now())
        if previous_only and published.date() != yesterday:
            continue
        event = _article_to_event(article)
        if event:
            rows.append(event)
    return rows


def _merge_event_lists(*groups: list[dict], limit: int = 40) -> list[dict]:
    deduped: dict[str, dict] = {}
    for group in groups:
        for row in group:
            key = row.get("topic_key") or row.get("title", "").lower()
            current = deduped.get(key)
            if not current or (
                row.get("system_selected", False),
                row.get("p50_revenue_impact_inr_cr", 0),
                row.get("msil_relevance_score", 0),
                row.get("num_articles", 0),
            ) > (
                current.get("system_selected", False),
                current.get("p50_revenue_impact_inr_cr", 0),
                current.get("msil_relevance_score", 0),
                current.get("num_articles", 0),
            ):
                deduped[key] = row
    rows = list(deduped.values())
    rows.sort(
        key=lambda r: (
            r.get("system_selected", False),
            r.get("p50_revenue_impact_inr_cr", 0),
            r.get("msil_relevance_score", 0),
            r.get("num_articles", 0),
        ),
        reverse=True,
    )
    return rows[:limit]


def _topic_key(row: pd.Series, event_dict: dict) -> str:
    """Cluster article rows into one management-level activity."""
    src = _source_signal_text(row)
    geo = _broad_geo(event_dict.get("affected_geography", "Global")).lower()
    commodity = event_dict.get("affected_commodity") or ""
    etype = event_dict.get("event_type", "other")

    if "rare earth" in src:
        return "china_rare_earth_export_controls"
    if "blockade" in src and "iran" in src and "port" in src:
        return "iran_ports_blockade"
    if "hormuz" in src or ("iran" in src and "israel" in src):
        return "iran_israel_hormuz_risk"
    if "iran" in src and any(x in src for x in ["threat", "hit", "strike", "ceasefire", "deal"]):
        return "iran_us_israel_tensions"
    if "red sea" in src or "houthi" in src or "suez" in src:
        return "red_sea_suez_shipping_risk"
    if ("warning shots" in src or "warship" in src) and any(x in src for x in ["ship", "yacht", "channel"]):
        return "russia_maritime_warning_shots"
    if "oil refinery" in src or "refinery" in src:
        return "russia_ukraine_energy_infrastructure"
    ukraine_signal = any(x in src for x in ["ukraine", "kharkiv", "kyiv", "sumy", "crimea", "donbass", "zelenskiy"]) or geo == "ukraine"
    if ukraine_signal and any(x in src for x in ["russia", "russian", "moscow", "drone", "strike", "attack", "war"]):
        return "russia_ukraine_war"
    if any(x in src for x in ["semiconductor", "chip", "fab", "tsmc"]):
        return "semiconductor_supply_risk"
    if any(x in src for x in ["gst", "tax", "tariff", "duty", "subsidy", "repo", "rbi"]):
        return f"india_policy_{etype}"
    if any(x in src for x in ["port", "shipping", "freight", "truck", "rail", "blockade"]):
        return f"logistics_{geo}"
    if commodity:
        return f"commodity_{commodity}_{geo}"
    return f"{etype}_{geo}"


def _daily_intelligence_context(row: pd.Series) -> bool:
    """Keep daily digest rows close to automotive/MSIL decision relevance."""
    text = _row_text(row)
    source_text = _source_signal_text(row)
    etype = str(row.get("taxonomy_type", ""))
    operational_terms = {
        "auto industry", "automotive", "vehicle production", "vehicle sales",
        "passenger vehicle", "car sales", "factory", "plant", "production",
        "supplier", "supply", "shipment", "shipping", "port", "freight", "rail",
        "semiconductor", "chip", "steel", "aluminium", "aluminum", "copper",
        "crude", "oil", "gas", "lng", "cng", "lpg", "rubber", "battery",
        "tariff", "sanction", "export", "import", "strike", "logistics",
        "gst", "repo", "rbi", "interest rate", "vehicle tax", "auto tax",
        "car tax", "income tax", "fuel tax", "excise duty", "customs duty",
        "import duty", "export duty", "subsidy", "electric vehicle",
        "flood", "cyclone", "earthquake", "monsoon", "drought",
    }
    strategic_terms = {
        "russia", "ukraine", "iran", "israel", "hormuz", "red sea", "suez",
        "china", "taiwan", "pakistan", "border", "missile", "war", "military",
        "sanction", "export control", "opec", "middle east",
    }
    low_signal_terms = {
        "celebrity", "film", "movie", "sports", "election rally", "crime",
        "murder", "court", "police station", "meteorological department",
        "liquor", "spirit liquor",
        "car crash", "vehicle crash", "road accident", "crashes into",
        "case filed against driver", "manga", "anime", "fandom",
        "burglary", "burglar", "burglars", "thieves", "stolen",
        "cash and valuables", "vacant house", "trial scheduled", "lawsuit",
        "college", "public universities", "pilgrims", "yatra",
        "travel declines", "aussie trips", "artificial intelligence",
        "open weight ai model", "humanoid robotics", "ai barista",
        "summer davos", "matrix robotics", "ammonia gas leak", "seafood unit",
        "school enrolment", "bandits", "religious conversion", "prayer",
        "axe attack", "land dispute", "pankaj tripathi", "telegram ban",
        "neet", "retest", "rss office", "arson attacks", "sentenced",
        "brahmos", "pilgrims cross", "kailash mansarovar",
        "admissions open", "programmes", "institute",
        "foreign donations", "fcra", "downed us pilot", "jellyfish",
        "constructive stable bilateral ties", "bilateral ties to enhance trust",
        "war powers resolution", "seeking to limit trump iran war powers",
        "nuclear inspections clouds work", "war ending deal", "warning shots british yacht",
        "dragging nato into direct conflict", "prince group", "assets seized",
        "relationship could become world",
        "vehicle theft", "theft gang", "inter state vehicle theft",
        "inter-state vehicle theft", "police arrest", "police arrests",
        "arrest member", "arrested member", "stolen vehicle", "stolen car",
        "car theft", "car thief", "robbery", "robbers", "crime branch",
        "criminal gang",
        "how to prepare your car", "essential diy checks", "diy checks",
        "monsoon: essential", "on road price in", "price in kalka",
        "assam state budget", "higher devolution", "tax net widening",
        "tactical suv", "warship paint", "submarine-themed", "off-road tyres",
        "rebrands itself as", "on road price",
        "mileage drop", "owners report", "survey - business standard",
        "sanitation workers", "sanitation worker", "recruitment talks fail",
        "looting and burning tyres", "foreigner intimidation",
        "police defuse incidents", "security patrols",
    }

    def has_any(terms: Iterable[str], haystack: str = text) -> bool:
        for term in terms:
            term = term.strip().lower()
            if not term:
                continue
            if " " in term:
                if term in haystack:
                    return True
            elif re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", haystack):
                return True
        return False

    if has_any(low_signal_terms) or has_any(low_signal_terms, source_text):
        return False

    if etype == "armed_conflict":
        # GDELT often tags unrelated travel, crime, or technology articles as
        # conflict when actors/countries are mentioned. For the daily digest,
        # require the source path itself to tie the event to a strategic
        # corridor or operational chokepoint, not just a local assault/crime.
        conflict_hotspot_terms = {
            "ukraine", "russia", "russian", "iran", "iranian", "israel",
            "israeli", "gaza", "taiwan", "houthi", "red sea", "suez",
            "hormuz", "kharkiv", "kyiv", "zelenskiy",
        }
        conflict_action_terms = {
            "war", "conflict", "attack", "attacks", "strike", "strikes",
            "drone", "drones", "missile", "missiles", "military",
            "warning shots", "shelling", "bombing", "invasion", "airstrike",
            "ceasefire", "threatens", "hit", "fired",
        }
        operational_chokepoint_terms = {
            "oil refinery", "refinery", "shipping", "port", "freight",
            "blockade", "warship", "canal", "factory", "plant", "supplier",
            "semiconductor", "chip", "border escalation",
        }
        return (
            has_any(conflict_hotspot_terms, source_text)
            and has_any(conflict_action_terms, source_text)
            and has_any(operational_chokepoint_terms, source_text)
        ) or has_any({"red sea", "suez", "hormuz", "oil refinery", "refinery", "blockade"}, source_text)

    if etype == "sanctions_export_control":
        trade_policy_terms = {
            "export control", "export controls", "export ban", "import ban",
            "export", "import", "tariff", "duty",
            "customs", "embargo", "restriction", "restrictions",
            "trade", "semiconductor", "chip", "rare earth", "critical mineral",
            "oil refinery", "refinery", "supply chain", "auto", "automotive",
            "supplier", "battery", "magnet",
        }
        return (
            has_any({"export", "import", "tariff", "duty", "customs", "embargo", "restriction", "trade", "sanction", "sanctions"}, source_text)
            and has_any(trade_policy_terms, source_text)
        ) or (
            has_any({"export", "import", "tariff", "duty", "customs", "embargo", "restriction", "trade", "sanction", "sanctions"})
            and has_any(trade_policy_terms)
        )

    if etype in {"labor_disruption", "logistics_disruption"}:
        disruption_terms = {
            "strike", "workers", "union", "shutdown", "plant", "factory",
            "blockade", "protest", "port", "shipping", "freight", "truck",
            "rail", "route", "canal", "suez", "red sea", "hormuz",
        }
        return has_any(disruption_terms, source_text) or has_any(disruption_terms)

    if etype == "currency_macro_shock":
        currency_terms = {
            "rupee", "inr", "usd", "dollar", "yen", "jpy", "forex", "currency",
            "exchange rate", "depreciation", "appreciation", "rbi", "repo",
            "interest rate", "basis points", "bps", "inflation", "cpi",
            "auto loan", "vehicle loan", "nbfc", "credit",
        }
        return has_any(currency_terms, source_text) or has_any(currency_terms)

    if has_any(operational_terms):
        return True
    if etype in {"sanctions_export_control"}:
        return has_any(strategic_terms)
    return False


def _broad_geo(geo: str) -> str:
    parts = [p.strip() for p in str(geo or "").split(",") if p.strip()]
    if not parts:
        return "Global"
    return parts[-1]


def _severity_from_goldstein(value) -> str:
    try:
        g = abs(float(value))
    except Exception:
        g = 0.0
    if g >= 8:
        return "CRITICAL"
    if g >= 5:
        return "HIGH"
    if g >= 3:
        return "MEDIUM"
    return "LOW"


def _build_event_dict(row: pd.Series) -> dict:
    text = " ".join(
        str(row.get(c, "") or "")
        for c in ["Actor1Name", "Actor2Name", "ActionGeo_FullName", "SOURCEURL"]
    )
    etype = str(row.get("taxonomy_type", "other"))
    sql_date = str(row.get("SQLDATE", "") or "")
    if len(sql_date) == 8 and sql_date.isdigit():
        event_date = f"{sql_date[:4]}-{sql_date[4:6]}-{sql_date[6:8]}"
    else:
        event_date = (india_now() - timedelta(days=1)).strftime("%Y-%m-%d")
    return {
        "event_description": _event_title(row),
        "event_type": etype,
        "affected_geography": _event_geo(row),
        "affected_commodity": _infer_commodity(text),
        "event_date": event_date,
        "severity": _severity_from_goldstein(row.get("GoldsteinScale", 0)),
        "expected_duration_weeks": DEFAULT_DURATION.get(etype, DEFAULT_DURATION["default"]),
    }


def _headline_corrected_event_dict(row: pd.Series, event_dict: dict, headline: str) -> dict:
    """Use article headline/path text to correct noisy GDELT actor/event coding."""
    if not headline:
        return event_dict
    text = f"{headline} {_source_signal_text(row)}"
    corrected = dict(event_dict)
    corrected["event_description"] = headline
    corrected["event_type"] = _infer_event_type_from_text(text, corrected.get("event_type", "other"))
    corrected["affected_geography"] = _infer_geography_from_text(text, corrected.get("affected_geography", "Global"))
    commodity = _infer_commodity(text)
    if "rare earth" in text.lower() and not commodity:
        commodity = "semiconductor"
    if commodity:
        corrected["affected_commodity"] = commodity
    return corrected


def _rank_events(df: pd.DataFrame, max_events: int = 40) -> list[dict]:
    if df.empty:
        return []
    relevant = filter_relevant_events(df, threshold=0.42, require_business_context=False)
    if relevant.empty:
        return []
    relevant = relevant[relevant.apply(_daily_intelligence_context, axis=1)].copy()
    if relevant.empty:
        return []
    dedupe_cols = [
        c for c in [
            "SQLDATE", "EventCode", "ActionGeo_CountryCode", "taxonomy_type",
            "Actor1Name", "Actor2Name", "ActionGeo_FullName",
        ]
        if c in relevant.columns
    ]
    if dedupe_cols:
        relevant = relevant.drop_duplicates(subset=dedupe_cols)
    rows = []
    for idx, row in relevant.head(max_events).iterrows():
        event_dict = _build_event_dict(row)
        headline = _source_headline(row)
        event_dict = _headline_corrected_event_dict(row, event_dict, headline)
        display_title = headline or event_dict["event_description"]
        if event_dict.get("event_type") == "other" or _curated_article_low_signal(f"{display_title} {_source_signal_text(row)}"):
            continue
        form_event = dict(event_dict)
        form_event["event_description"] = display_title
        quantifiable = _material_quant_signal(f"{display_title} {_source_signal_text(row)}", event_dict["event_type"])
        p50 = p90 = units = uplift = 0.0
        rating = "LOW"
        channel = "watchlist"
        if quantifiable:
            try:
                result = score_event(event_dict)
                rating = result.get("overall_risk_rating", "LOW")
                channel = result.get("primary_impact_channel", "watchlist")
                key = result.get("key_numbers", {})
                p50 = float(key.get("revenue_impact_P50_inr_cr", 0) or 0)
                p90 = float(key.get("revenue_impact_P90_inr_cr", 0) or 0)
                units = float(key.get("units_at_risk_P50", 0) or 0)
                uplift = float(key.get("demand_uplift_revenue_inr_cr", 0) or 0)
            except Exception:
                pass
        score = float(row.get("msil_relevance_score", 0) or 0)
        important = quantifiable and (p50 >= 100 or uplift >= 100 or (rating in {"HIGH", "CRITICAL"} and p50 > 0))
        watchlist = important or score >= 0.55 or row_has_business_context(row)
        if important:
            recommendation = "Important to MSIL"
        elif watchlist:
            recommendation = "Watchlist"
        else:
            recommendation = "Unlikely material"
        rows.append({
            "id": f"{row.get('GLOBALEVENTID', idx)}-{idx}",
            "date": str(row.get("SQLDATE", "")),
            "title": display_title,
            "event_type": event_dict["event_type"],
            "geography": event_dict["affected_geography"],
            "commodity": event_dict.get("affected_commodity") or "",
            "topic_key": _topic_key(row, event_dict),
            "severity": event_dict["severity"],
            "duration_weeks": event_dict["expected_duration_weeks"],
            "msil_relevance_score": round(score, 3),
            "recommendation": recommendation,
            "system_selected": important,
            "rating": rating,
            "channel": channel,
            "p50_revenue_impact_inr_cr": round(p50, 1),
            "p90_revenue_impact_inr_cr": round(p90, 1),
            "opportunity_revenue_inr_cr": round(uplift, 1),
            "impact_quantified": bool(quantifiable and (p50 or uplift)),
            "p50_units_at_risk": round(units, 0),
            "num_articles": int(row.get("NumArticles", 0) or 0),
            "goldstein": float(row.get("GoldsteinScale", 0) or 0),
            "source_domain": _domain(row.get("SOURCEURL", "")),
            "source_url": str(row.get("SOURCEURL", "") or ""),
            "why_msil": _why_msil(row, event_dict, score, p50, channel, quantifiable=quantifiable, uplift=uplift),
            "event_dict": form_event,
        })
    deduped = {}
    for row in rows:
        key = (row.get("topic_key") or row["event_type"],)
        current = deduped.get(key)
        if not current or (
            row["msil_relevance_score"], row["num_articles"]
        ) > (
            current["msil_relevance_score"], current["num_articles"]
        ):
            deduped[key] = row
    rows = list(deduped.values())
    rows.sort(
        key=lambda r: (
            r["system_selected"],
            r["p50_revenue_impact_inr_cr"],
            r["msil_relevance_score"],
            r["num_articles"],
        ),
        reverse=True,
    )
    return rows


def _why_msil(
    row: pd.Series,
    event_dict: dict,
    score: float,
    p50: float,
    channel: str,
    *,
    quantifiable: bool = True,
    uplift: float = 0.0,
) -> str:
    if not quantifiable:
        return "Relevant public signal retained for review, but not quantified because the headline lacks a direct MSIL material, logistics, policy, demand, credit, or company-operational mechanism."
    if channel == "no_material_impact":
        return "Public signal captured, but scoring found no strong MSIL supply, demand, commodity, or plant linkage."
    if uplift >= 100:
        return f"Potential positive demand/cost opportunity of about Rs.{round(uplift, 1)} Cr in the model; validate assumptions before action."
    if p50 >= 100:
        etype = str(event_dict.get("event_type", "") or "")
        commodity = str(event_dict.get("affected_commodity", "") or "")
        desc = str(event_dict.get("event_description", "") or "").lower()
        if etype == "armed_conflict" and ("natural_gas" in commodity or "natural gas" in desc or "gas plant" in desc):
            return (
                f"Geopolitical strike on gas/energy infrastructure. MSIL relevance is indirect: natural gas and energy markets can affect "
                f"paint-shop/process energy, petrochemical inputs, steel conversion costs, and freight fuel sentiment; modelled {channel.replace('_', ' ')} exposure is about Rs.{round(p50, 1)} Cr."
            )
        return f"Scored as material because the public signal maps to {channel.replace('_', ' ')} exposure above Rs.{round(p50, 1)} Cr."
    if score >= 0.68:
        return "High news relevance across MSIL geographies, supplier countries, commodities, or policy channels."
    if row_has_business_context(row):
        return "Contains auto, supply-chain, logistics, commodity, policy, or supplier context worth human review."
    return "Low direct linkage; included so the operator can override the system if business context is known."


def _fallback_price_series(commodity: str) -> pd.Series:
    path = PROCESSED / "worldbank_pinksheet_msil_focus.csv"
    if not path.exists():
        return pd.Series(dtype=float)
    df = pd.read_csv(path)
    if "price" not in df.columns and "value" in df.columns:
        df = df.rename(columns={"value": "price"})
    base = commodity.split(",")[0].strip().rstrip("*").strip()
    mask = df["commodity"].str.contains(base, case=False, na=False)
    if mask.sum() == 0:
        return pd.Series(dtype=float)
    cdf = df[mask].copy()
    cdf["date"] = pd.to_datetime(cdf["date"], errors="coerce")
    cdf["price"] = pd.to_numeric(cdf["price"], errors="coerce")
    cdf = cdf.dropna(subset=["date", "price"]).sort_values("date")
    return pd.Series(cdf["price"].values, index=cdf["date"])


def _download_market_series(commodity: str, ticker: str | None) -> tuple[pd.Series, str]:
    if ticker:
        try:
            import yfinance as yf
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                hist = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=False)
            if hist is not None and len(hist):
                close = hist["Close"].dropna()
                if isinstance(close, pd.DataFrame):
                    close = close.iloc[:, 0]
                if len(close) >= 20:
                    return close.astype(float), f"live_yfinance:{ticker}"
        except Exception:
            pass
    fallback = _fallback_price_series(commodity)
    if len(fallback):
        return fallback.astype(float), "local_pinksheet_fallback"
    return pd.Series(dtype=float), "unavailable"


def _forecast_from_series(series: pd.Series, periods: int, freq: str, start_date: datetime) -> pd.DataFrame:
    if series.empty:
        return pd.DataFrame()
    s = series.dropna().astype(float)
    current = float(s.iloc[-1])
    returns = s.pct_change().dropna()
    if len(s) >= 90:
        trend_periods = 63
    else:
        trend_periods = min(max(len(s) - 1, 1), 6)
    try:
        trend = (float(s.iloc[-1]) / float(s.iloc[-trend_periods]) - 1.0) / max(trend_periods, 1)
    except Exception:
        trend = 0.0
    if freq == "MS":
        step_trend = float(np.clip(trend * 21, -0.08, 0.08))
        step_vol = float(returns.std() * math.sqrt(21)) if len(returns) else 0.05
        dates = pd.date_range(start=start_date, periods=periods, freq="MS")
    else:
        step_trend = float(np.clip(trend, -0.025, 0.025))
        step_vol = float(returns.std()) if len(returns) else 0.015
        dates = pd.date_range(start=start_date, periods=periods, freq="D")
    step_vol = float(np.clip(step_vol, 0.01, 0.20))
    rows = []
    for i, d in enumerate(dates, 1):
        p50 = current * ((1 + step_trend) ** i)
        spread = 1.28 * step_vol * math.sqrt(i)
        p10 = max(p50 * (1 - spread), current * 0.30)
        p90 = p50 * (1 + spread)
        rows.append({
            "forecast_date": d.strftime("%Y-%m-%d"),
            "price_p50": round(float(p50), 4),
            "price_p10": round(float(p10), 4),
            "price_p90": round(float(p90), 4),
        })
    return pd.DataFrame(rows)


def _refresh_commodity_forecasts(progress: Progress | None = None) -> tuple[Path, Path, dict]:
    key = today_key()
    prophet_path = FORECASTS / f"commodity_forecasts_prophet_{key}.csv"
    lstm_path = FORECASTS / f"commodity_forecasts_lstm_{key}.csv"
    if prophet_path.exists() and lstm_path.exists():
        return prophet_path, lstm_path, {"source": "cache", "commodities": []}

    monthly_rows = []
    daily_rows = []
    source_notes = []
    now = india_now()
    for commodity, ticker in COMMODITY_TICKERS.items():
        _emit(progress, f"Refreshing commodity snapshot: {commodity}...")
        series, source = _download_market_series(commodity, ticker)
        source_notes.append({"commodity": commodity, "source": source, "points": int(len(series))})
        forecast = _forecast_from_series(series, periods=12, freq="MS", start_date=now + timedelta(days=30))
        if not forecast.empty:
            forecast.insert(1, "commodity", commodity)
            forecast["model"] = source
            monthly_rows.append(forecast)

    for short_name, commodity in LSTM_COMMODITIES.items():
        series, source = _download_market_series(commodity, COMMODITY_TICKERS.get(commodity))
        forecast = _forecast_from_series(series, periods=28, freq="D", start_date=now + timedelta(days=1))
        if not forecast.empty:
            forecast.insert(0, "commodity", short_name)
            forecast["model"] = source.replace("live_yfinance", "live_trend")
            daily_rows.append(forecast[["commodity", "forecast_date", "price_p50", "price_p10", "price_p90", "model"]])

    if monthly_rows:
        pd.concat(monthly_rows, ignore_index=True)[
            ["forecast_date", "commodity", "price_p50", "price_p10", "price_p90", "model"]
        ].to_csv(prophet_path, index=False)
    else:
        latest = sorted(FORECASTS.glob("commodity_forecasts_prophet_*.csv"))
        if latest:
            pd.read_csv(latest[-1]).to_csv(prophet_path, index=False)

    if daily_rows:
        pd.concat(daily_rows, ignore_index=True).to_csv(lstm_path, index=False)
    else:
        latest = sorted(FORECASTS.glob("commodity_forecasts_lstm_*.csv"))
        if latest:
            pd.read_csv(latest[-1]).to_csv(lstm_path, index=False)

    return prophet_path, lstm_path, {"source": "refreshed", "commodities": source_notes}


def _refresh_risk_outlook(progress: Progress | None = None) -> Path:
    _emit(progress, "Recomputing 12-week outlook from latest forecast files...")
    spec = importlib.util.spec_from_file_location("risk_outlook_live", SCRIPTS / "35_risk_outlook.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)

    outlook = module.generate_outlook(n_weeks=12)
    out = FORECASTS / f"risk_outlook_{today_key()}.json"
    out.write_text(json.dumps(outlook, indent=2), encoding="utf-8")
    return out


def _refresh_news_and_alerts(progress: Progress | None = None) -> tuple[Path, Path, dict]:
    _emit(progress, "Fetching previous-day and last-7-days public event feed...")
    last7, dates, live_ok = _fetch_recent_gdelt(7, progress)
    curated_articles = _fetch_curated_news(progress)
    today = today_key()
    yesterday_key = (india_now() - timedelta(days=1)).strftime("%Y%m%d")
    if "SQLDATE" in last7.columns:
        prev_df = last7[last7["SQLDATE"].astype(str) == yesterday_key].copy()
        if prev_df.empty and len(last7):
            latest_sql = sorted(last7["SQLDATE"].dropna().astype(str).unique())[-1]
            prev_df = last7[last7["SQLDATE"].astype(str) == latest_sql].copy()
            previous_label = latest_sql
        else:
            previous_label = yesterday_key
    else:
        prev_df = pd.DataFrame()
        previous_label = "cached"

    _emit(progress, "Scoring candidate events for MSIL relevance and materiality...")
    gdelt_previous = _rank_events(prev_df, max_events=30)
    gdelt_weekly = _rank_events(last7, max_events=50)
    curated_previous = _rank_curated_articles(curated_articles, previous_only=True)
    curated_weekly = _rank_curated_articles(curated_articles, previous_only=False)
    # If the curated feed has no exact previous-day timestamp, still show the
    # highest-quality latest items; Google News often timestamps by crawl time.
    if not curated_previous:
        curated_previous = curated_weekly[:8]
    previous_events = _merge_event_lists(gdelt_previous, curated_previous, limit=30)
    weekly_events = _merge_event_lists(gdelt_weekly, curated_weekly, limit=50)
    daily_json = LIVE_CACHE / f"daily_intelligence_{today}.json"
    payload = {
        "cache_date": today,
        "generated_at": india_now().isoformat(timespec="seconds"),
        "previous_day_label": previous_label,
        "last_7_day_dates": dates,
        "live_fetch_ok": live_ok,
        "previous_day_events": previous_events,
        "last_7_days_events": weekly_events,
        "source": (
            "GDELT public event feed + curated Google News RSS searches"
            if curated_articles else
            ("GDELT public event feed" if live_ok else "cached/fallback public event data")
        ),
        "curated_article_count": len(curated_articles),
        "curated_queries": CURATED_NEWS_QUERIES,
    }
    daily_json.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    alerts = [
        {
            "event_description": e["title"],
            "event_type": e["event_type"],
            "geography": e["geography"],
            "severity": e["severity"],
            "overall_risk_rating": e["rating"],
            "p50_revenue_impact_inr_cr": e["p50_revenue_impact_inr_cr"],
            "p90_revenue_impact_inr_cr": e["p90_revenue_impact_inr_cr"],
            "p50_units_at_risk": e["p50_units_at_risk"],
            "msil_relevance_score": e["msil_relevance_score"],
            "num_articles": e["num_articles"],
            "source_url": e["source_url"],
            "gdelt_event_code": e["id"],
        }
        for e in weekly_events
        if e["system_selected"] and e["event_type"] not in {"other", "unknown"}
    ][:20]
    alerts_json = REPORTS / f"alerts_{india_now().strftime('%Y-%m-%d')}.json"
    alerts_json.write_text(json.dumps(alerts, indent=2), encoding="utf-8")
    return daily_json, alerts_json, payload


def refresh_live_data(force: bool = False, progress: Progress | None = None) -> dict:
    key = today_key()
    if not force and cache_is_fresh(key):
        return get_live_bundle()

    _emit(progress, f"Preparing daily cache for {today_display()}...")
    daily_json, alerts_json, daily_payload = _refresh_news_and_alerts(progress)
    prophet_csv, lstm_csv, commodity_meta = _refresh_commodity_forecasts(progress)
    outlook_json = _refresh_risk_outlook(progress)

    manifest = {
        "cache_date": key,
        "generated_at": india_now().isoformat(timespec="seconds"),
        "daily_intelligence_json": str(daily_json),
        "alerts_json": str(alerts_json),
        "prophet_csv": str(prophet_csv),
        "lstm_csv": str(lstm_csv),
        "risk_outlook_json": str(outlook_json),
        "daily_source": daily_payload.get("source"),
        "live_fetch_ok": daily_payload.get("live_fetch_ok", False),
        "commodity_meta": commodity_meta,
    }
    manifest_path(key).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _emit(progress, "Daily cache ready.")
    return get_live_bundle()


def get_live_bundle(force: bool = False, progress: Progress | None = None) -> dict:
    key = today_key()
    if force or not cache_is_fresh(key):
        if progress is not None or force:
            return refresh_live_data(force=force, progress=progress)

    manifest = load_manifest(key)
    if not manifest:
        # Lightweight fallback: do not hit network unless the caller gave a progress UI.
        latest_manifest = sorted(LIVE_CACHE.glob("live_manifest_*.json"))
        manifest = _resolve_manifest_paths(json.loads(latest_manifest[-1].read_text(encoding="utf-8"))) if latest_manifest else {}

    def _load_json(path: str | None, default):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8")) if path else default
        except Exception:
            return default

    return {
        "manifest": manifest,
        "cache_date": manifest.get("cache_date", key),
        "daily": _load_json(manifest.get("daily_intelligence_json"), {
            "previous_day_events": [],
            "last_7_days_events": [],
            "source": "No daily cache available",
        }),
        "outlook": _load_json(manifest.get("risk_outlook_json"), {}),
        "alerts": _load_json(manifest.get("alerts_json"), []),
        "prophet_csv": manifest.get("prophet_csv"),
        "lstm_csv": manifest.get("lstm_csv"),
    }


def selected_event_to_form(event: dict) -> dict:
    """Return session-state fields to prefill the manual event scorer."""
    ev = event.get("event_dict") or {}
    return {
        "event_description": ev.get("event_description") or event.get("title", ""),
        "_prefill_event_type": ev.get("event_type") or event.get("event_type", ""),
        "_prefill_geography": ev.get("affected_geography") or event.get("geography", ""),
        "_prefill_commodity": ev.get("affected_commodity") or event.get("commodity", ""),
        "_prefill_severity": ev.get("severity") or event.get("severity", "MEDIUM"),
        "_prefill_duration_weeks": ev.get("expected_duration_weeks") or event.get("duration_weeks", 8),
    }
