"""
File-backed public data refresh job manager for the Streamlit dashboard.

The UI should not run the heavy updater inside a Streamlit rerun. This module
starts the updater as a background process, writes/reads a durable status file,
and prevents duplicate jobs when the user clicks the update button repeatedly.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None


ROOT = Path(os.environ.get("MSIL_ROOT", Path(__file__).resolve().parents[2]))
SCRIPTS = ROOT / "04_Scripts" / "scripts"
REPORTS = ROOT / "05_Knowledge_Graph" / "processed" / "reports"
REPORTS.mkdir(parents=True, exist_ok=True)

STATUS_PATH = REPORTS / "data_refresh_job_status.json"
LOG_PATH = REPORTS / "data_refresh_job.log"
LATEST_REPORT_PATH = REPORTS / "data_refresh_latest.json"


def india_now() -> datetime:
    if ZoneInfo:
        return datetime.now(ZoneInfo("Asia/Kolkata"))
    return datetime.now()


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def _pid_running(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def latest_report() -> dict:
    return _read_json(LATEST_REPORT_PATH)


def latest_report_is_current() -> bool:
    report = latest_report()
    if not report:
        return False
    try:
        generated = datetime.fromisoformat(str(report.get("generated_at", ""))).date()
    except Exception:
        return False
    if generated != india_now().date():
        return False
    rows = report.get("freshness", [])
    if not rows:
        return False
    return all(row.get("status") == "FRESH" for row in rows)


def read_update_status() -> dict:
    status = _read_json(STATUS_PATH)
    if not status:
        return {
            "status": "idle",
            "message": "No update job has been started from the dashboard.",
        }
    if status.get("status") == "running" and not _pid_running(status.get("pid")):
        status["status"] = "interrupted"
        status["message"] = (
            "The previous updater process is no longer running. "
            "Start the smart update again if the latest report is not fresh."
        )
        status["updated_at"] = india_now().isoformat(timespec="seconds")
        _write_json(STATUS_PATH, status)
    return status


def log_tail(lines: int = 80) -> str:
    if not LOG_PATH.exists():
        return ""
    try:
        text = LOG_PATH.read_text(encoding="utf-8", errors="replace")
    except TypeError:
        text = LOG_PATH.read_text(encoding="utf-8")
    return "\n".join(text.splitlines()[-lines:])


def seconds_label(value) -> str:
    if value is None:
        return "estimating"
    try:
        seconds = int(value)
    except Exception:
        return "estimating"
    if seconds < 60:
        return f"{seconds}s"
    minutes, rem = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {rem}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m"


def mark_already_current() -> dict:
    report = latest_report()
    payload = {
        "status": "complete",
        "pid": None,
        "mode": "smart",
        "current_step": "freshness_check",
        "message": "Already current. Smart refresh was not run again.",
        "completed_steps": 0,
        "total_steps": 0,
        "percent": 100,
        "elapsed_seconds": 0,
        "eta_seconds": 0,
        "updated_at": india_now().isoformat(timespec="seconds"),
        "started_at": india_now().isoformat(timespec="seconds"),
        "report_path": str(LATEST_REPORT_PATH) if report else "",
        "steps": [],
    }
    _write_json(STATUS_PATH, payload)
    return payload


def start_update_job(*, force: bool = False, validate: bool = True) -> dict:
    current = read_update_status()
    if current.get("status") == "running" and _pid_running(current.get("pid")):
        current["message"] = "Update is already running; reusing the existing job."
        return current

    if not force and latest_report_is_current():
        return mark_already_current()

    mode = "full" if force else "smart"
    cmd = [
        sys.executable,
        str(SCRIPTS / "44_update_public_data.py"),
        "--mode",
        mode,
        "--status-file",
        str(STATUS_PATH),
    ]
    if force:
        cmd.append("--force")
    if validate:
        cmd.append("--validate")

    LOG_PATH.write_text(
        f"Started {mode} refresh at {india_now().isoformat(timespec='seconds')}\n"
        f"Command: {' '.join(cmd)}\n\n",
        encoding="utf-8",
    )

    creationflags = 0
    popen_kwargs = {}
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["start_new_session"] = True

    log_handle = LOG_PATH.open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            close_fds=os.name != "nt",
            creationflags=creationflags,
            **popen_kwargs,
        )
    finally:
        log_handle.close()

    payload = {
        "status": "running",
        "pid": proc.pid,
        "mode": mode,
        "current_step": "launch",
        "message": "Smart public data update started in the background.",
        "completed_steps": 0,
        "total_steps": 20 if validate else 17,
        "percent": 0,
        "elapsed_seconds": 0,
        "eta_seconds": None,
        "updated_at": india_now().isoformat(timespec="seconds"),
        "started_at": india_now().isoformat(timespec="seconds"),
        "report_path": "",
        "steps": [],
    }
    _write_json(STATUS_PATH, payload)
    return payload

