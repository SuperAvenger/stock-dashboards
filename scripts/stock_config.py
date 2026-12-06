#!/usr/bin/env python3
"""Shared configuration, Wall Street playbook, and path helpers for stock-dashboards v4."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "stocks.json"
DEFAULT_PLAYBOOK_PATH = REPO_ROOT / "config" / "wallstreet_playbook.json"
DEFAULT_PRIVATE_PATH = REPO_ROOT / "config" / "private_companies.json"

DEFAULT_HK_STOCKS: Dict[str, str] = {
    "09988.HK": "阿里巴巴",
    "00700.HK": "腾讯控股",
    "00100.HK": "MiniMax (稀宇集团)",
    "02513.HK": "智谱 (智谱华章)",
}

DEFAULT_US_STOCKS: Dict[str, str] = {
    "NVDA.US": "英伟达 (AI 算力)",
    "TSM.US": "台积电 (晶圆代工)",
    "GOOGL.US": "谷歌 (全栈 AI)",
    "AMD.US": "AMD (AI 芯片)",
    "GLW.US": "康宁 (AI 光纤基建)",
    "ANT.US": "Anthropic (大模型龙头)",
}


def _read_json(path: Path) -> dict:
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
    path = Path(config_path) if config_path else Path(os.environ.get("STOCKS_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    cfg = _read_json(path)
    raw = cfg.get("hk_stocks")
    if isinstance(raw, dict) and raw:
        return {_normalize_market_symbol(k, "HK"): str(v) for k, v in raw.items()}
    return dict(DEFAULT_HK_STOCKS)


def load_us_stocks(config_path: Optional[Path] = None) -> Dict[str, str]:
    path = Path(config_path) if config_path else Path(os.environ.get("STOCKS_CONFIG_PATH", DEFAULT_CONFIG_PATH))
    cfg = _read_json(path)
    raw = cfg.get("us_stocks")
    if isinstance(raw, dict) and raw:
        return {_normalize_market_symbol(k, "US"): str(v) for k, v in raw.items()}
    return dict(DEFAULT_US_STOCKS)


def load_wallstreet_playbook(playbook_path: Optional[Path] = None) -> Dict[str, Any]:
    path = Path(playbook_path) if playbook_path else Path(
        os.environ.get("PLAYBOOK_CONFIG_PATH", DEFAULT_PLAYBOOK_PATH)
    )
    data = _read_json(path)
    assets = data.get("assets", {})
    return assets if isinstance(assets, dict) else {}


def load_private_companies(private_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = Path(private_path) if private_path else Path(
        os.environ.get("PRIVATE_CONFIG_PATH", DEFAULT_PRIVATE_PATH)
    )
    data = _read_json(path)
    companies = data.get("companies", [])
    return companies if isinstance(companies, list) else []


def to_yf_symbol(symbol: str, playbook_entry: Optional[Dict[str, Any]] = None) -> str:
    if playbook_entry and playbook_entry.get("yf_symbol"):
        return str(playbook_entry["yf_symbol"])
    sym = str(symbol).strip().upper()
    if sym.endswith(".HK"):
        code = sym[:-3].lstrip("0") or "0"
        return f"{code.zfill(4)}.HK"
    if sym.endswith(".US"):
        return sym[:-3]
    return sym


def resolve_output_dir() -> Path:
    raw = os.environ.get("OUTPUT_DIR", "").strip()
    output_dir = Path(raw) if raw else (REPO_ROOT / "output")
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def resolve_archive_dir() -> Optional[Path]:
    raw = os.environ.get("ARCHIVE_DIR", "").strip()
    if not raw:
        return None
    archive_dir = Path(raw)
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir
