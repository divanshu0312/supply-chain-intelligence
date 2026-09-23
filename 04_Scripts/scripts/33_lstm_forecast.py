"""
Trains a PyTorch LSTM model on MCX monthly data for short-term (4-week) forecasting.

Note: MCX clean CSVs are monthly aggregates (volume_lots, value_lacs).
Price proxy = (value_lacs * 1e5) / volume_lots  = average price per lot per month.
Window: 24 months history → 1 month ahead (≈ 4 weeks).

TensorFlow does not support Python 3.14 — implementation uses PyTorch.

Commodities: aluminium, copper, crudeoil, zinc, naturalgas

Output: processed/forecasts/commodity_forecasts_lstm_{date}.csv
"""

import pandas as pd
import numpy as np
import os
import json
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings('ignore')

import torch
import torch.nn as nn
from sklearn.preprocessing import MinMaxScaler

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MCX_DIR = f"{ROOT}/05_Knowledge_Graph/raw_data/mcx/clean"
OUT_DIR = f"{ROOT}/05_Knowledge_Graph/processed/forecasts"
os.makedirs(OUT_DIR, exist_ok=True)

WINDOW_SIZE = 24    # 24 months of history
FORECAST_STEPS = 1  # Predict 1 month ahead (~4 weeks)
EPOCHS = 80
BATCH_SIZE = 16


def load_mcx_commodity(commodity: str) -> pd.DataFrame:
    """Load merged MCX CSV and compute price proxy."""
    # Try exact merged file first
    path = f"{MCX_DIR}/mcx_{commodity}_2015_2026.csv"
    if not os.path.exists(path):
        files = [f for f in os.listdir(MCX_DIR)
                 if commodity.lower() in f.lower() and f.endswith('.csv')]
        if not files:
            return pd.DataFrame()
        path = f"{MCX_DIR}/{files[0]}"

    df = pd.read_csv(path)
    df.columns = [c.lower().strip() for c in df.columns]

    date_col = next((c for c in df.columns if 'date' in c), None)
    vol_col = next((c for c in df.columns if 'volume' in c), None)
    val_col = next((c for c in df.columns if 'value' in c), None)

    if not date_col:
        print(f"  No date column for {commodity}: {df.columns.tolist()}")
        return pd.DataFrame()

    if vol_col and val_col:
        # Price proxy: value_lacs * 1e5 / volume_lots
        df['price'] = (df[val_col].astype(float) * 1e5) / df[vol_col].astype(float).replace(0, np.nan)
    elif val_col:
        df['price'] = df[val_col].astype(float)
    else:
        print(f"  No value/volume columns for {commodity}: {df.columns.tolist()}")
        return pd.DataFrame()

    df['date'] = pd.to_datetime(df[date_col], errors='coerce')
    df = df[['date', 'price']].dropna().sort_values('date').reset_index(drop=True)
    return df


class LSTMForecast(nn.Module):
    def __init__(self, input_size=1, hidden_size=32, num_layers=2, output_size=1, dropout=0.2):
        super().__init__()
        self.lstm = nn.LSTM(input_size, hidden_size, num_layers,
                            batch_first=True, dropout=dropout)
        self.fc = nn.Linear(hidden_size, output_size)

    def forward(self, x):
        out, _ = self.lstm(x)
        return self.fc(out[:, -1, :])


def build_sequences(prices: np.ndarray, window: int, horizon: int):
    X, y = [], []
    for i in range(len(prices) - window - horizon + 1):
        X.append(prices[i:i + window])
        y.append(prices[i + window:i + window + horizon])
    return np.array(X, dtype=np.float32), np.array(y, dtype=np.float32)


def train_lstm_model(df: pd.DataFrame, commodity: str) -> dict:
    prices = df['price'].values.astype(float)

    if len(prices) < WINDOW_SIZE + FORECAST_STEPS + 12:
        print(f"  SKIP {commodity}: insufficient data ({len(prices)} rows)")
        return {}

    scaler = MinMaxScaler()
    prices_scaled = scaler.fit_transform(prices.reshape(-1, 1)).flatten()

    X, y = build_sequences(prices_scaled, WINDOW_SIZE, FORECAST_STEPS)

    split = int(len(X) * 0.8)
    X_tr, X_val = X[:split], X[split:]
    y_tr, y_val = y[:split], y[split:]

    X_tr = torch.tensor(X_tr).unsqueeze(-1)
    X_val = torch.tensor(X_val).unsqueeze(-1)
    y_tr = torch.tensor(y_tr)
    y_val = torch.tensor(y_val)

    model = LSTMForecast()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.005, weight_decay=1e-4)
    criterion = nn.MSELoss()

    best_val_loss = float('inf')
    patience, wait = 10, 0

    for epoch in range(EPOCHS):
        model.train()
        optimizer.zero_grad()
        pred = model(X_tr)
        loss = criterion(pred, y_tr)
        loss.backward()
        optimizer.step()

        model.eval()
        with torch.no_grad():
            val_loss = criterion(model(X_val), y_val).item()

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
            wait = 0
        else:
            wait += 1
            if wait >= patience:
                break

    model.load_state_dict(best_state)
    model.eval()

    last_window = torch.tensor(prices_scaled[-WINDOW_SIZE:], dtype=torch.float32).unsqueeze(0).unsqueeze(-1)
    with torch.no_grad():
        forecast_scaled = model(last_window).numpy().flatten()

    forecast_prices = scaler.inverse_transform(forecast_scaled.reshape(-1, 1)).flatten()

    last_date = df['date'].iloc[-1]
    # Produce 28 daily dates by linear interpolation from current to 1-month forecast
    current_price = prices[-1]
    target_price = forecast_prices[0]
    forecast_dates = [last_date + timedelta(days=i + 1) for i in range(28)]
    daily_forecast = np.linspace(current_price, target_price, 28)

    hist_std = float(pd.Series(prices[-24:]).std())

    return {
        'commodity': commodity,
        'current_price': round(float(current_price), 2),
        'forecast_dates': [d.strftime('%Y-%m-%d') for d in forecast_dates],
        'forecast_prices': [round(float(p), 2) for p in daily_forecast],
        'forecast_lower': [round(float(p - 1.64 * hist_std), 2) for p in daily_forecast],
        'forecast_upper': [round(float(p + 1.64 * hist_std), 2) for p in daily_forecast],
        'week4_p50': round(float(target_price), 2),
        'week4_pct_change': round((target_price - current_price) / current_price * 100, 2),
    }


if __name__ == "__main__":
    MCX_COMMODITIES = ['aluminium', 'copper', 'crudeoil', 'zinc', 'naturalgas']
    results = {}

    for commodity in MCX_COMMODITIES:
        print(f"Training LSTM: {commodity}")
        df = load_mcx_commodity(commodity)
        if len(df) == 0:
            print(f"  No data for {commodity}")
            continue
        print(f"  Loaded {len(df)} months of data")
        result = train_lstm_model(df, commodity)
        if result:
            results[commodity] = result
            print(f"  Current: {result['current_price']} | "
                  f"Week-4 P50: {result['week4_p50']} | "
                  f"Change: {result['week4_pct_change']:+.1f}%")

    today = datetime.today().strftime('%Y%m%d')

    rows = []
    for comm, r in results.items():
        for date, p50, lo, hi in zip(r['forecast_dates'], r['forecast_prices'],
                                     r['forecast_lower'], r['forecast_upper']):
            rows.append({'commodity': comm, 'forecast_date': date,
                         'price_p50': p50, 'price_p10': lo, 'price_p90': hi, 'model': 'lstm'})

    df_out = pd.DataFrame(rows)
    out_path = f"{OUT_DIR}/commodity_forecasts_lstm_{today}.csv"
    df_out.to_csv(out_path, index=False)

    json_path = f"{OUT_DIR}/lstm_forecast_summary_{today}.json"
    with open(json_path, 'w') as f:
        json.dump({k: {kk: vv for kk, vv in v.items() if kk != 'forecast_prices'}
                   for k, v in results.items()}, f, indent=2)

    print(f"\nLSTM forecasts saved: {out_path}")
    print(f"Summary: {json_path}")
    print(f"Commodities successfully forecast: {list(results.keys())}")
