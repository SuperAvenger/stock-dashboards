#!/usr/bin/env python3
"""
推送港美股 & AI 核心标的投研简报到飞书 (v4 - 每日 16:00 华尔街投研卡 + OpenAI 未上市雷达)

特性：
1. 每日 A 股/港股收盘后 16:00 推送一次全量 10+1 标的投研简报（通过 PUSH_FULL_SNAPSHOT=true 控制）
2. 保留与 push-state.json 的完全兼容及逐日评分/信号变化追踪（确认送达后才推进状态）
3. 展示分阶段核心基本面、动态华尔街观察价位（击球区/中枢/止盈区/盈亏比）、方程式新闻催化与多空要点
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import requests

SCRIPT_DIR = Path(__file__).parent
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "").strip() or (SCRIPT_DIR.parent / "output"))
STATE_FILE = OUTPUT_DIR / "push-state.json"

FEISHU_WEBHOOK = os.environ.get("FEISHU_WEBHOOK", "")
SCORE_CHANGE_THRESHOLD = 5
EXCLUDED_COMBOS = {
    ("死叉", "谨慎"),
    ("死叉", "卖出"),
    ("死叉", "中性"),
}
MIN_SCORE_THRESHOLD = 25


def load_data():
    """加载 HK、US 与未上市（OpenAI）数据"""
    hk_data, us_data = {}, {}
    hk_file = OUTPUT_DIR / "hk-data.json"
    us_file = OUTPUT_DIR / "us-data.json"
    if hk_file.exists():
        hk_data = json.loads(hk_file.read_text(encoding="utf-8"))
    if us_file.exists():
        us_data = json.loads(us_file.read_text(encoding="utf-8"))
    return hk_data, us_data


def load_private_data():
    priv_file = OUTPUT_DIR / "private-data.json"
    if priv_file.exists():
        try:
            return json.loads(priv_file.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def is_expired(stock, prev_stock=None):
    signal = stock.get("technical", {}).get("signal", "")
    rating = stock.get("rating", "")
    score = stock.get("total_score")
    if prev_stock and prev_stock.get("signal") != signal:
        return False
    if (signal, rating) in EXCLUDED_COMBOS:
        return True
    if isinstance(score, (int, float)) and score < MIN_SCORE_THRESHOLD and signal == "死叉":
        return True
    return False


def detect_changes(current_stocks, prev_state, market="hk"):
    prev_market = prev_state.get(market, {})
    changed = []
    expired = []
    for stock in current_stocks:
        symbol = stock["symbol"]
        prev = prev_market.get(symbol, {})
        if not prev:
            if not is_expired(stock):
                changed.append(stock)
            else:
                expired.append(stock)
            continue
        cur_sig = stock.get("technical", {}).get("signal", "")
        cur_rat = stock.get("rating", "")
        cur_score = stock.get("total_score")
        cur_act = stock.get("action", "")
        has_cat = stock.get("news_catalyst", {}).get("has_material_catalyst", False)

        prev_score = prev.get("total_score")
        score_changed = (
            (cur_score is None) != (prev_score is None)
            or (
                isinstance(cur_score, (int, float))
                and isinstance(prev_score, (int, float))
                and abs(cur_score - prev_score) >= SCORE_CHANGE_THRESHOLD
            )
        )
        has_change = (
            prev.get("signal", "") != cur_sig
            or prev.get("rating", "") != cur_rat
            or score_changed
            or prev.get("action", "") != cur_act
            or has_cat
        )
        if has_change:
            if is_expired(stock, prev):
                expired.append(stock)
            else:
                changed.append(stock)
    return changed, expired


def build_current_state(stocks, market="hk"):
    state = {}
    for s in stocks:
        state[s["symbol"]] = {
            "signal": s.get("technical", {}).get("signal", ""),
            "rating": s.get("rating", ""),
            "total_score": s.get("total_score"),
            "action": s.get("action", ""),
            "last_seen": datetime.now().isoformat(),
        }
    return state


def _fmt(v, suffix="", signed=False):
    if v is None:
        return "N/A"
    return f"{v:+.1f}{suffix}" if signed else f"{v:.1f}{suffix}"


def format_stock_line(stock, currency=""):
    t = stock.get("technical", {})
    f = stock.get("fundamentals", {})
    z = stock.get("valuation_zones", {})
    n = stock.get("news_catalyst", {})
    regime = stock.get("regime", "mature_tech")
    price = stock.get("current_price") or stock.get("price_data", {}).get("current", "?")
    score = stock.get("total_score")
    rating = stock.get("rating", "")
    conf = stock.get("confidence", "")

    regime_tag = " [18C大模型]" if regime == "ai_growth_18c" else (f" [次新·{t.get('bars', '?')}日]" if regime == "ai_ipo" else "")
    lines = [
        f"**{stock.get('name', stock['symbol'])}** (`{stock['symbol']}`){regime_tag} | {currency}{price} | **{score}分** ({rating}·置信:{conf})"
    ]

    if regime in ("ai_growth_18c", "ai_ipo"):
        lines.append(
            f"   基本面：PS {_fmt(f.get('ps_ttm'), 'x')} | 营收 {_fmt(f.get('revenue_growth'), '%', True)} | "
            f"毛利 {_fmt(f.get('gross_margin'), '%')} | 较发行价 {_fmt(t.get('vs_ipo_pct'), '%', True)}"
        )
    else:
        lines.append(
            f"   基本面：FwdPE {_fmt(f.get('forward_pe') or f.get('pe_ttm'), 'x')} | PEG {_fmt(f.get('peg'))} | "
            f"营收 {_fmt(f.get('revenue_growth'), '%', True)} | ROE {_fmt(f.get('roe'), '%')} | 目标空间 {_fmt(f.get('target_upside_pct'), '%', True)}"
        )

    if z:
        ez = z.get("entry_zone", ["?", "?"])
        tz = z.get("trim_zone", ["?", "?"])
        lines.append(
            f"   华尔街价位：{z.get('position_label', '')} | 击球 {currency}{ez[0]}~{ez[1]} | "
            f"中枢 {currency}{z.get('fair_value', '?')} | 止盈 {currency}{tz[0]}~{tz[1]} | 盈亏比 {z.get('risk_reward_ratio', '?')}:1"
        )

    top_news = n.get("top_news", [])
    if top_news:
        headline = top_news[0]
        src = headline.get("source", "新闻")
        title = headline.get("title", "")[:68]
        lines.append(f"   消息面({n.get('score', 50)}分·{n.get('label', '')})：[{src}] {title}")

    bull = stock.get("bull_case")
    bear = stock.get("bear_risk")
    if bull or bear:
        lines.append(f"   多/空：🟢 {bull or '—'} ｜ 🔴 {bear or '—'}")

    return "\n".join(lines)


def format_change_summary(stock, prev_state, market="hk"):
    symbol = stock["symbol"]
    prev = prev_state.get(market, {}).get(symbol, {})
    changes = []
    old_sig = prev.get("signal", "")
    new_sig = stock.get("technical", {}).get("signal", "")
    if old_sig != new_sig and new_sig:
        changes.append(f"技术：{old_sig or '新纳入'} → {new_sig}")
    old_score = prev.get("total_score")
    new_score = stock.get("total_score")
    if isinstance(old_score, (int, float)) and isinstance(new_score, (int, float)):
        diff = round(new_score - old_score, 1)
        if abs(diff) >= 1.0:
            arrow = "↑" if diff > 0 else "↓"
            changes.append(f"评分：{old_score} {arrow} {new_score} ({diff:+.1f})")
    return " | ".join(changes)


def format_private_section(private_data):
    companies = (private_data or {}).get("companies", [])
    if not companies:
        return []
    lines = ["", "🔭 **未上市战略雷达（一级市场 & 产业链映射）**", ""]
    for c in companies:
        anchor = c.get("valuation_anchor", {}).get("anchor_summary", "")
        nc = c.get("news_catalyst", {})
        lines.append(f"- **{c.get('name')}**（{c.get('status')}）| {anchor} | 消息热度 {nc.get('score', 50)}分({nc.get('label', '中性')})")
        top_n = nc.get("top_news", [])
        if top_n:
            lines.append(f"  最新：[{top_n[0].get('source')}] {top_n[0].get('title', '')[:72]}")
        spills = c.get("spillover_notes", [])
        if spills:
            lines.append(f"  传导：{spills[0]}")
    return lines


def push_to_feishu(hk_data, us_data, prev_state, private_data=None):
    """推送投研简报到飞书（全量日频 16:00 或异动去重模式），确认送达后才推进状态"""
    if not FEISHU_WEBHOOK:
        raise RuntimeError("未配置飞书 Webhook")

    hk_stocks = hk_data.get("stocks", [])
    us_stocks = us_data.get("stocks", [])
    update_time = us_data.get("update_time") or hk_data.get("update_time") or datetime.now().strftime("%Y-%m-%d %H:%M")

    force_full_snapshot = os.environ.get("PUSH_FULL_SNAPSHOT", "").lower() == "true"
    if force_full_snapshot:
        hk_changed, us_changed = hk_stocks, us_stocks
        hk_expired, us_expired = [], []
        print("📨 全量投研简报模式（早盘/收盘）：包含全部监控标的")
    else:
        hk_changed, hk_expired = detect_changes(hk_stocks, prev_state, "hk")
        us_changed, us_expired = detect_changes(us_stocks, prev_state, "us")

    new_state = {
        "hk": build_current_state(hk_stocks, "hk"),
        "us": build_current_state(us_stocks, "us"),
    }
    if prev_state.get("last_push"):
        new_state["last_push"] = prev_state["last_push"]

    total_changed = len(hk_changed) + len(us_changed)
    total_expired = len(hk_expired) + len(us_expired)

    if total_changed == 0:
        save_state(new_state)
        print(f"📊 无变化（港股 {len(hk_stocks)} 只、美股 {len(us_stocks)} 只），跳过推送")
        return {
            "schema_version": "1.0",
            "channel": "feishu",
            "attempted": False,
            "delivered": False,
            "http_status": None,
            "business_code": None,
            "force_full_snapshot": force_full_snapshot,
            "hk_changed_count": 0,
            "us_changed_count": 0,
            "expired_skipped_count": total_expired,
            "sent_symbols": [],
            "error_summary": None,
        }

    print(f"📊 准备推送：港股 {len(hk_changed)} 只 | 美股 {len(us_changed)} 只")
    lines = [
        f"📊 **AI 与港美股核心标的投研日报** ({datetime.now().strftime('%m-%d %H:%M')})",
        "华尔街三轨基本面（FX/ADR校准）+ 方程式新闻催化 + 动态估值锚",
        "",
    ]

    if hk_changed:
        lines.append(f"🇭🇰 **港股核心（{len(hk_changed)}只）**")
        for i, stock in enumerate(hk_changed, 1):
            lines.append(f"{i}. {format_stock_line(stock, 'HK$')}")
            chg = format_change_summary(stock, prev_state, "hk")
            if chg:
                lines.append(f"   🔄 {chg}")
            lines.append("")

    if us_changed:
        lines.append(f"🇺🇸 **美股核心（{len(us_changed)}只）**")
        for i, stock in enumerate(us_changed, 1):
            lines.append(f"{i}. {format_stock_line(stock, '$')}")
            chg = format_change_summary(stock, prev_state, "us")
            if chg:
                lines.append(f"   🔄 {chg}")
            lines.append("")

    lines.extend(format_private_section(private_data))

    lines.extend([
        "",
        "─" * 28,
        "🔗 🇭🇰 [港股完整看板](https://SuperAvenger.github.io/stock-dashboards/hk-dashboard.html) ｜ 🇺🇸 [美股+OpenAI看板](https://SuperAvenger.github.io/stock-dashboards/us-dashboard.html)",
        f"_数据更新：{update_time}（仅供投研参考，不构成投资建议）_",
    ])

    message = "\n".join(lines)
    now_local = datetime.now()
    session_name = resolve_session_name(now_local)
    title_label = (
        f"AI 核心标的{session_name}投研简报 ({now_local.strftime('%m-%d %H:%M')})"
        if force_full_snapshot
        else f"核心标的信号变化 ({total_changed}只)"
    )
    payload = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"📊 {title_label}"},
                "template": "blue",
            },
            "elements": [{"tag": "markdown", "content": message}],
        },
    }

    resp = requests.post(FEISHU_WEBHOOK, json=payload, timeout=30)
    resp.raise_for_status()
    result = resp.json()
    code = result.get("code", result.get("StatusCode"))
    if code not in (0, "0"):
        raise RuntimeError(f"飞书拒绝推送，业务码：{code}")
    new_state["last_push"] = datetime.now().isoformat()
    save_state(new_state)
    print("✅ 飞书确认推送成功！")
    return {
        "schema_version": "1.0",
        "channel": "feishu",
        "attempted": True,
        "delivered": True,
        "http_status": getattr(resp, "status_code", 200),
        "business_code": code,
        "force_full_snapshot": force_full_snapshot,
        "hk_changed_count": len(hk_changed),
        "us_changed_count": len(us_changed),
        "expired_skipped_count": total_expired,
        "sent_symbols": [s.get("symbol") for s in hk_changed + us_changed if isinstance(s, dict)],
        "error_summary": None,
    }


def resolve_session_name(now_local=None):
    """确定早盘/收盘标签：优先按触发 cron 判定，避免队列延迟过午后早盘被误标为收盘。"""
    explicit = os.environ.get("SESSION_LABEL", "").strip()
    if explicit:
        return explicit
    cron_expr = os.environ.get("GITHUB_EVENT_SCHEDULE", "").strip()
    if cron_expr:
        parts = cron_expr.split()
        if len(parts) == 5:
            try:
                utc_hour = int(parts[1])
                return "早盘" if utc_hour < 4 else "收盘"
            except ValueError:
                pass
    dt = now_local or datetime.now()
    return "早盘" if dt.hour < 12 else "收盘"


def save_delivery_summary(summary):
    if not isinstance(summary, dict):
        return
    default_path = SCRIPT_DIR.parent / "archive_staging" / "delivery-summary.json"
    target = Path(os.environ.get("DELIVERY_SUMMARY_FILE", default_path))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    print("=" * 70)
    print("📱 推送 AI 核心标的投研简报到飞书 (v4)")
    print("=" * 70)
    hk_data, us_data = load_data()
    private_data = load_private_data()
    prev_state = load_state()
    summary = push_to_feishu(hk_data, us_data, prev_state, private_data=private_data)
    save_delivery_summary(summary)


if __name__ == "__main__":
    main()
