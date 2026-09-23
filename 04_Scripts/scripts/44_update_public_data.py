"""
Refresh public data used by the MSIL Supply Chain Intelligence dashboard.

This script is the operational updater:
- refreshes daily news/event intelligence, alerts, commodity snapshots and risk outlook
- refreshes public macro/OEM/retail/supplier datasets where the source is automatable
- rebuilds the knowledge graph after source tables change
- writes a freshness report that the app can display

It deliberately does not run fragile browser/Selenium MCX downloads by default.
Those remain manual unless --include-heavy is used in a controlled environment.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests


ROOT = Path(os.environ.get("MSIL_ROOT", Path(__file__).resolve().parents[2]))
SCRIPTS = ROOT / "04_Scripts" / "scripts"
RAW = ROOT / "05_Knowledge_Graph" / "raw_data"
PROCESSED = ROOT / "05_Knowledge_Graph" / "processed"
REPORTS = PROCESSED / "reports"
FORECASTS = PROCESSED / "forecasts"
KG = ROOT / "05_Knowledge_Graph" / "kg"

for folder in (RAW, PROCESSED, REPORTS, FORECASTS):
    folder.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(SCRIPTS))


FRESHNESS_TARGETS = [
    ("Daily intelligence", PROCESSED / "live_cache", "daily_intelligence_*.json", "generated_at", 1),
    ("Daily alerts", REPORTS, "alerts_*.json", None, 1),
    ("Commodity 12-month forecast", FORECASTS, "commodity_forecasts_prophet_*.csv", "forecast_date", 2),
    ("Commodity 4-week forecast", FORECASTS, "commodity_forecasts_lstm_*.csv", "forecast_date", 2),
    ("12-week risk outlook", FORECASTS, "risk_outlook_*.json", "generated", 1),
    ("World Bank Pink Sheet", PROCESSED, "worldbank_pinksheet_msil_focus.csv", "date", 75),
    ("USD/INR FX", PROCESSED, "rbi_inr_usd_2015_2026.csv", "date", 10),
    ("JPY/INR FX", PROCESSED, "jpy_inr_2015_2026.csv", "date", 10),
    ("PGM prices", PROCESSED, "pgm_prices_monthly.csv", "date", 75),
    ("Freight cost index", PROCESSED, "freight_cost_index.csv", "date", 45),
    ("RBI rate proxy", PROCESSED, "rbi_repo_rate.csv", "date", 120),
    ("FADA MSIL retail", PROCESSED, "fada_msil_retail_monthly.csv", "date", 75),
    ("OEM production", PROCESSED, "siam_all_oem_monthly.csv", "date", 75),
    ("Supplier enrichment", PROCESSED, "msil_suppliers_enriched.csv", None, 90),
    ("Knowledge graph", KG, "msil_supply_chain_kg.pkl", None, 90),
]

FRESHNESS_BY_DATASET = {row[0]: row for row in FRESHNESS_TARGETS}

STATUS_FILE: Path | None = None
JOB_STARTED_AT = time.time()
JOB_MODE = "unknown"
JOB_TOTAL_STEPS = 1


def now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def log(msg: str) -> None:
    print(msg, flush=True)


def estimate_total_steps(args) -> int:
    if args.mode == "status":
        return 1
    if args.mode == "live":
        return 1
    if args.mode == "smart":
        base = 17
    else:
        base = 16
    if args.include_ml_forecasts:
        base += 4
    if args.validate:
        base += 3
    return base


def write_status(
    *,
    status: str,
    steps: list[dict] | None = None,
    current_step: str = "",
    message: str = "",
    total_steps: int | None = None,
    report_path: str = "",
) -> None:
    if STATUS_FILE is None:
        return
    completed = len(steps or [])
    total = max(total_steps or JOB_TOTAL_STEPS or completed or 1, completed or 1)
    elapsed = max(0.0, time.time() - JOB_STARTED_AT)
    eta = None
    if status == "running" and completed > 0 and total > completed:
        eta = round((elapsed / completed) * (total - completed))
    percent = min(100, round((completed / total) * 100))
    if status == "complete":
        percent = 100
    payload = {
        "status": status,
        "pid": os.getpid(),
        "mode": JOB_MODE,
        "current_step": current_step,
        "message": message,
        "completed_steps": completed,
        "total_steps": total,
        "percent": percent,
        "elapsed_seconds": round(elapsed),
        "eta_seconds": eta,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "started_at": datetime.fromtimestamp(JOB_STARTED_AT).isoformat(timespec="seconds"),
        "report_path": report_path,
        "steps": steps or [],
    }
    try:
        STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATUS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(STATUS_FILE)
    except Exception:
        pass


def record_step(steps: list[dict], result: dict, total_steps: int | None = None) -> dict:
    steps.append(result)
    write_status(
        status="running",
        steps=steps,
        current_step=str(result.get("step", "")),
        message=str(result.get("output_tail", ""))[:500],
        total_steps=total_steps,
    )
    return result


def skip_step(step: str, reason: str) -> dict:
    log(f"\n>> {step}\n  SKIP: {reason}")
    return {
        "step": step,
        "status": "SKIP",
        "seconds": 0,
        "output_tail": reason,
    }


def run_script(script_name: str, *, env: dict | None = None, timeout: int = 900) -> dict:
    script_path = SCRIPTS / script_name
    started = time.time()
    cmd = [sys.executable, str(script_path)]
    log(f"\n>> {script_name}")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env={**os.environ, "MSIL_ROOT": str(ROOT), **(env or {})},
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
        status = "PASS" if proc.returncode == 0 else "FAIL"
        tail = "\n".join((proc.stdout or "").splitlines()[-40:])
        log(tail)
        return {
            "step": script_name,
            "status": status,
            "returncode": proc.returncode,
            "seconds": round(time.time() - started, 1),
            "output_tail": tail,
        }
    except subprocess.TimeoutExpired as exc:
        tail = "\n".join((exc.stdout or "").splitlines()[-40:]) if exc.stdout else ""
        return {
            "step": script_name,
            "status": "TIMEOUT",
            "returncode": None,
            "seconds": round(time.time() - started, 1),
            "output_tail": tail,
        }
    except Exception as exc:
        return {
            "step": script_name,
            "status": "FAIL",
            "returncode": None,
            "seconds": round(time.time() - started, 1),
            "output_tail": f"{type(exc).__name__}: {exc}",
        }


def download_file(urls: Iterable[str], dest: Path, label: str, *, binary: bool = True) -> dict:
    headers = {"User-Agent": "Mozilla/5.0"}
    started = time.time()
    for url in urls:
        try:
            log(f"  Downloading {label}: {url}")
            r = requests.get(url, headers=headers, timeout=60)
            r.raise_for_status()
            content_type = r.headers.get("content-type", "")
            if len(r.content) < 1000:
                raise ValueError(f"response too small ({len(r.content)} bytes)")
            if binary:
                dest.write_bytes(r.content)
            else:
                dest.write_text(r.text, encoding="utf-8")
            return {
                "step": f"download:{label}",
                "status": "PASS",
                "seconds": round(time.time() - started, 1),
                "output_tail": f"Saved {dest} ({len(r.content):,} bytes, {content_type})",
            }
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            log(f"  Failed: {last_error}")
    return {
        "step": f"download:{label}",
        "status": "FAIL",
        "seconds": round(time.time() - started, 1),
        "output_tail": last_error if "last_error" in locals() else "no URL attempted",
    }


def worldbank_workbook_max_date(path: Path) -> str | None:
    try:
        raw = pd.read_excel(path, sheet_name="Monthly Prices", header=None)
        periods = raw.iloc[6:, 0].dropna().astype(str)
        parsed = []
        for value in periods:
            if "M" not in value:
                continue
            year, month = value.split("M", 1)
            dt = pd.to_datetime(f"{year}-{month}-01", errors="coerce")
            if pd.notna(dt):
                parsed.append(dt)
        if parsed:
            return max(parsed).date().isoformat()
    except Exception:
        return None
    return None


def refresh_live_layer(force: bool) -> dict:
    started = time.time()
    log("\n>> live_data_manager.refresh_live_data")
    try:
        from live_data_manager import refresh_live_data

        messages: list[str] = []

        def progress(message: str) -> None:
            messages.append(message)
            log(f"  {message}")

        bundle = refresh_live_data(force=force, progress=progress)
        return {
            "step": "live_layer",
            "status": "PASS",
            "seconds": round(time.time() - started, 1),
            "cache_date": bundle.get("cache_date"),
            "output_tail": "\n".join(messages[-20:]),
        }
    except Exception as exc:
        return {
            "step": "live_layer",
            "status": "FAIL",
            "seconds": round(time.time() - started, 1),
            "output_tail": f"{type(exc).__name__}: {exc}",
        }


def refresh_fx_from_yahoo_or_fred() -> dict:
    started = time.time()
    try:
        import yfinance as yf

        log("  Downloading FX from Yahoo Finance: USDINR=X and JPY=X")
        usd = yf.download("USDINR=X", period="10y", interval="1d", progress=False, auto_adjust=False)
        jpy = yf.download("JPY=X", period="10y", interval="1d", progress=False, auto_adjust=False)
        if usd.empty or jpy.empty:
            raise ValueError("Yahoo Finance returned empty FX series")

        def close_frame(df: pd.DataFrame, col_name: str) -> pd.DataFrame:
            if isinstance(df.columns, pd.MultiIndex):
                close = df["Close"].iloc[:, 0]
            else:
                close = df["Close"]
            out = close.reset_index()
            out.columns = ["date", col_name]
            out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
            return out.dropna()

        usd_df = close_frame(usd, "USD_INR")
        usd_out = PROCESSED / "rbi_inr_usd_2015_2026.csv"
        usd_df.to_csv(usd_out, index=False)

        jpy_df = close_frame(jpy, "jpy_per_usd")
        jpy_out = PROCESSED / "jpy_inr_2015_2026.csv"
        merged = usd_df.rename(columns={"USD_INR": "inr_per_usd"}).merge(jpy_df, on="date", how="inner")
        merged["jpy_inr"] = (merged["inr_per_usd"] / merged["jpy_per_usd"]).round(6)
        merged.to_csv(jpy_out, index=False)

        return {
            "step": "fx:yahoo",
            "status": "PASS",
            "seconds": round(time.time() - started, 1),
            "output_tail": (
                f"USD/INR {usd_df['date'].min()} to {usd_df['date'].max()} ({len(usd_df):,} rows); "
                f"JPY/INR {merged['date'].min()} to {merged['date'].max()} ({len(merged):,} rows)"
            ),
        }
    except Exception as yahoo_exc:
        log(f"  Yahoo FX failed; trying lightweight FX fallback ({type(yahoo_exc).__name__}: {yahoo_exc})")

    frankfurter = refresh_fx_from_frankfurter_latest(started)
    if frankfurter["status"] == "PASS":
        return frankfurter
    log(f"  Frankfurter FX failed; trying FRED USD fallback ({frankfurter.get('output_tail', '')})")

    raw_path = RAW / "rbi_inr_usd_daily_fred.csv"
    out_path = PROCESSED / "rbi_inr_usd_2015_2026.csv"
    result = download_file(
        ["https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS"],
        raw_path,
        "FRED DEXINUS USD/INR",
        binary=False,
    )
    if result["status"] != "PASS":
        return result
    try:
        df = pd.read_csv(raw_path, na_values=[".", ""])
        df.columns = ["date", "USD_INR"]
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df[df["date"] >= "2015-01-01"].dropna(subset=["date"])
        df["date"] = df["date"].dt.strftime("%Y-%m-%d")
        df.to_csv(out_path, index=False)
        return {
            "step": "process:USD_INR",
            "status": "PASS",
            "seconds": round(time.time() - started, 1),
            "output_tail": f"Saved {out_path}; rows={len(df):,}; range={df['date'].min()} to {df['date'].max()}",
        }
    except Exception as exc:
        return {
            "step": "process:USD_INR",
            "status": "FAIL",
            "seconds": round(time.time() - started, 1),
            "output_tail": f"{type(exc).__name__}: {exc}",
        }


def refresh_fx_from_frankfurter_latest(started: float | None = None) -> dict:
    """
    Lightweight FX fallback.

    Yahoo gives full daily history, but can be unavailable if yfinance is not
    installed. FRED is useful for USD/INR, but does not refresh the JPY/INR
    cross-rate in this updater. Frankfurter gives latest ECB reference rates
    for both INR and JPY without adding another dependency.
    """
    started = started or time.time()
    url = "https://api.frankfurter.app/latest?from=USD&to=INR,JPY"
    try:
        log(f"  Downloading latest FX from Frankfurter: {url}")
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        payload = r.json()
        rate_date = payload.get("date")
        rates = payload.get("rates", {})
        inr = float(rates["INR"])
        jpy = float(rates["JPY"])
        if not rate_date or inr <= 0 or jpy <= 0:
            raise ValueError("Frankfurter response missing date/INR/JPY")

        usd_out = PROCESSED / "rbi_inr_usd_2015_2026.csv"
        jpy_out = PROCESSED / "jpy_inr_2015_2026.csv"

        usd_existing = pd.read_csv(usd_out) if usd_out.exists() else pd.DataFrame(columns=["date", "USD_INR"])
        usd_new = pd.DataFrame([{"date": rate_date, "USD_INR": inr}])
        usd_df = (
            pd.concat([usd_existing, usd_new], ignore_index=True)
            .dropna(subset=["date"])
            .drop_duplicates(subset=["date"], keep="last")
            .sort_values("date")
        )
        usd_df.to_csv(usd_out, index=False)

        jpy_existing = pd.read_csv(jpy_out) if jpy_out.exists() else pd.DataFrame(
            columns=["date", "inr_per_usd", "jpy_per_usd", "jpy_inr"]
        )
        jpy_new = pd.DataFrame([{
            "date": rate_date,
            "inr_per_usd": inr,
            "jpy_per_usd": jpy,
            "jpy_inr": round(inr / jpy, 6),
        }])
        jpy_df = (
            pd.concat([jpy_existing, jpy_new], ignore_index=True)
            .dropna(subset=["date"])
            .drop_duplicates(subset=["date"], keep="last")
            .sort_values("date")
        )
        jpy_df.to_csv(jpy_out, index=False)

        return {
            "step": "fx:frankfurter_latest",
            "status": "PASS",
            "seconds": round(time.time() - started, 1),
            "output_tail": (
                f"Saved latest FX date {rate_date}; USD/INR={inr:.4f}; "
                f"JPY/INR={inr / jpy:.6f}; rows USD={len(usd_df):,}, JPY={len(jpy_df):,}"
            ),
        }
    except Exception as exc:
        return {
            "step": "fx:frankfurter_latest",
            "status": "FAIL",
            "seconds": round(time.time() - started, 1),
            "output_tail": f"{type(exc).__name__}: {exc}",
        }


def refresh_worldbank_workbook() -> dict:
    # World Bank has moved this file before, so try known public endpoints.
    urls = [
        # Official monthly XLS link from https://www.worldbank.org/en/research/commodity-markets
        # Verified 24 Jun 2026: June 2026 Pink Sheet workbook.
        "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx",
        "https://pubdocs.worldbank.org/en/561011486076393416/CMO-Historical-Data-Monthly.xlsx",
        "https://thedocs.worldbank.org/en/doc/5d903e848db1d1b83e0ec8f744e55570-0350012021/related/CMO-Historical-Data-Monthly.xlsx",
    ]
    dest = RAW / "worldbank_CMO_monthly_prices.xlsx"
    temp = RAW / "worldbank_CMO_monthly_prices.download.xlsx"
    before_max = worldbank_workbook_max_date(dest)
    result = download_file(urls, temp, "World Bank Pink Sheet workbook")
    if result["status"] != "PASS":
        return result
    after_max = worldbank_workbook_max_date(temp)
    if before_max and after_max and pd.to_datetime(after_max) < pd.to_datetime(before_max):
        temp.unlink(missing_ok=True)
        return {
            "step": "download:World Bank Pink Sheet workbook",
            "status": "FAIL",
            "seconds": result.get("seconds", 0),
            "output_tail": f"Rejected downloaded workbook because max date {after_max} is older than existing {before_max}.",
        }
    temp.replace(dest)
    result["output_tail"] += f"; data max date={after_max}"
    return result


def latest_file(folder: Path, pattern: str) -> Path | None:
    files = sorted(folder.glob(pattern))
    return files[-1] if files else None


def max_date_in_file(path: Path, date_col: str | None):
    if not path or not path.exists() or not date_col:
        return None
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            val = data.get(date_col)
            if val:
                return str(val)[:10]
            return None
        df = pd.read_csv(path, low_memory=False)
        if date_col not in df.columns:
            return None
        raw = df[date_col]
        if date_col.upper() == "SQLDATE":
            vals = pd.to_datetime(raw.astype(str).str.replace(r"\.0$", "", regex=True), format="%Y%m%d", errors="coerce")
        else:
            vals = pd.to_datetime(raw, errors="coerce")
        if vals.notna().any():
            return vals.max().date().isoformat()
    except Exception:
        return None
    return None


def freshness_for_dataset(label: str) -> dict:
    target = FRESHNESS_BY_DATASET.get(label)
    if not target:
        raise KeyError(f"Unknown freshness target: {label}")
    dataset, folder, pattern, date_col, warn_days = target
    path = latest_file(folder, pattern)
    today = datetime.today().date()
    if not path or not path.exists():
        return {
            "dataset": dataset,
            "status": "MISSING",
            "latest_file": "",
            "freshness_threshold_days": warn_days,
        }
    mtime = datetime.fromtimestamp(path.stat().st_mtime)
    data_max_date = max_date_in_file(path, date_col)
    file_age_days = (today - mtime.date()).days
    data_age_days = None
    if data_max_date:
        try:
            data_age_days = (today - pd.to_datetime(data_max_date).date()).days
        except Exception:
            data_age_days = None
    age = data_age_days if data_age_days is not None else file_age_days
    status = "FRESH" if age is not None and age <= warn_days else "STALE"
    return {
        "dataset": dataset,
        "status": status,
        "latest_file": str(path),
        "file_mtime": mtime.isoformat(timespec="seconds"),
        "file_age_days": file_age_days,
        "data_max_date": data_max_date,
        "data_age_days": data_age_days,
        "freshness_threshold_days": warn_days,
    }


def needs_refresh(labels: str | Iterable[str], *, force: bool = False) -> bool:
    if force:
        return True
    if isinstance(labels, str):
        labels = [labels]
    return any(freshness_for_dataset(label)["status"] in {"MISSING", "STALE"} for label in labels)


def freshness_snapshot() -> list[dict]:
    today = datetime.today().date()
    rows = []
    for label, folder, pattern, date_col, warn_days in FRESHNESS_TARGETS:
        path = latest_file(folder, pattern)
        file_mtime = None
        file_age_days = None
        data_max_date = None
        data_age_days = None
        status = "MISSING"
        if path and path.exists():
            mtime = datetime.fromtimestamp(path.stat().st_mtime)
            file_mtime = mtime.isoformat(timespec="seconds")
            file_age_days = (today - mtime.date()).days
            data_max_date = max_date_in_file(path, date_col)
            if data_max_date:
                try:
                    data_age_days = (today - pd.to_datetime(data_max_date).date()).days
                except Exception:
                    data_age_days = None
            age = data_age_days if data_age_days is not None else file_age_days
            status = "FRESH" if age is not None and age <= warn_days else "STALE"
        rows.append({
            "dataset": label,
            "status": status,
            "latest_file": str(path) if path else "",
            "file_mtime": file_mtime,
            "file_age_days": file_age_days,
            "data_max_date": data_max_date,
            "data_age_days": data_age_days,
            "freshness_threshold_days": warn_days,
        })
    return rows


def write_report(steps: list[dict], freshness: list[dict], mode: str) -> Path:
    stamp = now_stamp()
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "overall_status": "PASS" if all(s.get("status") in {"PASS", "SKIP"} for s in steps) else "CHECK",
        "steps": steps,
        "freshness": freshness,
    }
    json_path = REPORTS / f"data_refresh_{stamp}.json"
    latest_path = REPORTS / "data_refresh_latest.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    latest_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_path = REPORTS / f"data_refresh_{stamp}.md"
    lines = [
        "# Public Data Refresh Report",
        "",
        f"Generated: {payload['generated_at']}",
        f"Mode: {mode}",
        f"Overall status: {payload['overall_status']}",
        "",
        "## Steps",
        "",
        "| Step | Status | Seconds | Notes |",
        "|---|---|---:|---|",
    ]
    for step in steps:
        notes = str(step.get("output_tail", "")).replace("\n", " / ")
        if len(notes) > 220:
            notes = notes[:220] + "..."
        lines.append(f"| {step.get('step')} | {step.get('status')} | {step.get('seconds', '')} | {notes} |")
    lines += [
        "",
        "## Freshness",
        "",
        "| Dataset | Status | Data max date | Data age days | File age days |",
        "|---|---|---:|---:|---:|",
    ]
    for row in freshness:
        lines.append(
            f"| {row['dataset']} | {row['status']} | {row.get('data_max_date') or ''} | "
            f"{row.get('data_age_days') if row.get('data_age_days') is not None else ''} | "
            f"{row.get('file_age_days') if row.get('file_age_days') is not None else ''} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"\nSaved refresh report: {json_path}")
    log(f"Saved refresh report: {md_path}")
    return json_path


def run_pipeline(args) -> list[dict]:
    steps: list[dict] = []
    total_steps = estimate_total_steps(args)

    if args.mode in {"live", "smart", "full"}:
        # live_data_manager keeps one cache per India local day. With force=False,
        # opening the dashboard repeatedly on the same day reuses the same files;
        # after midnight IST it writes a new date-keyed cache.
        record_step(steps, refresh_live_layer(force=args.force), total_steps)

    if args.mode == "smart":
        upstream_changed = False

        if needs_refresh("World Bank Pink Sheet", force=args.force):
            record_step(steps, refresh_worldbank_workbook(), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
            record_step(steps, run_script("02_worldbank_commodity.py", timeout=600), total_steps)
            record_step(steps, run_script("06_process_worldbank_pinksheet.py", timeout=300), total_steps)
        else:
            record_step(steps, skip_step("worldbank_pinksheet", "Fresh enough; using latest cached World Bank Pink Sheet."), total_steps)

        if needs_refresh(["USD/INR FX", "JPY/INR FX"], force=args.force):
            record_step(steps, refresh_fx_from_yahoo_or_fred(), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
        else:
            record_step(steps, skip_step("fx_rates", "Fresh enough; using cached USD/INR and JPY/INR."), total_steps)

        if needs_refresh("PGM prices", force=args.force or upstream_changed):
            record_step(steps, run_script("14_pgm_prices.py", timeout=300), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
        else:
            record_step(steps, skip_step("pgm_prices", "Fresh enough; using cached platinum/palladium prices."), total_steps)

        if needs_refresh("Freight cost index", force=args.force):
            record_step(steps, run_script("15_freight_index.py", timeout=300), total_steps)
        else:
            record_step(steps, skip_step("freight_cost_index", "Fresh enough; using cached freight proxy."), total_steps)

        if needs_refresh("RBI rate proxy", force=args.force):
            record_step(steps, run_script("18_rbi_repo_rate.py", env={"MSIL_FORCE_REFRESH": "1" if args.force else "0"}, timeout=300), total_steps)
        else:
            record_step(steps, skip_step("rbi_rate_proxy", "Fresh enough; using cached RBI/rate proxy."), total_steps)

        if needs_refresh("FADA MSIL retail", force=args.force):
            record_step(steps, run_script("12_fada_retail_data.py", timeout=900), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
        else:
            record_step(steps, skip_step("fada_msil_retail", "Fresh enough; FADA publishes monthly, so daily redownload is unnecessary."), total_steps)

        if needs_refresh("OEM production", force=args.force):
            record_step(steps, run_script("17_siam_all_oem.py", timeout=360), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
        else:
            record_step(steps, skip_step("oem_production", "Fresh enough; OEM production filings are monthly."), total_steps)

        if needs_refresh("Supplier enrichment", force=args.force):
            record_step(steps, run_script("19_supplier_enrichment.py", timeout=600), total_steps)
            upstream_changed = steps[-1].get("status") == "PASS" or upstream_changed
        else:
            record_step(steps, skip_step("supplier_enrichment", "Fresh enough; supplier enrichment does not need daily rebuild."), total_steps)

        if upstream_changed or needs_refresh("Knowledge graph", force=args.force):
            record_step(steps, run_script("20_kg_nodes.py", timeout=300), total_steps)
            record_step(steps, run_script("21_kg_edges.py", timeout=300), total_steps)
            record_step(steps, run_script("22_kg_build_graph.py", timeout=300), total_steps)
        else:
            record_step(steps, skip_step("knowledge_graph", "Fresh enough; no upstream public dataset changed."), total_steps)

    if args.mode == "full":
        record_step(steps, refresh_worldbank_workbook(), total_steps)
        record_step(steps, run_script("02_worldbank_commodity.py", timeout=600), total_steps)
        record_step(steps, run_script("06_process_worldbank_pinksheet.py", timeout=300), total_steps)
        record_step(steps, refresh_fx_from_yahoo_or_fred(), total_steps)
        record_step(steps, run_script("14_pgm_prices.py", timeout=300), total_steps)
        record_step(steps, run_script("15_freight_index.py", timeout=300), total_steps)
        record_step(steps, run_script("18_rbi_repo_rate.py", env={"MSIL_FORCE_REFRESH": "1" if args.force else "0"}, timeout=300), total_steps)
        record_step(steps, run_script("12_fada_retail_data.py", timeout=900), total_steps)
        record_step(steps, run_script("17_siam_all_oem.py", timeout=1200), total_steps)
        record_step(steps, run_script("19_supplier_enrichment.py", timeout=600), total_steps)
        record_step(steps, run_script("20_kg_nodes.py", timeout=300), total_steps)
        record_step(steps, run_script("21_kg_edges.py", timeout=300), total_steps)
        record_step(steps, run_script("22_kg_build_graph.py", timeout=300), total_steps)

        if args.include_ml_forecasts:
            record_step(steps, run_script("32_prophet_forecast.py", timeout=1200), total_steps)
            record_step(steps, run_script("33_lstm_forecast.py", timeout=1800), total_steps)
            record_step(steps, run_script("34_price_shock_detector.py", timeout=300), total_steps)
            record_step(steps, run_script("35_risk_outlook.py", timeout=300), total_steps)

    if args.validate:
        record_step(steps, run_script("41_system_health_check.py", timeout=300), total_steps)
        record_step(steps, run_script("42_scenario_stress_test.py", timeout=600), total_steps)
        record_step(steps, run_script("43_extended_validation.py", timeout=600), total_steps)

    return steps


def parse_args():
    parser = argparse.ArgumentParser(description="Refresh MSIL public data and write freshness report.")
    parser.add_argument("--mode", choices=["status", "live", "smart", "full"], default="smart")
    parser.add_argument("--force", action="store_true", help="Force live refresh even if same-day cache exists.")
    parser.add_argument("--validate", action="store_true", help="Run health/stress/extended validation after refresh.")
    parser.add_argument("--include-ml-forecasts", action="store_true", help="Run heavier Prophet/LSTM forecast scripts.")
    parser.add_argument("--status-file", help="Optional JSON status file for dashboard progress tracking.")
    return parser.parse_args()


def main() -> int:
    global STATUS_FILE, JOB_STARTED_AT, JOB_MODE, JOB_TOTAL_STEPS
    args = parse_args()
    JOB_STARTED_AT = time.time()
    JOB_MODE = args.mode
    JOB_TOTAL_STEPS = estimate_total_steps(args)
    STATUS_FILE = Path(args.status_file) if args.status_file else None
    steps: list[dict] = []
    write_status(
        status="running",
        steps=steps,
        current_step="starting",
        message="Starting public data refresh...",
        total_steps=JOB_TOTAL_STEPS,
    )
    if args.mode != "status":
        steps = run_pipeline(args)
    freshness = freshness_snapshot()
    report_path = write_report(steps, freshness, args.mode)

    stale = [r for r in freshness if r["status"] in {"MISSING", "STALE"}]
    if stale:
        log("\nDatasets needing attention:")
        for row in stale:
            log(f"  - {row['dataset']}: {row['status']} (max date={row.get('data_max_date')}, file={row.get('latest_file')})")

    failed = [s for s in steps if s.get("status") not in {"PASS", "SKIP"}]
    write_status(
        status="failed" if failed else "complete",
        steps=steps,
        current_step="finished",
        message=f"{len(failed)} failed step(s)." if failed else "Public data refresh complete.",
        total_steps=max(JOB_TOTAL_STEPS, len(steps) or 1),
        report_path=str(report_path),
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
