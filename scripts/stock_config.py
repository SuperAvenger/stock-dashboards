#!/usr/bin/env python3
"""Shared configuration and path helpers for stock-dashboards."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "stocks.json"

DEFAULT_HK_STOCKS: Dict[str, str] = {
    "09988.HK": "阿里巴巴",
    "00700.HK": "腾讯控股",
    "03690.HK": "美团",
    "01810.HK": "小米集团",
    "09961.HK": "携程",
    "01024.HK": "快手",
    "09618.HK": "京东",
    "09999.HK": "网易",
    "00981.HK": "中芯国际",
}

DEFAULT_US_STOCKS: Dict[str, str] = {
    "NVDA.US": "英伟达 (AI 芯片)",
    "TSM.US": "台积电 (半导体)",
    "CRCL.US": "Circle (稳定币)",
    "TSLA.US": "特斯拉 (电动车)",
    "GOOGL.US": "谷歌 (互联网)",
    "BABA.US": "阿里巴巴 (电商)",
}


def _read_config(config_path: Optional[Path] = None) -> dict:
    path = Path(config_path) if config_path else Path(os.environ.get("STOCKS_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def _normalize_market_symbol(symbol: str, suffix: str) -> str:
    clean = str(symbol).strip().upper()
    if "." not in clean:
        return f"{clean}.{suffix}"
    return clean


def load_hk_stocks(config_path: Optional[Path] = None) -> Dict[str, str]:
    """Load HK stock pool from config/stocks.json with safe fallback."""
    cfg = _read_config(config_path)
    raw = cfg.get("hk_stocks")
    if isinstance(raw, dict) and raw:
        return {_normalize_market_symbol(k, "HK"): str(v) for k, v in raw.items()}
    return dict(DEFAULT_HK_STOCKS)


def load_us_stocks(config_path: Optional[Path] = None) -> Dict[str, str]:
    """Load US stock pool from config/stocks.json with .US normalization."""
    cfg = _read_config(config_path)
    raw = cfg.get("us_stocks")
    if isinstance(raw, dict) and raw:
        return {_normalize_market_symbol(k, "US"): str(v) for k, v in raw.items()}
    return dict(DEFAULT_US_STOCKS)


def resolve_output_dir() -> Path:
    """Resolve dashboard output directory (defaults to <repo>/output)."""
    raw = os.environ.get("OUTPUT_DIR", "").strip()
    output_dir = Path(raw) if raw else (REPO_ROOT / "output")
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def resolve_archive_dir() -> Optional[Path]:
    """Resolve optional local archive directory via ARCHIVE_DIR env var."""
    raw = os.environ.get("ARCHIVE_DIR", "").strip()
    if not raw:
        return None
    archive_dir = Path(raw)
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir
