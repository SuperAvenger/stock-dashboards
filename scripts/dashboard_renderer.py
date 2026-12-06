#!/usr/bin/env python3
"""Institutional Wall Street v4 HTML dashboard renderer (zero external CDN dependency)."""

from __future__ import annotations

import html
from typing import Any, Dict, List, Optional


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "N/A"))


def _fmt_num(val: Optional[float], suffix: str = "", prefix: str = "", signed: bool = False) -> str:
    if val is None:
        return "N/A"
    fmt = f"{val:+.1f}" if signed else f"{val:.1f}"
    return f"{prefix}{fmt}{suffix}"


def _sparkline_svg(price_history: List[Dict[str, Any]], color: str = "#38bdf8") -> str:
    closes = [float(p["close"]) for p in price_history if p.get("close") is not None]
    if len(closes) < 2:
        return '<div class="spark-empty">K线样本不足</div>'
    w, h = 220, 48
    lo, hi = min(closes), max(closes)
    span = (hi - lo) or 1.0
    pts = []
    for idx, c in enumerate(closes):
        x = round(idx / (len(closes) - 1) * (w - 8) + 4, 1)
        y = round(h - 4 - ((c - lo) / span) * (h - 8), 1)
        pts.append(f"{x},{y}")
    return (
        f'<svg viewBox="0 0 {w} {h}" class="spark" preserveAspectRatio="none">'
        f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{" ".join(pts)}"/>'
        f"</svg>"
    )


def _render_card(stock: Dict[str, Any], currency_symbol: str) -> str:
    f = stock.get("fundamentals", {})
    t = stock.get("technical", {})
    z = stock.get("valuation_zones", {})
    n = stock.get("news_catalyst", {})
    d = stock.get("dimensions", {})
    pb = stock.get("playbook", {})
    regime = stock.get("regime", "mature_tech")
    is_growth = regime in ("ai_growth_18c", "ai_ipo")

    regime_badge = {
        "mature_tech": "成熟科技 · GARP",
        "ai_growth_18c": "港股18C · 大模型成长",
        "ai_ipo": f"次新股 · 上市{t.get('bars', '?')}日",
    }.get(regime, regime)

    if is_growth:
        metric_items = [
            ("FX校准 PS", _fmt_num(f.get("ps_ttm"), "x")),
            ("营收同比", _fmt_num(f.get("revenue_growth"), "%", signed=True)),
            ("毛利率", _fmt_num(f.get("gross_margin"), "%")),
            ("较发行价", _fmt_num(t.get("vs_ipo_pct"), "%", signed=True)),
            ("华尔街均价", _fmt_num(f.get("target_mean"), "", currency_symbol)),
            ("现金跑道", f"{f['cash_runway_months']:.0f}月" if f.get("cash_runway_months") else "N/A"),
        ]
    else:
        metric_items = [
            ("Fwd PE", _fmt_num(f.get("forward_pe") or f.get("pe_ttm"), "x")),
            ("PEG", _fmt_num(f.get("peg"))),
            ("营收同比", _fmt_num(f.get("revenue_growth"), "%", signed=True)),
            ("ROE", _fmt_num(f.get("roe"), "%")),
            ("毛利率", _fmt_num(f.get("gross_margin"), "%")),
            ("目标价空间", _fmt_num(f.get("target_upside_pct"), "%", signed=True)),
        ]

    metrics_html = "".join(
        f'<div class="metric"><span>{_esc(k)}</span><strong>{_esc(v)}</strong></div>'
        for k, v in metric_items
    )

    dims_order = [
        ("valuation", "估值"), ("growth", "成长"), ("quality", "质量"),
        ("catalyst", "消息催化"), ("consensus", "华尔街预期"), ("technical", "技术"),
    ]
    dims_html = "".join(
        f'<div class="dim"><span>{lbl} ({d.get(key, {}).get("weight", 0)}%)</span>'
        f'<b>{d.get(key, {}).get("score") if d.get(key, {}).get("score") is not None else "N/A"}</b></div>'
        for key, lbl in dims_order
    )

    entry = z.get("entry_zone", ["?", "?"])
    trim = z.get("trim_zone", ["?", "?"])
    top_news = n.get("top_news", [])
    if top_news:
        news_rows = []
        for item in top_news[:2]:
            summary_part = f"<div class='news-ai'>AI摘要：{_esc(item['ai_summary'])}</div>" if item.get("ai_summary") else ""
            tags = " ".join(f"<span class='tag'>{_esc(tg)}</span>" for tg in item.get("tags", []))
            link_html = f"<a href='{_esc(item['url'])}' target='_blank' rel='noopener'>{_esc(item['title'])}</a>" if item.get("url") else _esc(item["title"])
            news_rows.append(f"<li><span class='src'>[{_esc(item.get('source'))}]</span> {link_html} {tags}{summary_part}</li>")
        news_html = "<ul class='news-list'>" + "".join(news_rows) + "</ul>"
    else:
        news_html = "<div class='muted'>近 7 日暂无高显著度催化事件（中性 50 分）</div>"

    kpis_html = "".join(f"<li>{_esc(k)}</li>" for k in pb.get("key_kpis", [])[:3])
    breakers_html = "".join(f"<li>{_esc(k)}</li>" for k in pb.get("thesis_breakers", [])[:2])
    color = stock.get("rating_color", "#38bdf8")

    return f"""
    <section class="card">
      <header class="card-head">
        <div>
          <div class="sym">{_esc(stock['symbol'])} <span class="badge">{_esc(regime_badge)}</span></div>
          <h2>{_esc(stock['name'])}</h2>
          <div class="role">{_esc(stock.get('role_in_portfolio', ''))}</div>
        </div>
        <div class="score-box" style="border-color:{color}">
          <div class="price">{currency_symbol}{_esc(stock.get('current_price'))}</div>
          <div class="score" style="color:{color}">{_esc(stock.get('total_score'))}<span>/100</span></div>
          <div class="rating" style="color:{color}">{_esc(stock.get('rating'))} · 置信:{_esc(stock.get('confidence'))}</div>
        </div>
      </header>

      <div class="zone-bar">
        <div class="zone-pos">{_esc(z.get('position_label'))} · 盈亏比 <b>{_esc(z.get('risk_reward_ratio'))}:1</b></div>
        <div class="zone-grid">
          <div>🟢 击球区: <b>{currency_symbol}{entry[0]} ~ {entry[1]}</b></div>
          <div>🟡 价值中枢: <b>{currency_symbol}{_esc(z.get('fair_value'))} ({_fmt_num(z.get('upside_to_fair_pct'), '%', signed=True)})</b></div>
          <div>🔴 止盈观察: <b>{currency_symbol}{trim[0]} ~ {trim[1]}</b></div>
        </div>
        <div class="anchor-note">估值锚：{_esc(z.get('anchor_label'))}</div>
      </div>

      <div class="metrics-grid">{metrics_html}</div>
      <div class="dims-grid">{dims_html}</div>

      <div class="tech-row">
        <div>技术信号：<b>{_esc(t.get('signal'))}</b> | {_esc(t.get('trend'))} | RSI {_esc(t.get('rsi'))}</div>
        {_sparkline_svg(stock.get('price_history', []), color)}
      </div>

      <div class="thesis-box">
        <div><b>🟢 多头看点：</b>{_esc(stock.get('bull_case'))}</div>
        <div><b>🔴 核心风险：</b>{_esc(stock.get('bear_risk'))}</div>
      </div>

      <div class="news-box">
        <div class="sub-title">📰 近 7 日消息催化（{_esc(n.get('score'))}分 · {_esc(n.get('label'))} · 方程式新闻+多源）</div>
        {news_html}
      </div>

      <details class="playbook">
        <summary>📋 华尔街投研手册（财报必盯 KPI & 证伪红线）</summary>
        <p class="thesis-full">{_esc(pb.get('core_thesis'))}</p>
        <div class="sub-title">必盯 KPI</div><ul>{kpis_html}</ul>
        <div class="sub-title">证伪红线（Kill-Switch）</div><ul>{breakers_html}</ul>
      </details>
    </section>
    """


def render_dashboard_html(
    market_title: str,
    currency_symbol: str,
    stocks: List[Dict[str, Any]],
    update_time: str,
    peer_link_href: str,
    peer_link_label: str,
    private_companies: Optional[List[Dict[str, Any]]] = None,
) -> str:
    cards_html = "\n".join(_render_card(s, currency_symbol) for s in stocks)
    private_html = ""
    if private_companies:
        p_blocks = []
        for c in private_companies:
            nc = c.get("news_catalyst", {})
            anchor = c.get("valuation_anchor", {}).get("anchor_summary", "")
            spill = "；".join(c.get("spillover_notes", []))
            top_n = "".join(
                f"<li>[{_esc(x.get('source'))}] {_esc(x.get('title'))}</li>"
                for x in nc.get("top_news", [])[:3]
            ) or "<li>近 7 日暂无重大公开融资/IPO 异动</li>"
            p_blocks.append(f"""
            <section class="private-card">
              <h3>🔭 未上市战略雷达：{_esc(c.get('name'))} <span class="badge">{_esc(c.get('status'))}</span></h3>
              <div class="private-meta">估值锚：<b>{_esc(anchor)}</b> ｜ 目标窗口：{_esc(c.get('target_ipo_window'))} ｜ 消息热度：<b>{_esc(nc.get('score'))}分 ({_esc(nc.get('label'))})</b></div>
              <p>{_esc(c.get('core_thesis'))}</p>
              <div class="spill">🔗 <b>持仓产业链传导：</b>{_esc(spill)}</div>
              <ul class="news-list">{top_n}</ul>
            </section>
            """)
        private_html = "\n".join(p_blocks)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{_esc(market_title)} (v4 华尔街投研版)</title>
  <style>
    :root {{ --bg:#0b1020; --panel:#121a30; --border:#243050; --text:#e6ecf8; --muted:#94a3b8; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; padding:20px; background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; line-height:1.5; }}
    .wrap {{ max-width:1360px; margin:0 auto; }}
    .top {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; margin-bottom:20px; padding-bottom:14px; border-bottom:1px solid var(--border); }}
    .top h1 {{ margin:0; font-size:22px; }}
    .top-meta {{ color:var(--muted); font-size:13px; }}
    .nav-btn {{ color:#38bdf8; text-decoration:none; border:1px solid #38bdf8; padding:6px 12px; border-radius:8px; font-size:13px; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; }}
    .card, .private-card {{ background:var(--panel); border:1px solid var(--border); border-radius:14px; padding:16px; }}
    .private-card {{ margin-top:18px; border-color:#7c3aed; }}
    .card-head {{ display:flex; justify-content:space-between; gap:12px; align-items:flex-start; }}
    .sym {{ font-size:12px; color:#38bdf8; font-weight:600; }}
    .badge {{ background:#1e293b; color:#cbd5e1; padding:2px 8px; border-radius:999px; font-size:11px; margin-left:6px; }}
    .card h2 {{ margin:4px 0 2px; font-size:19px; }}
    .role {{ font-size:12px; color:var(--muted); }}
    .score-box {{ text-align:right; border-left:3px solid #38bdf8; padding-left:12px; min-width:130px; }}
    .price {{ font-size:18px; font-weight:700; }}
    .score {{ font-size:24px; font-weight:800; line-height:1.1; }}
    .score span {{ font-size:12px; color:var(--muted); }}
    .rating {{ font-size:12px; font-weight:600; }}
    .zone-bar {{ background:#0d1426; border:1px solid #1e2d4d; border-radius:10px; padding:10px 12px; margin:12px 0; }}
    .zone-pos {{ font-size:13px; margin-bottom:6px; }}
    .zone-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:8px; font-size:12px; }}
    .anchor-note {{ font-size:11px; color:var(--muted); margin-top:6px; }}
    .metrics-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin-bottom:10px; }}
    .metric {{ background:#0f172a; padding:8px; border-radius:8px; font-size:12px; display:flex; justify-content:space-between; }}
    .metric span {{ color:var(--muted); }}
    .dims-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:6px; margin-bottom:10px; }}
    .dim {{ background:#16203a; padding:5px 8px; border-radius:6px; font-size:11px; display:flex; justify-content:space-between; }}
    .tech-row {{ display:flex; justify-content:space-between; align-items:center; gap:10px; font-size:12px; color:var(--muted); margin:8px 0; }}
    .spark {{ width:180px; height:40px; }}
    .thesis-box {{ font-size:12px; background:#0f172a; padding:8px 10px; border-radius:8px; margin:8px 0; display:grid; gap:4px; }}
    .news-box {{ margin-top:10px; }}
    .sub-title {{ font-size:12px; font-weight:600; color:#93c5fd; margin:6px 0 4px; }}
    .news-list {{ margin:0; padding-left:18px; font-size:12px; }}
    .news-list li {{ margin-bottom:5px; }}
    .news-list a {{ color:#e2e8f0; text-decoration:none; }}
    .news-list a:hover {{ text-decoration:underline; color:#38bdf8; }}
    .src {{ color:#94a3b8; font-size:11px; }}
    .tag {{ background:#1d4ed8; color:#eff6ff; border-radius:4px; padding:1px 5px; font-size:10px; margin-left:4px; }}
    .news-ai {{ color:#cbd5e1; font-size:11px; margin-top:2px; background:#162238; padding:4px 6px; border-radius:6px; }}
    .playbook {{ margin-top:10px; font-size:12px; color:var(--muted); }}
    .playbook summary {{ cursor:pointer; color:#cbd5e1; font-weight:600; }}
    .muted {{ font-size:12px; color:var(--muted); }}
    .spill {{ font-size:13px; color:#a7f3d0; margin:8px 0; }}
    footer {{ margin-top:22px; text-align:center; color:var(--muted); font-size:12px; }}
    @media (max-width:600px) {{ .grid {{ grid-template-columns:1fr; }} .zone-grid,.metrics-grid,.dims-grid {{ grid-template-columns:1fr 1fr; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="top">
      <div>
        <h1>{_esc(market_title)}</h1>
        <div class="top-meta">华尔街三轨投研引擎 v4.0（FX/ADR 校准基本面 + 方程式新闻催化 + 动态估值锚）｜ 更新：{_esc(update_time)}</div>
      </div>
      <a class="nav-btn" href="{_esc(peer_link_href)}">{_esc(peer_link_label)} →</a>
    </div>
    <div class="grid">{cards_html}</div>
    {private_html}
    <footer>仅供个人投研复盘参考，不构成投资建议。数据源：长桥 OpenAPI + Yahoo Finance（多币种/ADR校准）+ 方程式新闻公开 API。</footer>
  </div>
</body>
</html>
"""
