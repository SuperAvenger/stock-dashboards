#!/usr/bin/env python3
"""Build an append-only monthly archive bundle and Step Summary for stock-dashboards runs."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECT_NAME = "stock-dashboards"
SCHEDULED_CRON = "25 1 * * 1-5; 15 8 * * 1-5"
SAFE_DELIVERY_KEYS = (
    "schema_version",
    "channel",
    "attempted",
    "delivered",
    "http_status",
    "business_code",
    "force_full_snapshot",
    "hk_changed_count",
    "us_changed_count",
    "expired_skipped_count",
    "sent_symbols",
    "error_summary",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _estimate_schedule_delay_minutes(utc_dt: datetime, cron_expr: str) -> Optional[int]:
    """Estimate delay in minutes from a single 5-field UTC cron expression."""
    parts = (cron_expr or "").strip().split()
    if len(parts) != 5:
        return None
    try:
        minute = int(parts[0])
        hour = int(parts[1])
    except ValueError:
        return None
    candidate = utc_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate > utc_dt:
        candidate -= timedelta(days=1)
    return max(0, int((utc_dt - candidate).total_seconds() // 60))


def _sanitize_delivery(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {
            "schema_version": "1.0",
            "channel": "feishu",
            "attempted": False,
            "delivered": None,
            "note": "delivery-summary.json not present",
        }
    clean = {k: raw[k] for k in SAFE_DELIVERY_KEYS if k in raw}
    clean.setdefault("schema_version", "1.0")
    clean.setdefault("channel", "feishu")
    return clean


def format_step_summary(run_meta: Dict[str, Any], delivery: Dict[str, Any], run_dir: Path) -> str:
    delay = run_meta.get("schedule_delay_minutes")
    delay_text = f"{delay} min" if isinstance(delay, int) else "N/A"
    markets = run_meta.get("markets") or {}
    hk_cnt = (markets.get("hk") or {}).get("stock_count", 0)
    us_cnt = (markets.get("us") or {}).get("stock_count", 0)
    priv_cnt = (markets.get("private") or {}).get("company_count", 0)
    sent_cnt = len(delivery.get("sent_symbols") or [])

    lines = [
        "## 📊 Daily Stock Dashboards Run Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Trigger | `{run_meta.get('trigger_event', 'local')}` (`{run_meta.get('active_cron') or run_meta.get('scheduled_cron')}`) |",
        f"| Executed (Local) | `{run_meta.get('executed_at_local')}` |",
        f"| Schedule Delay | `{delay_text}` |",
        f"| Coverage | HK **{hk_cnt}** / US **{us_cnt}** / Private **{priv_cnt}** |",
        f"| Feishu Delivery | attempted=`{delivery.get('attempted')}`, delivered=`{delivery.get('delivered')}`, symbols=**{sent_cnt}** |",
        f"| Archive Path | `{run_dir.name}` |",
    ]
    if hk_cnt == 0 or us_cnt == 0:
        lines.extend(["", "> ⚠️ **Warning**: One or more markets returned 0 stocks. Check Longport API token / quotes."])
    return "\n".join(lines) + "\n"


def _write_step_summary(markdown: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_path:
        return
    try:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(markdown)
    except OSError:
        pass


def build_archive_bundle(
    output_dir: Optional[Path] = None,
    bundle_root: Optional[Path] = None,
    delivery_summary_path: Optional[Path] = None,
    now_utc: Optional[datetime] = None,
    run_id: Optional[str] = None,
) -> Path:
    tz_name = os.environ.get("APP_TIMEZONE", "Asia/Shanghai")
    tz = ZoneInfo(tz_name)
    utc_dt = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    local_dt = utc_dt.astimezone(tz)

    out_dir = Path(output_dir) if output_dir else Path(os.environ.get("OUTPUT_DIR", REPO_ROOT / "output"))
    root_dir = Path(bundle_root) if bundle_root else Path(os.environ.get("ARCHIVE_BUNDLE_DIR", REPO_ROOT / "archive_bundle"))
    delivery_file = (
        Path(delivery_summary_path)
        if delivery_summary_path
        else Path(os.environ.get("DELIVERY_SUMMARY_FILE", REPO_ROOT / "archive_staging" / "delivery-summary.json"))
    )

    resolved_run_id = run_id or os.environ.get("GITHUB_RUN_ID", "").strip() or f"local-{int(time.time())}"
    run_dir = (
        root_dir
        / PROJECT_NAME
        / local_dt.strftime("%Y-%m")
        / local_dt.strftime("%Y-%m-%d")
        / f"{local_dt.strftime('%H%M')}_run-{resolved_run_id}"
    )
    run_dir.mkdir(parents=True, exist_ok=True)

    files_sha256: Dict[str, str] = {}
    markets: Dict[str, Any] = {}
    for fname, market_key in (
        ("hk-data.json", "hk"),
        ("us-data.json", "us"),
        ("private-data.json", "private"),
        ("push-state.json", None),
    ):
        src = out_dir / fname
        if src.exists():
            dst = run_dir / fname
            shutil.copy2(src, dst)
            files_sha256[fname] = _sha256_file(dst)
            if market_key == "private":
                try:
                    parsed = json.loads(dst.read_text(encoding="utf-8"))
                    comps = parsed.get("companies", [])
                    markets["private"] = {
                        "company_count": len(comps) if isinstance(comps, list) else 0,
                        "update_time": parsed.get("update_time"),
                        "file": fname,
                    }
                except Exception:
                    markets["private"] = {"file": fname}
            elif market_key:
                try:
                    parsed = json.loads(dst.read_text(encoding="utf-8"))
                    stocks = parsed.get("stocks", [])
                    markets[market_key] = {
                        "stock_count": len(stocks) if isinstance(stocks, list) else 0,
                        "update_time": parsed.get("update_time"),
                        "file": fname,
                    }
                except Exception:
                    markets[market_key] = {"file": fname}

    raw_delivery = None
    if delivery_file.exists():
        try:
            raw_delivery = json.loads(delivery_file.read_text(encoding="utf-8"))
        except Exception:
            raw_delivery = None
    delivery_payload = _sanitize_delivery(raw_delivery)
    delivery_dst = run_dir / "delivery.json"
    delivery_dst.write_text(json.dumps(delivery_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    files_sha256["delivery.json"] = _sha256_file(delivery_dst)

    trigger_event = os.environ.get("GITHUB_EVENT_NAME", "local")
    active_cron = os.environ.get("GITHUB_EVENT_SCHEDULE", "").strip()
    delay_minutes = (
        _estimate_schedule_delay_minutes(utc_dt, active_cron)
        if trigger_event == "schedule" and active_cron
        else None
    )

    run_meta = {
        "schema_version": "1.0",
        "project": PROJECT_NAME,
        "run_id": str(resolved_run_id),
        "trigger_event": trigger_event,
        "git_sha": os.environ.get("GITHUB_SHA", "local"),
        "scheduled_cron": SCHEDULED_CRON,
        "active_cron": active_cron or None,
        "schedule_delay_minutes": delay_minutes,
        "timezone": tz_name,
        "executed_at_utc": utc_dt.isoformat().replace("+00:00", "Z"),
        "executed_at_local": local_dt.isoformat(),
        "markets": markets,
        "files_sha256": files_sha256,
    }
    (run_dir / "run-meta.json").write_text(
        json.dumps(run_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _write_step_summary(format_step_summary(run_meta, delivery_payload, run_dir))
    return run_dir


def main() -> None:
    run_dir = build_archive_bundle()
    print(f"Archive bundle written to: {run_dir}")


if __name__ == "__main__":
    main()
