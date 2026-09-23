"""
GDELT 1.0 daily event downloader and MSIL-relevance filter.

GDELT 1.0 URL: http://data.gdeltproject.org/events/{YYYYMMDD}.export.CSV.zip
Column schema: GDELT Event Codebook V2.0
               (GDELT 1.0 has 58 columns, same structure as 2.0 but single daily file)

Filters to MSIL-relevant events based on:
- Country codes: IND, JPN, CHN, USA, RUS, IRN, ARE, SAU, KOR, DEU, ZAF, COD, CHL, IDN
- CAMEO event codes of interest (mapped to our 19 taxonomy types)
- NumArticles >= 3 (signal quality filter)
- |GoldsteinScale| >= 2 (significance filter)
"""

import requests
import pandas as pd
import zipfile
import io
import os
import sys
from datetime import datetime, timedelta
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GDELT_OUT = f"{ROOT}/05_Knowledge_Graph/raw_data/gdelt_daily"
os.makedirs(GDELT_OUT, exist_ok=True)

# MSIL-relevant country codes
RELEVANT_COUNTRIES = {
    'IND',  # India (plants, domestic demand)
    'JPN',  # Japan (Suzuki HQ, electronics parts)
    'CHN',  # China (electronics, EV materials)
    'USA',  # USD policy, sanctions
    'RUS',  # Palladium (40% global supply)
    'IRN',  # Oil, Strait of Hormuz
    'ARE',  # UAE (oil transit, MSIL exports)
    'SAU',  # Saudi Arabia (oil)
    'KOR',  # South Korea (electronics, Hyundai)
    'DEU',  # Germany (Bosch, ZF, BASF)
    'ZAF',  # South Africa (platinum, 70% global)
    'COD',  # DRC (cobalt, 60% global)
    'CHL',  # Chile (lithium, largest reserve)
    'IDN',  # Indonesia (nickel, natural rubber)
    'MYS',  # Malaysia (rubber, electronics)
    'THA',  # Thailand (rubber, auto parts hub)
}

# CAMEO code prefixes → our taxonomy mapping (longest prefix wins)
CAMEO_TAXONOMY_MAP = {
    '143': 'labor_disruption',
    '145': 'labor_disruption',
    '171': 'sanctions_export_control',
    '172': 'sanctions_export_control',
    '111': 'government_policy_domestic',
    '112': 'government_policy_domestic',
    '14':  'labor_disruption',
    '17':  'sanctions_export_control',
    '18':  'armed_conflict',
    '19':  'armed_conflict',
    '20':  'armed_conflict',
    '80':  'epidemic_health_domestic',
    '81':  'epidemic_health_domestic',
    '8':   'epidemic_health_domestic',
    '11':  'government_policy_domestic',
    '12':  'government_policy_domestic',
    '13':  'government_policy_domestic',
    '15':  'logistics_disruption',
    '16':  'logistics_disruption',
    '04':  'currency_macro_shock',
    '010': 'company_specific_event',
}

MIN_ARTICLES = 3
MIN_GOLDSTEIN_ABS = 2.0

GDELT_COLUMNS = [
    'GLOBALEVENTID','SQLDATE','MonthYear','Year','FractionDate',
    'Actor1Code','Actor1Name','Actor1CountryCode','Actor1KnownGroupCode',
    'Actor1EthnicCode','Actor1Religion1Code','Actor1Religion2Code',
    'Actor1Type1Code','Actor1Type2Code','Actor1Type3Code',
    'Actor2Code','Actor2Name','Actor2CountryCode','Actor2KnownGroupCode',
    'Actor2EthnicCode','Actor2Religion1Code','Actor2Religion2Code',
    'Actor2Type1Code','Actor2Type2Code','Actor2Type3Code',
    'IsRootEvent','EventCode','EventBaseCode','EventRootCode',
    'QuadClass','GoldsteinScale','NumMentions','NumSources','NumArticles',
    'AvgTone','Actor1Geo_Type','Actor1Geo_FullName','Actor1Geo_CountryCode',
    'Actor1Geo_ADM1Code','Actor1Geo_Lat','Actor1Geo_Long','Actor1Geo_FeatureID',
    'Actor2Geo_Type','Actor2Geo_FullName','Actor2Geo_CountryCode',
    'Actor2Geo_ADM1Code','Actor2Geo_Lat','Actor2Geo_Long','Actor2Geo_FeatureID',
    'ActionGeo_Type','ActionGeo_FullName','ActionGeo_CountryCode',
    'ActionGeo_ADM1Code','ActionGeo_Lat','ActionGeo_Long','ActionGeo_FeatureID',
    'DATEADDED','SOURCEURL'
]

