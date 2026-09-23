"""
Trains a Facebook Prophet model for each MSIL-focus commodity using World Bank
Pink Sheet monthly data (2015–2026). Produces 12-month price forecasts with
80% and 95% confidence intervals.

Output: processed/forecasts/commodity_forecasts_prophet_{date}.csv
"""

import pandas as pd
import numpy as np
from prophet import Prophet
import warnings
import json
import os
from datetime import datetime

warnings.filterwarnings('ignore')

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROCESSED = f"{ROOT}/05_Knowledge_Graph/processed"
OUT_DIR = f"{PROCESSED}/forecasts"
os.makedirs(OUT_DIR, exist_ok=True)

# Commodities mapped to exact names in worldbank_pinksheet_msil_focus.csv
# (Steel HRC and PGMs not in focus file — skipped)
TARGET_COMMODITIES = [
    'Crude oil, average',
    'Aluminum',
    'Rubber, TSR20 **',
    'Copper',
    'Zinc',
    'Nickel',
    'Lead',
    'Natural gas, US',
    'Iron ore, cfr spot',   # proxy for steel input costs
]


def train_prophet(df_commodity: pd.DataFrame, commodity_name: str,
                  periods: int = 12) -> pd.DataFrame:
    """
    Train Prophet on one commodity time series. Returns forecast dataframe.
    df_commodity must have columns: date (YYYY-MM-DD), price (numeric)
    """
    df_p = df_commodity[['date', 'price']].rename(columns={'date': 'ds', 'price': 'y'})
    df_p['ds'] = pd.to_datetime(df_p['ds'])
    df_p = df_p.dropna().sort_values('ds')

    if len(df_p) < 24:
        print(f"  SKIP {commodity_name}: insufficient data ({len(df_p)} rows)")
        return pd.DataFrame()

    model = Prophet(
        yearly_seasonality=True,
        weekly_seasonality=False,
        daily_seasonality=False,
        interval_width=0.80,
        changepoint_prior_scale=0.15,
    )

    try:
        model.fit(df_p)
    except Exception as e:
        print(f"  FAILED {commodity_name}: {e}")
        return pd.DataFrame()

    future = model.make_future_dataframe(periods=periods, freq='MS')
    forecast = model.predict(future)

    last_actual_date = df_p['ds'].max()
    future_forecast = forecast[forecast['ds'] > last_actual_date].copy()
    future_forecast['commodity'] = commodity_name
    future_forecast['model'] = 'prophet'

    return future_forecast[['ds', 'commodity', 'yhat', 'yhat_lower', 'yhat_upper', 'model']]


def run_all_forecasts():
    df = pd.read_csv(f"{PROCESSED}/worldbank_pinksheet_msil_focus.csv")

    print("Columns:", df.columns.tolist())
    print("Total commodities in file:", df['commodity'].nunique())

    # Column standardisation
    if 'price' not in df.columns and 'value' in df.columns:
        df = df.rename(columns={'value': 'price'})
    if 'date' not in df.columns and 'month' in df.columns:
        df = df.rename(columns={'month': 'date'})

    all_forecasts = []

    for commodity in TARGET_COMMODITIES:
        print(f"\nForecasting: {commodity}")

        mask = df['commodity'] == commodity
        if mask.sum() == 0:
            # Partial match fallback (strip trailing **)
            base = commodity.split(',')[0].strip().rstrip('*').strip()
            mask = df['commodity'].str.contains(base, case=False, na=False)

        if mask.sum() == 0:
            print(f"  NOT FOUND in Pink Sheet: {commodity}")
            continue

        commodity_df = df[mask][['date', 'price']].copy()
        commodity_df['price'] = pd.to_numeric(commodity_df['price'], errors='coerce')
        commodity_df = commodity_df.dropna()

        actual_name = df[mask]['commodity'].iloc[0]
        forecast_df = train_prophet(commodity_df, actual_name)

        if len(forecast_df) > 0:
            all_forecasts.append(forecast_df)
            last_price = commodity_df['price'].iloc[-1]
            p50_12m = forecast_df['yhat'].iloc[-1]
            pct_change = (p50_12m - last_price) / last_price * 100
            print(f"  Current: {last_price:.2f} | 12M P50: {p50_12m:.2f} | Change: {pct_change:+.1f}%")

    if not all_forecasts:
        print("ERROR: No forecasts generated.")
        return pd.DataFrame()

    result = pd.concat(all_forecasts, ignore_index=True)
    result.columns = ['forecast_date', 'commodity', 'price_p50', 'price_p10', 'price_p90', 'model']

    today = datetime.today().strftime('%Y%m%d')
    out_path = f"{OUT_DIR}/commodity_forecasts_prophet_{today}.csv"
    result.to_csv(out_path, index=False)

    print(f"\n{'='*60}")
    print(f"Forecasts saved: {out_path}")
    print(f"Total rows: {len(result)} ({len(all_forecasts)} commodities × 12 months)")

    return result


if __name__ == "__main__":
    result = run_all_forecasts()
    if len(result) > 0:
        print("\n--- 12-MONTH PROPHET FORECAST SUMMARY ---")
        # Show first and last forecast month for each commodity
        for comm in result['commodity'].unique():
            sub = result[result['commodity'] == comm].sort_values('forecast_date')
            r = sub.iloc[-1]
            print(f"  {comm[:35]:<35} | 12M P50: {r['price_p50']:>8.2f} | "
                  f"P10: {r['price_p10']:>8.2f} | P90: {r['price_p90']:>8.2f}")
