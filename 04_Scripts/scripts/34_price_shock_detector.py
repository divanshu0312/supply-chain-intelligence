"""
Detects commodities where the 12-month Prophet forecast P90 exceeds
the historical maximum 12-month move — flagging early warning of potential shocks.

Also detects when the LSTM 4-week trajectory is accelerating
(week-4 price > week-2 price by more than 5% absolute move).

Output: processed/forecasts/price_shock_warnings_{date}.json
"""

import pandas as pd
import numpy as np
import json
import os
import glob
from datetime import datetime

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PROCESSED = f"{ROOT}/05_Knowledge_Graph/processed"
FORECASTS = f"{PROCESSED}/forecasts"


def compute_historical_max_move(pinksheet_path: str, commodity: str, months: int = 12) -> float:
    """Compute historical 90th-percentile 12-month % price move for a commodity."""
    df = pd.read_csv(pinksheet_path)
    if 'price' not in df.columns and 'value' in df.columns:
        df = df.rename(columns={'value': 'price'})

    base = commodity.split(',')[0].strip().rstrip('*').strip()
    mask = df['commodity'].str.contains(base, case=False, na=False)
    if mask.sum() == 0:
        return 0.30

    prices = df[mask].sort_values('date')['price'].astype(float).dropna()
    if len(prices) < months:
        return 0.30

    rolling_moves = prices.pct_change(periods=months).abs().dropna()
    return float(rolling_moves.quantile(0.90))


def check_prophet_shock(prophet_file: str, pinksheet_path: str) -> list:
    """Check if any Prophet P90 forecast exceeds historical max move."""
    df = pd.read_csv(prophet_file)
    warnings_list = []

    ps = pd.read_csv(pinksheet_path)
    if 'price' not in ps.columns and 'value' in ps.columns:
        ps = ps.rename(columns={'value': 'price'})

    for commodity in df['commodity'].unique():
        comm_df = df[df['commodity'] == commodity].sort_values('forecast_date')
        if len(comm_df) == 0:
            continue

        base = commodity.split(',')[0].strip().rstrip('*').strip()
        mask = ps['commodity'].str.contains(base, case=False, na=False)
        if mask.sum() == 0:
            continue

        current_price = ps[mask].sort_values('date')['price'].astype(float).dropna().iloc[-1]
        hist_max_move = compute_historical_max_move(pinksheet_path, commodity)

        p90_12m = comm_df['price_p90'].iloc[-1] if 'price_p90' in comm_df.columns else comm_df['price_p50'].iloc[-1]
        p50_12m = comm_df['price_p50'].iloc[-1]
        forecast_move_p90 = abs(p90_12m - current_price) / current_price
        forecast_move_p50 = (p50_12m - current_price) / current_price  # signed

        if forecast_move_p90 > hist_max_move:
            severity = 'CRITICAL' if forecast_move_p90 > hist_max_move * 1.5 else 'HIGH'
            warnings_list.append({
                'source': 'prophet',
                'commodity': commodity,
                'current_price': round(float(current_price), 3),
                'forecast_p50_12m': round(float(p50_12m), 3),
                'forecast_p90_12m': round(float(p90_12m), 3),
                'forecast_move_pct': round(forecast_move_p90 * 100, 1),
                'direction_p50': 'up' if forecast_move_p50 > 0 else 'down',
                'historical_max_move_pct': round(hist_max_move * 100, 1),
                'severity': severity,
                'signal': 'Forecast P90 exceeds historical 90th-percentile 12-month move',
            })

    return sorted(warnings_list, key=lambda x: x['forecast_move_pct'], reverse=True)


def check_lstm_acceleration(lstm_file: str) -> list:
    """Check for price acceleration in LSTM 4-week forecast."""
    df = pd.read_csv(lstm_file)
    warnings_list = []

    for commodity in df['commodity'].unique():
        comm_df = df[df['commodity'] == commodity].sort_values('forecast_date')
        if len(comm_df) < 28:
            continue

        week2_price = comm_df.iloc[13]['price_p50']
        week4_price = comm_df.iloc[27]['price_p50']

        if week2_price == 0:
            continue

        acceleration = (week4_price - week2_price) / abs(week2_price)

        if abs(acceleration) > 0.05:
            warnings_list.append({
                'source': 'lstm',
                'commodity': commodity,
                'week2_price': round(float(week2_price), 2),
                'week4_price': round(float(week4_price), 2),
                'acceleration_pct': round(acceleration * 100, 2),
                'direction': 'up' if acceleration > 0 else 'down',
                'msil_impact': 'COST_INCREASE_RISK' if acceleration > 0 else 'COST_SAVING_OPPORTUNITY',
                'severity': 'HIGH' if abs(acceleration) > 0.15 else 'MEDIUM',
                'signal': f"LSTM price {'increase' if acceleration > 0 else 'decrease'} acceleration >5% in weeks 3-4",
                'management_note': (
                    f"{'Rising' if acceleration > 0 else 'Falling'} {commodity} prices "
                    f"{'increase' if acceleration > 0 else 'reduce'} MSIL input costs. "
                    f"{'Monitor for margin compression.' if acceleration > 0 else 'Potential procurement opportunity — consider forward contracts.'}"
                ),
            })

    return sorted(warnings_list, key=lambda x: abs(x['acceleration_pct']), reverse=True)


if __name__ == "__main__":
    pinksheet = f"{PROCESSED}/worldbank_pinksheet_msil_focus.csv"

    prophet_files = sorted(glob.glob(f"{FORECASTS}/commodity_forecasts_prophet_*.csv"))
    lstm_files = sorted(glob.glob(f"{FORECASTS}/commodity_forecasts_lstm_*.csv"))

    all_warnings = []

    if prophet_files:
        print("Checking Prophet forecasts for shock signals...")
        prophet_warnings = check_prophet_shock(prophet_files[-1], pinksheet)
        all_warnings.extend(prophet_warnings)
        print(f"  Prophet shock warnings: {len(prophet_warnings)}")
        for w in prophet_warnings:
            print(f"    [WARNING] {w['commodity']}: {w['forecast_move_pct']}% forecast vs "
                  f"{w['historical_max_move_pct']}% historical max -- {w['severity']} "
                  f"({w['direction_p50']})")
    else:
        print("No Prophet forecast files found.")

    if lstm_files:
        print("\nChecking LSTM forecasts for acceleration signals...")
        lstm_warnings = check_lstm_acceleration(lstm_files[-1])
        all_warnings.extend(lstm_warnings)
        print(f"  LSTM acceleration warnings: {len(lstm_warnings)}")
        for w in lstm_warnings:
            print(f"    [WARNING] {w['commodity']}: {w['acceleration_pct']:+.1f}% acceleration "
                  f"({w['direction']}) -- {w['severity']}")
    else:
        print("No LSTM forecast files found.")

    today = datetime.today().strftime('%Y%m%d')
    out = f"{FORECASTS}/price_shock_warnings_{today}.json"
    with open(out, 'w') as f:
        json.dump(all_warnings, f, indent=2)

    print(f"\nAll warnings ({len(all_warnings)}) saved to {out}")
    if not all_warnings:
        print("No active shock signals — all commodity forecasts within historical norms.")
