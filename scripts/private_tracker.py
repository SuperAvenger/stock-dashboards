#!/usr/bin/env python3
"""Private AI Unicorn Watchlist Tracker (OpenAI strategic radar + portfolio spillover)."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from news_catalyst_engine import analyze_asset_news
from stock_config import load_private_companies, resolve_output_dir

CAPEX_KEYWORDS = re.compile(r"stargate|gpu|compute|data center|nvidia|tsmc|amd|corning|capex|infrastructure|算力|数据中心|芯片|融资|募资", re.IGNORECASE)
MODEL_KEYWORDS = re.compile(r"gpt|o3|o4|o5|sora|agent|model|pricing|api|launch|release|模型|发布|降价|产品", re.IGNORECASE)


def infer_spillover(news_analysis: Dict[str, Any], spillover_cfg: Dict[str, List[str]]) -> List[str]:
    notes: List[str] = []
    combined = " ".join(
        f"{n.get('title', '')} {n.get('ai_summary') or ''}" for n in news_analysis.get("top_news", [])
    )
    if CAPEX_KEYWORDS.search(combined):
        infra = ", ".join(spillover_cfg.get("capex_infra_bullish", []))
        if infra:
            notes.append(f"算力/资本开支信号 → 关注基础设施传导：{infra}")
    if MODEL_KEYWORDS.search(combined):
        comp = ", ".join(spillover_cfg.get("model_competition_watch", []))
        if comp:
            notes.append(f"模型/产品迭代信号 → 关注同业竞争对照：{comp}")
    if not notes:
        infra = ", ".join(spillover_cfg.get("capex_infra_bullish", []))
        notes.append(f"常态观察：算力扩张映射 {infra}；模型节奏对照 ANT / GOOGL / 00100.HK / 02513.HK")
    return notes


def build_private_report() -> Dict[str, Any]:
    companies = load_private_companies()
    update_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tracked: List[Dict[str, Any]] = []

    for comp in companies:
        cid = comp.get("id", "PRIVATE")
        print(f"🔭 扫描未上市战略标的：{comp.get('name')} ({cid})...")
        news_res = analyze_asset_news(
            symbol=cid,
            playbook_entry=comp,
            include_yfinance=False,
            official_rss=comp.get("official_rss", []),
        )
        spillover_notes = infer_spillover(news_res, comp.get("portfolio_spillover", {}))
        tracked.append({
            "id": cid,
            "name": comp.get("name"),
            "status": comp.get("status"),
            "target_ipo_window": comp.get("target_ipo_window"),
            "valuation_anchor": comp.get("valuation_anchor", {}),
            "core_thesis": comp.get("core_thesis", ""),
            "key_kpis": comp.get("key_kpis", []),
            "thesis_breakers": comp.get("thesis_breakers", []),
            "news_catalyst": news_res,
            "spillover_notes": spillover_notes,
        })

    return {"update_time": update_time, "companies": tracked}


def main() -> None:
    report = build_private_report()
    out_dir = resolve_output_dir()
    out_path = out_dir / "private-data.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"✅ 未上市战略雷达已保存：{out_path}（{len(report['companies'])} 家）")


if __name__ == "__main__":
    main()
