"""Atomic real-time worker telemetry for Mega Rhexas Formal Math Observatory."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rhexas_gln import DATA_DIR

WORKER_STATUS_PATH = DATA_DIR / "worker_status.json"
EXPORTS_DIR = DATA_DIR / "exports"

# Exact sizes from Andrew V. Sutherland's MIT verification record
SUTHERLAND_ZST_BYTES = 12_186_304_173
SUTHERLAND_RAW_BYTES = 99_741_333_546

PIPELINE_STAGES = [
    {"id": "download", "label": "1. Download .zst (12.2 GB)"},
    {"id": "sha256", "label": "2. SHA-256 Verify"},
    {"id": "decompress", "label": "3. Decompress (99.7 GB)"},
    {"id": "slice", "label": "4. LLVM Bitset Slice"},
    {"id": "verify", "label": "5. con-ron / con-leche"},
    {"id": "receipt", "label": "6. Signed Receipt"},
]

_rate_cache: dict[str, tuple[float, int, list[float]]] = {}


def write_worker_state(
    *,
    stage: str,
    active: bool,
    task_title: str,
    detail: str = "",
    progress_pct: float = 0.0,
    bytes_done: int = 0,
    bytes_total: int = 0,
    rate_mb_s: float = 0.0,
    eta_s: float | None = None,
    pass_name: str = "",
    direction: str = "forward",  # "forward" | "reverse" | "idle"
    cursor_frac: float = 0.0,
    needed_decls: int = 0,
    needed_exprs: int = 0,
    needed_names: int = 0,
    needed_levels: int = 0,
    target_theorem: str = "",
    log_event: str | None = None,
    status_path: Path = WORKER_STATUS_PATH,
) -> None:
    """Atomically update `data/worker_status.json` for real-time Workbench polling."""
    status_path.parent.mkdir(parents=True, exist_ok=True)
    prev: dict[str, Any] = {}
    if status_path.exists():
        try:
            prev = json.loads(status_path.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    history = list(prev.get("rate_history", []))
    if rate_mb_s > 0:
        history.append(round(rate_mb_s, 2))
        history = history[-60:]

    logs = list(prev.get("logs", []))
    now_iso = datetime.now(timezone.utc).isoformat()
    if log_event:
        logs.append({"ts": now_iso, "stage": stage, "msg": log_event})
        logs = logs[-40:]

    payload = {
        "updated_at": now_iso,
        "updated_epoch": time.time(),
        "active": active,
        "stage": stage,
        "stages": PIPELINE_STAGES,
        "task_title": task_title,
        "detail": detail,
        "progress_pct": round(max(0.0, min(100.0, progress_pct)), 2),
        "bytes_done": int(bytes_done),
        "bytes_total": int(bytes_total),
        "rate_mb_s": round(rate_mb_s, 2),
        "eta_s": round(eta_s, 1) if eta_s is not None else None,
        "pass_name": pass_name,
        "direction": direction,
        "cursor_frac": round(max(0.0, min(1.0, cursor_frac)), 4),
        "needed_decls": int(needed_decls),
        "needed_exprs": int(needed_exprs),
        "needed_names": int(needed_names),
        "needed_levels": int(needed_levels),
        "target_theorem": target_theorem,
        "rate_history": history,
        "logs": logs,
    }
    tmp = status_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, status_path)


def read_live_worker_state(status_path: Path = WORKER_STATUS_PATH) -> dict[str, Any]:
    """Return live worker telemetry, auto-enriching with real-time download/decompress disk progress."""
    state: dict[str, Any] = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "active": False,
        "stage": "idle",
        "stages": PIPELINE_STAGES,
        "task_title": "Idle — ready for verification job",
        "detail": "",
        "progress_pct": 0.0,
        "bytes_done": 0,
        "bytes_total": 0,
        "rate_mb_s": 0.0,
        "eta_s": None,
        "pass_name": "",
        "direction": "idle",
        "cursor_frac": 0.0,
        "needed_decls": 0,
        "needed_exprs": 0,
        "needed_names": 0,
        "needed_levels": 0,
        "target_theorem": "",
        "rate_history": [],
        "logs": [],
        "disk": {},
    }

    if status_path.exists():
        try:
            saved = json.loads(status_path.read_text(encoding="utf-8"))
            state.update(saved)
        except Exception:
            pass

    # Check live files in data/exports so even external curl downloads show live progress & speed!
    zst_path = EXPORTS_DIR / "Results-solution.ndjson.zst"
    raw_path = EXPORTS_DIR / "Results-solution.ndjson"
    chal_path = EXPORTS_DIR / "Results-challenge.ndjson"

    zst_bytes = zst_path.stat().st_size if zst_path.exists() else 0
    raw_bytes = raw_path.stat().st_size if raw_path.exists() else 0
    chal_bytes = chal_path.stat().st_size if chal_path.exists() else 0
    now = time.time()

    state["disk"] = {
        "zst_bytes": zst_bytes,
        "zst_expected_bytes": SUTHERLAND_ZST_BYTES,
        "raw_bytes": raw_bytes,
        "raw_expected_bytes": SUTHERLAND_RAW_BYTES,
        "challenge_bytes": chal_bytes,
    }

    # If no recent explicit active stage (older than 10s), auto-detect active curl download!
    is_fresh_explicit = bool(state.get("active")) and (now - float(state.get("updated_epoch", 0))) < 10.0
    if not is_fresh_explicit and zst_bytes > 0 and zst_bytes < SUTHERLAND_ZST_BYTES - (50 << 20):
        if "download" not in _rate_cache:
            _rate_cache["download"] = (now, zst_bytes, [])
        prev_t, prev_b, hist = _rate_cache["download"]
        dt = now - prev_t
        if dt >= 0.8:
            rate = max(0.0, (zst_bytes - prev_b) / dt / (1024 * 1024))
            if rate > 0.01 or not hist:
                hist = (hist + [round(rate, 2)])[-60:]
            _rate_cache["download"] = (now, zst_bytes, hist)
        else:
            rate = hist[-1] if hist else 0.0

        pct = min(99.9, 100.0 * zst_bytes / SUTHERLAND_ZST_BYTES)
        eta = ((SUTHERLAND_ZST_BYTES - zst_bytes) / (1024 * 1024) / rate) if rate > 0.05 else None
        state.update(
            {
                "active": True,
                "stage": "download",
                "task_title": "Downloading Sutherland MIT Proof Export (Results-solution.ndjson.zst)",
                "detail": f"{zst_bytes / 1e9:.3f} GB / {SUTHERLAND_ZST_BYTES / 1e9:.2f} GB from math.mit.edu/~drew/gln/",
                "progress_pct": round(pct, 2),
                "bytes_done": zst_bytes,
                "bytes_total": SUTHERLAND_ZST_BYTES,
                "rate_mb_s": round(rate, 2),
                "eta_s": round(eta, 1) if eta is not None else None,
                "pass_name": "HTTP Stream Download (curl -C -)",
                "direction": "forward",
                "cursor_frac": round(pct / 100.0, 4),
                "target_theorem": "Results-solution.ndjson.zst",
                "rate_history": hist,
            }
        )
        if not state["logs"]:
            state["logs"] = [
                {
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "stage": "download",
                    "msg": f"Streaming Results-solution.ndjson.zst -> C:\\rhexas-gln\\data\\exports ({zst_bytes / 1e6:.1f} MB downloaded)",
                }
            ]

    return state