def classify_cameo(code) -> str:
    if pd.isna(code):
        return 'unknown'
    code_str = str(code)
    for prefix in sorted(CAMEO_TAXONOMY_MAP.keys(), key=len, reverse=True):
        if code_str.startswith(prefix):
            return CAMEO_TAXONOMY_MAP[prefix]
    return 'other'

def fetch_gdelt_day(date_str: str) -> pd.DataFrame:
    """Fetch and filter one day of GDELT 1.0 data. date_str = 'YYYYMMDD'"""
    url = f"http://data.gdeltproject.org/events/{date_str}.export.CSV.zip"

    try:
        resp = requests.get(url, timeout=45)
        resp.raise_for_status()
    except Exception as e:
        print(f"  Failed to fetch {date_str}: {e}")
        return pd.DataFrame()

    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
            fname = z.namelist()[0]
            with z.open(fname) as f:
                df = pd.read_csv(f, sep='\t', header=None,
                                 names=GDELT_COLUMNS, dtype=str, low_memory=False)
    except Exception as e:
        print(f"  Failed to parse {date_str}: {e}")
        return pd.DataFrame()

    for col in ['GoldsteinScale', 'NumArticles', 'NumMentions']:
        df[col] = pd.to_numeric(df[col], errors='coerce')

    mask = (
        (
            df['Actor1CountryCode'].isin(RELEVANT_COUNTRIES) |
            df['Actor2CountryCode'].isin(RELEVANT_COUNTRIES) |
            df['ActionGeo_CountryCode'].isin(RELEVANT_COUNTRIES)
        ) &
        (df['NumArticles'] >= MIN_ARTICLES) &
        (df['GoldsteinScale'].abs() >= MIN_GOLDSTEIN_ABS)
    )

    filtered = df[mask].copy()
    filtered['taxonomy_type'] = filtered['EventCode'].apply(classify_cameo)

    return filtered

def download_recent_days(n_days: int = 30, output_file: str = None):
    """Download last N days of GDELT data."""
    if output_file is None:
        output_file = f"{GDELT_OUT}/gdelt_recent_{n_days}days.csv"

    frames = []
    today = datetime.today()

    for i in range(n_days, 0, -1):
        day = today - timedelta(days=i)
        date_str = day.strftime('%Y%m%d')
        print(f"Fetching {date_str}...", end=' ', flush=True)
        df = fetch_gdelt_day(date_str)
        if len(df) > 0:
            frames.append(df)
            print(f"{len(df)} events")
        else:
            print("no data")
        time.sleep(0.3)

    if frames:
        result = pd.concat(frames, ignore_index=True)
        result.to_csv(output_file, index=False)
        print(f"\nSaved {len(result)} events to {output_file}")
        print(f"Date range: {result['SQLDATE'].min()} to {result['SQLDATE'].max()}")
        print(f"\nTaxonomy breakdown:")
        print(result['taxonomy_type'].value_counts().head(10).to_string())
        return result
    else:
        print("No data fetched.")
        return pd.DataFrame()

if __name__ == "__main__":
    df = download_recent_days(n_days=30)
    print(f"\nTop 10 events by NumArticles:")
    if len(df) > 0:
        top = df.nlargest(10, 'NumArticles')[['SQLDATE','Actor1Name','Actor2Name',
                                              'EventCode','taxonomy_type','NumArticles',
                                              'GoldsteinScale','SOURCEURL']]
        print(top.to_string(index=False))
