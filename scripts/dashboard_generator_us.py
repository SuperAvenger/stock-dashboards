#!/usr/bin/env python3
"""
美股监控看板生成器 v4.0（华尔街投研版：AI 算力/光纤/全栈巨头 + Anthropic 次新股 + OpenAI 雷达）
覆盖：NVDA.US, TSM.US, GOOGL.US, AMD.US, GLW.US, ANT.US (+ OpenAI 战略雷达)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import numpy as np

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from dashboard_renderer import render_dashboard_html
from fundamental_provider import fetch_fundamentals, fetch_kline_with_fallback
from news_catalyst_engine import analyze_asset_news
from stock_config import (
    load_us_stocks,
    load_wallstreet_playbook,
    resolve_archive_dir,
    resolve_output_dir,
)
from wallstreet_scoring import compute_technical_analysis, score_asset_v4

US_STOCKS = load_us_stocks()


def convert_to_serializable(obj):
    if isinstance(obj, dict):
        return {k: convert_to_serializable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [convert_to_serializable(v) for v in obj]
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (np.float64, np.float32)):
        return float(obj)
    if isinstance(obj, (np.int64, np.int32)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    return obj


def main() -> None:
    print("=" * 70)
    print("生成美股监控看板 v4.0 (华尔街基本面 + 方程式新闻催化)")
    print("=" * 70)

    stocks = load_us_stocks()
    playbook = load_wallstreet_playbook()
    stocks_data = []

    for symbol, name in stocks.items():
        pb_entry = playbook.get(symbol, {"regime": "mature_tech"})
        print(f"\n处理 {symbol} ({name}) [{pb_entry.get('regime', 'mature_tech')}]...")

        df = fetch_kline_with_fallback(symbol, bars=200, playbook_entry=pb_entry)
        if df is None or df.empty:
            print(f"⚠️ 跳过 {symbol}：无法获取 K 线数据")
            continue

        current_price = float(df["close"].iloc[-1])
        fundamentals = fetch_fundamentals(symbol, current_price=current_price, playbook_entry=pb_entry)
        tech = compute_technical_analysis(df, ipo_price=pb_entry.get("ipo_price"))
        news_analysis = analyze_asset_news(symbol, playbook_entry=pb_entry, include_yfinance=True)

        analysis = score_asset_v4(
            symbol=symbol,
            name=name,
            current_price=current_price,
            fundamentals=fundamentals,
            tech=tech,
            news_analysis=news_analysis,
            playbook_entry=pb_entry,
        )
        recent_df = df.tail(30)
        analysis["price_history"] = [
            {"date": str(idx)[:10], "close": round(float(row["close"]), 2)}
            for idx, row in recent_df.iterrows()
        ]
        stocks_data.append(analysis)

        z = analysis["valuation_zones"]
        print(
            f"  现价 ${current_price:.2f} | 综合 {analysis['total_score']} ({analysis['rating']}) | "
            f"击球区 {z['entry_zone'][0]}~{z['entry_zone'][1]} | 中枢 {z['fair_value']} | "
            f"消息 {news_analysis['score']}({news_analysis['label']})"
        )

    if not stocks_data:
        raise RuntimeError("No US stock data generated; refusing to publish an empty dashboard")

    output_dir = resolve_output_dir()
    private_companies = None
    priv_file = output_dir / "private-data.json"
    if priv_file.exists():
        try:
            private_companies = json.loads(priv_file.read_text(encoding="utf-8")).get("companies", [])
        except Exception:
            private_companies = None

    update_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html_content = render_dashboard_html(
        market_title="🇺🇸 美股 AI 核心标的 & OpenAI 雷达看板",
        currency_symbol="$",
        stocks=stocks_data,
        update_time=update_time,
        peer_link_href="hk-dashboard.html",
        peer_link_label="切换至港股核心标的",
        private_companies=private_companies,
    )

    output_path = output_dir / "us-dashboard.html"
    json_path = output_dir / "us-data.json"
    output_path.write_text(html_content, encoding="utf-8")
    stocks_serializable = convert_to_serializable({"update_time": update_time, "stocks": stocks_data})
    json_path.write_text(json.dumps(stocks_serializable, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n✅ 美股看板已生成：{output_path}（{len(stocks_data)} 只）")

    archive_dir = resolve_archive_dir()
    if archive_dir is not None:
        now = datetime.now()
        month_dir = archive_dir / now.strftime("%Y-%m")
        month_dir.mkdir(parents=True, exist_ok=True)
        run_tag = os.environ.get("GITHUB_RUN_ID") or now.strftime("%H%M%S")
        archive_path = month_dir / f"{now.strftime('%Y-%m-%d')}_{run_tag}_us.json"
        archive_path.write_text(json.dumps(stocks_serializable, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"   已归档：{archive_path}")


if __name__ == "__main__":
    main()
