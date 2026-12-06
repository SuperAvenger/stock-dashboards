#!/usr/bin/env python3
"""Wall Street Regime-Aware Equity Scoring & Dynamic Valuation Zone Engine (v4.0).

Supports:
  - Regime A (`mature_tech`): GARP Valuation (Fwd PE/PEG/FCF) + Growth + Quality + Catalyst + Consensus + Technicals
  - Regime B (`ai_growth_18c`, `ai_ipo`): Revenue Hypergrowth + Gross Margin/Rule-of-40 + FX-PS & Cash Runway + Model Catalysts + Adaptive IPO Technicals
  - Dynamic 3-Anchor Wall Street Valuation Zones (Entry / Fair Value / Trim + Risk/Reward Ratio)
  - Confidence Damping so sparse data cannot inflate scores
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(val)))


def _grade(score: Optional[float]) -> str:
    if score is None:
        return "N/A"
    if score >= 80:
        return "A+"
    if score >= 70:
        return "A"
    if score >= 60:
        return "B"
    if score >= 45:
        return "C"
    if score >= 30:
        return "D"
    return "F"


def compute_technical_analysis(df: pd.DataFrame, ipo_price: Optional[float] = None) -> Dict[str, Any]:
    """Adaptive technical & momentum analysis supporting both mature stocks and brand-new IPOs (<60 bars)."""
    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    vol = df["volume"].astype(float)
    bars = len(close)
    px = float(close.iloc[-1])

    # RSI(14) or shorter when brand new IPO
    rsi_period = min(14, max(5, bars - 1))
    deltas = close.diff().dropna()
    if len(deltas) >= rsi_period:
        gains = deltas.clip(lower=0).tail(rsi_period).mean()
        losses = (-deltas.clip(upper=0)).tail(rsi_period).mean()
        rsi = 100.0 if losses == 0 else (100.0 - 100.0 / (1.0 + gains / losses))
    else:
        rsi = 50.0

    # Adaptive IPO mode (< 60 trading days, e.g., Anthropic ANT.US)
    if bars < 60:
        ma5 = float(close.tail(min(5, bars)).mean())
        ma10 = float(close.tail(min(10, bars)).mean())
        vwap = float((close * vol).sum() / vol.sum()) if vol.sum() > 0 else float(close.mean())
        signal = "次新多头" if (px >= ma5 >= ma10) else ("次新承接" if px >= vwap else "次新偏弱")
        trend = "站稳VWAP上方" if px >= vwap else "VWAP下方整理"

        score = 50.0
        score += 15.0 if px >= vwap else -12.0
        score += 12.0 if px >= ma5 else -8.0
        if ipo_price and ipo_price > 0:
            vs_ipo = (px - ipo_price) / ipo_price * 100.0
            if vs_ipo >= 0:
                score += min(15.0, vs_ipo * 0.3)
            else:
                score += max(-20.0, vs_ipo * 0.8)
        else:
            vs_ipo = None
        if 40 <= rsi <= 68:
            score += 8.0
        elif rsi > 78:
            score -= 8.0

        return {
            "mode": "ipo_adaptive",
            "bars": bars,
            "score": round(_clamp(score), 1),
            "signal": signal,
            "trend": trend,
            "rsi": round(rsi, 1),
            "ma10": round(ma10, 2),
            "ma30": round(vwap, 2),
            "vwap": round(vwap, 2),
            "vs_ipo_pct": round(vs_ipo, 1) if vs_ipo is not None else None,
            "macd_trend": "次新观察",
            "high_52w": round(float(high.max()), 2),
            "low_52w": round(float(low.min()), 2),
        }

    # Standard mature trend mode
    ma10 = float(close.rolling(10).mean().iloc[-1])
    ma30 = float(close.rolling(30).mean().iloc[-1])
    ma50 = float(close.rolling(50).mean().iloc[-1])
    ma200 = float(close.rolling(200).mean().iloc[-1]) if bars >= 200 else float(close.rolling(min(100, bars)).mean().iloc[-1])

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    macd_bull = float(dif.iloc[-1]) > float(dea.iloc[-1])

    signal = "金叉" if ma10 > ma30 else "死叉"
    if px > ma10 > ma50 > ma200:
        trend = "完美多头排列"
        ma_score = 92.0
    elif px > ma50 and px > ma200:
        trend = "中长期多头"
        ma_score = 74.0
    elif px > ma30:
        trend = "短期企稳反弹"
        ma_score = 58.0
    elif px > ma200:
        trend = "长期多头回调"
        ma_score = 48.0
    else:
        trend = "弱势空头区间"
        ma_score = 26.0

    mom20 = (px / float(close.iloc[-20]) - 1.0) * 100.0
    high_52w = float(high.tail(min(252, bars)).max())
    low_52w = float(low.tail(min(252, bars)).min())
    pos_52w = (px - low_52w) / (high_52w - low_52w) * 100.0 if high_52w > low_52w else 50.0

    mom_score = _clamp(50.0 + mom20 * 1.4)
    rsi_score = 75.0 if 35 <= rsi <= 65 else (62.0 if rsi < 35 else (42.0 if rsi <= 75 else 25.0))
    macd_score = 72.0 if macd_bull else 35.0
    tech_score = 0.40 * ma_score + 0.25 * mom_score + 0.20 * rsi_score + 0.15 * macd_score

    vs_ipo = ((px - ipo_price) / ipo_price * 100.0) if (ipo_price and ipo_price > 0) else None
    return {
        "mode": "standard",
        "bars": bars,
        "score": round(_clamp(tech_score), 1),
        "signal": signal,
        "trend": trend,
        "rsi": round(rsi, 1),
        "ma10": round(ma10, 2),
        "ma30": round(ma30, 2),
        "ma50": round(ma50, 2),
        "ma200": round(ma200, 2),
        "mom_20d": round(mom20, 2),
        "pos_52w_pct": round(pos_52w, 1),
        "vs_ipo_pct": round(vs_ipo, 1) if vs_ipo is not None else None,
        "macd_trend": "多头" if macd_bull else "空头",
        "high_52w": round(high_52w, 2),
        "low_52w": round(low_52w, 2),
    }


def compute_valuation_zones(
    current_price: float,
    fundamentals: Dict[str, Any],
    tech: Dict[str, Any],
    playbook_entry: Dict[str, Any],
) -> Dict[str, Any]:
    """Wall Street 3-Anchor Valuation Zone Engine (Entry / Fair Value / Trim + Risk/Reward)."""
    va = playbook_entry.get("valuation_anchor", {})
    method = va.get("method", "forward_pe")
    bear_m = va.get("bear_multiple")
    base_m = va.get("base_multiple")
    bull_m = va.get("bull_multiple")
    ipo_price = playbook_entry.get("ipo_price")

    # 1. Fundamental multiple implied prices
    mult_bear = mult_base = mult_bull = None
    if method == "forward_pe":
        eps_basis = fundamentals.get("forward_eps")
        if not eps_basis or eps_basis <= 0:
            eps_basis = fundamentals.get("eps_ttm")
        if eps_basis and eps_basis > 0 and bear_m and base_m and bull_m:
            mult_bear = eps_basis * bear_m
            mult_base = eps_basis * base_m
            mult_bull = eps_basis * bull_m
    else:
        rev_ps = fundamentals.get("rev_per_share")
        if rev_ps and rev_ps > 0 and bear_m and base_m and bull_m:
            mult_bear = rev_ps * bear_m
            mult_base = rev_ps * base_m
            mult_bull = rev_ps * bull_m

    # 2. Clamped Wall Street analyst consensus (guards against extreme 10x outlier dispersion on 18C names)
    tgt_low = fundamentals.get("target_low")
    tgt_mean = fundamentals.get("target_mean")
    tgt_high = fundamentals.get("target_high")
    if tgt_low and (tgt_low < current_price * 0.35 or tgt_low > current_price * 1.6):
        tgt_low = None
    if tgt_mean and (tgt_mean < current_price * 0.45 or tgt_mean > current_price * 3.0):
        tgt_mean = min(tgt_mean, current_price * 2.5) if tgt_mean > current_price * 3.0 else None
    if tgt_high and tgt_high > current_price * 3.2:
        tgt_high = current_price * 2.5

    # 3. Technical / IPO floor reference
    low_52w = fundamentals.get("week52_low") or tech.get("low_52w")
    floor_candidates = [x for x in (mult_bear, tgt_low, ipo_price if (ipo_price and ipo_price <= current_price * 1.15) else None) if x and x > 0]
    if low_52w and low_52w >= current_price * 0.55:
        floor_candidates.append(low_52w)
    bear_floor = float(np.median(floor_candidates)) if floor_candidates else current_price * 0.85

    base_candidates = [x for x in (mult_base, tgt_mean) if x and x > 0]
    fair_value = float(np.mean(base_candidates)) if base_candidates else current_price * 1.15

    bull_candidates = [x for x in (mult_bull, tgt_high) if x and x > 0]
    trim_anchor = float(np.mean(bull_candidates)) if bull_candidates else fair_value * 1.25

    # Enforce monotonic ordering: bear_floor < fair_value < trim_anchor
    if fair_value <= bear_floor * 1.05:
        fair_value = bear_floor * 1.18
    if trim_anchor <= fair_value * 1.08:
        trim_anchor = fair_value * 1.22

    # Entry zone is [bear_floor * 0.94, min(bear_floor * 1.06, fair_value * 0.88)]
    entry_low = round(bear_floor * 0.94, 2)
    entry_high = round(min(bear_floor * 1.06, fair_value * 0.88), 2)
    if entry_low >= entry_high:
        entry_low = round(entry_high * 0.92, 2)

    trim_low = round(trim_anchor * 0.95, 2)
    trim_high = round(trim_anchor * 1.05, 2)
    fair_value = round(fair_value, 2)

    # Apply explicit user manual overrides if populated in wallstreet_playbook.json
    manual_entry = va.get("manual_entry_zone")
    manual_trim = va.get("manual_trim_zone")
    is_manual = False
    if isinstance(manual_entry, list) and len(manual_entry) == 2:
        entry_low, entry_high = round(float(manual_entry[0]), 2), round(float(manual_entry[1]), 2)
        is_manual = True
    if isinstance(manual_trim, list) and len(manual_trim) == 2:
        trim_low, trim_high = round(float(manual_trim[0]), 2), round(float(manual_trim[1]), 2)
        is_manual = True

    # Current zone classification & Risk/Reward Ratio
    upside_to_fair_pct = round((fair_value - current_price) / current_price * 100.0, 1)
    downside_to_floor = max(current_price - entry_low, current_price * 0.05)
    upside_to_fair = fair_value - current_price
    rr_ratio = round(max(0.0, upside_to_fair / downside_to_floor), 2)

    if current_price <= entry_high:
        position_label = "🟢 击球观察区（高安全边际）"
    elif current_price < fair_value * 0.95:
        position_label = "🟢 偏低配置区"
    elif current_price <= fair_value * 1.08:
        position_label = "🟡 合理价值中枢"
    elif current_price < trim_low:
        position_label = "🟠 偏高观察区"
    else:
        position_label = "🔴 情绪溢价/止盈观察区"

    return {
        "entry_zone": [entry_low, entry_high],
        "fair_value": fair_value,
        "trim_zone": [trim_low, trim_high],
        "upside_to_fair_pct": upside_to_fair_pct,
        "risk_reward_ratio": rr_ratio,
        "position_label": position_label,
        "anchor_label": va.get("anchor_label", "动态估值锚 + 分析师一致预期"),
        "source_mode": "manual_override" if is_manual else "wallstreet_dynamic",
    }


def _weighted_avg(parts: List[Tuple[Optional[float], float]]) -> Tuple[Optional[float], float]:
    valid = [(s, w) for s, w in parts if s is not None]
    if not valid:
        return None, 0.0
    total_w = sum(w for _, w in valid)
    possible_w = sum(w for _, w in parts)
    score = sum(s * w for s, w in valid) / total_w
    return round(_clamp(score), 1), (total_w / possible_w if possible_w else 0.0)


def score_asset_v4(
    symbol: str,
    name: str,
    current_price: float,
    fundamentals: Dict[str, Any],
    tech: Dict[str, Any],
    news_analysis: Dict[str, Any],
    playbook_entry: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute Regime-Aware Wall Street Institutional Score, Valuation Zones, and Bull/Bear Thesis."""
    regime = playbook_entry.get("regime", "mature_tech")
    is_growth_regime = regime in ("ai_growth_18c", "ai_ipo")

    # --- 1. Fundamentals Pillar ---
    if not is_growth_regime:
        # Regime A: GARP Valuation (20%) + Growth (20%) + Quality (15%)
        fwd_pe = fundamentals.get("forward_pe") or fundamentals.get("pe_ttm")
        peg = fundamentals.get("peg")
        fcf_yield = fundamentals.get("fcf_yield")
        dy = fundamentals.get("dividend_yield")

        s_pe = _clamp(95.0 - (fwd_pe - 10.0) * 2.2) if (fwd_pe is not None and fwd_pe > 0) else None
        s_peg = _clamp(95.0 - (peg - 0.6) * 32.0) if (peg is not None and peg > 0) else None
        s_fcf = _clamp(45.0 + fcf_yield * 10.0) if fcf_yield is not None else None
        s_dy = _clamp(dy * 18.0) if (dy is not None and dy >= 0) else None
        val_score, val_cov = _weighted_avg([(s_pe, 0.45), (s_peg, 0.30), (s_fcf, 0.15), (s_dy, 0.10)])

        rev_g = fundamentals.get("revenue_growth")
        earn_g = fundamentals.get("earnings_growth")
        s_rev = _clamp(40.0 + rev_g * 1.4) if rev_g is not None else None
        s_earn = _clamp(45.0 + min(earn_g, 100.0) * 0.7) if earn_g is not None else None
        gro_score, gro_cov = _weighted_avg([(s_rev, 0.55), (s_earn, 0.45)])

        roe = fundamentals.get("roe")
        gm = fundamentals.get("gross_margin")
        net_cash_r = fundamentals.get("net_cash_ratio")
        s_roe = _clamp(20.0 + min(roe, 60.0) * 1.8) if roe is not None else None
        s_gm = _clamp(15.0 + gm * 1.2) if gm is not None else None
        s_cash = _clamp(55.0 + net_cash_r * 1.5) if net_cash_r is not None else None
        qual_score, qual_cov = _weighted_avg([(s_roe, 0.40), (s_gm, 0.40), (s_cash, 0.20)])

        pillar_weights = {
            "valuation": 0.20,
            "growth": 0.20,
            "quality": 0.15,
            "catalyst": 0.15,
            "consensus": 0.10,
            "technical": 0.20,
        }
    else:
        # Regime B: AI Native 18C & New IPO (Hypergrowth + Margin/Rule40 + PS/G & Cash Runway)
        rev_g = fundamentals.get("revenue_growth")
        gm = fundamentals.get("gross_margin")
        r40 = fundamentals.get("rule_of_40")
        ps = fundamentals.get("ps_ttm")
        runway = fundamentals.get("cash_runway_months")
        net_cash_r = fundamentals.get("net_cash_ratio")

        # Hypergrowth: 50% -> 65, 150% -> 88, 250%+ -> 100
        s_rev = _clamp(45.0 + min(rev_g, 300.0) * 0.22) if rev_g is not None else None
        gro_score, gro_cov = _weighted_avg([(s_rev, 1.0)])

        # Unit economics: GM (20%->52, 40%->78, 60%->100) + Rule of 40
        s_gm = _clamp(26.0 + gm * 1.3) if gm is not None else None
        s_r40 = _clamp(35.0 + min(max(r40, -60.0), 150.0) * 0.55) if r40 is not None else None
        qual_score, qual_cov = _weighted_avg([(s_gm, 0.60), (s_r40, 0.40)])

        # PS-to-Growth + Cash Runway (never penalize negative PE!)
        s_psg = None
        if ps is not None and ps > 0 and rev_g is not None and rev_g > 10:
            ps_to_growth = ps / max(rev_g, 10.0)  # e.g., PS 42 / 283% = 0.15 -> cheap! PS 109 / 400% = 0.27 -> fair!
            s_psg = _clamp(95.0 - ps_to_growth * 95.0)
        elif ps is not None and ps > 0:
            s_psg = _clamp(85.0 - ps * 0.6)
        s_runway = None
        if runway is not None:
            s_runway = _clamp(min(100.0, runway * 3.0))
        elif net_cash_r is not None:
            s_runway = _clamp(60.0 + net_cash_r * 2.0)
        val_score, val_cov = _weighted_avg([(s_psg, 0.55), (s_runway, 0.45)])

        pillar_weights = {
            "valuation": 0.10,
            "growth": 0.20,
            "quality": 0.15,
            "catalyst": 0.25,
            "consensus": 0.10,
            "technical": 0.20,
        }

    # --- 2. Wall Street Consensus Pillar ---
    upside_pct = fundamentals.get("target_upside_pct")
    rec_mean = fundamentals.get("recommendation_mean")
    s_upside = _clamp(50.0 + min(max(upside_pct, -40.0), 80.0) * 0.75) if upside_pct is not None else None
    # Yahoo rec_mean: 1.0=Strong Buy, 2.0=Buy, 3.0=Hold, 4.0=Sell, 5.0=Strong Sell
    s_rec = _clamp(100.0 - (rec_mean - 1.0) * 25.0) if (rec_mean is not None and 1.0 <= rec_mean <= 5.0) else None
    cons_score, cons_cov = _weighted_avg([(s_upside, 0.55), (s_rec, 0.45)])

    # --- 3. News Catalyst Pillar & Technical Pillar ---
    cat_score = news_analysis.get("score", 50.0)
    tech_score = tech.get("score")

    # Combine all 6 pillars with Confidence Damping
    pillars = {
        "valuation": val_score,
        "growth": gro_score,
        "quality": qual_score,
        "catalyst": cat_score,
        "consensus": cons_score,
        "technical": tech_score,
    }
    avail_weight = sum(pillar_weights[k] for k, v in pillars.items() if v is not None)
    if avail_weight > 0:
        raw_total = sum(pillars[k] * pillar_weights[k] for k in pillars if pillars[k] is not None) / avail_weight
        # Confidence damping: smoothly damp toward 50 when coverage < 0.85
        damping = min(1.0, avail_weight / 0.85)
        total_score = round(50.0 + (raw_total - 50.0) * damping, 1)
    else:
        total_score = None

    coverage_pct = round(avail_weight * 100.0)
    confidence_label = "高" if coverage_pct >= 85 else ("中" if coverage_pct >= 65 else "低")

    # Rating & Institutional Action
    if total_score is None:
        rating, rating_color, action = "数据不足", "#6b7280", "等待数据补齐"
    elif total_score >= 75:
        rating, rating_color, action = "强推/积极配置", "#22c55e", "核心底仓 / 逢回踩加仓"
    elif total_score >= 62:
        rating, rating_color, action = "推荐/买入", "#84cc16", "分批配置 / 持有观察"
    elif total_score >= 48:
        rating, rating_color, action = "中性/持有", "#eab308", "持有观望 / 等击球区"
    elif total_score >= 35:
        rating, rating_color, action = "谨慎/减配", "#f97316", "控制仓位 / 警惕证伪红线"
    else:
        rating, rating_color, action = "回避/减持", "#ef4444", "防守为主 / 规避下行"

    zones = compute_valuation_zones(current_price, fundamentals, tech, playbook_entry)

    # Synthesize Bull vs Bear Thesis (TradingAgents style)
    bull_points: List[str] = []
    bear_points: List[str] = []
    if is_growth_regime:
        if fundamentals.get("revenue_growth") is not None and fundamentals["revenue_growth"] >= 100:
            bull_points.append(f"营收同比高速增长 +{fundamentals['revenue_growth']:.0f}%")
        if fundamentals.get("ps_ttm") is not None and fundamentals["ps_ttm"] > 80:
            bear_points.append(f"FX校准 PS 达 {fundamentals['ps_ttm']:.0f}x，估值波动剧烈")
        if playbook_entry.get("lockup_note"):
            bear_points.append(playbook_entry["lockup_note"])
    else:
        if fundamentals.get("forward_pe") is not None and fundamentals["forward_pe"] < 18:
            bull_points.append(f"Forward PE 仅 {fundamentals['forward_pe']:.1f}x，估值具备安全边际")
        if fundamentals.get("roe") is not None and fundamentals["roe"] >= 20:
            bull_points.append(f"高盈利质量 ROE {fundamentals['roe']:.1f}%")
        if fundamentals.get("revenue_growth") is not None and fundamentals["revenue_growth"] >= 20:
            bull_points.append(f"营收保持 +{fundamentals['revenue_growth']:.1f}% 强劲扩张")
        if fundamentals.get("fcf_yield") is not None and fundamentals["fcf_yield"] < 0:
            bear_points.append("资本开支高峰期致近期自由现金流承压")

    if zones["risk_reward_ratio"] >= 2.0:
        bull_points.append(f"动态盈亏比 {zones['risk_reward_ratio']}:1 具备赔率优势")
    elif zones["risk_reward_ratio"] < 1.0:
        bear_points.append(f"当前盈亏比 {zones['risk_reward_ratio']}:1 偏低，追高风险大")

    if news_analysis.get("score", 50) >= 60:
        bull_points.append(f"近7日消息面偏多（{news_analysis['label']}）")
    elif news_analysis.get("score", 50) <= 42:
        bear_points.append(f"近7日消息面承压（{news_analysis['label']}）")

    if not bull_points:
        bull_points.append(playbook_entry.get("core_thesis", "AI 产业链核心卡位标的")[:55])
    if not bear_points:
        breakers = playbook_entry.get("thesis_breakers", [])
        bear_points.append(breakers[0] if breakers else "关注行业资本开支与估值波动")

    return {
        "symbol": symbol,
        "name": name,
        "regime": regime,
        "role_in_portfolio": playbook_entry.get("role_in_portfolio", ""),
        "current_price": round(current_price, 2),
        "total_score": total_score,
        "confidence": confidence_label,
        "coverage_pct": coverage_pct,
        "rating": rating,
        "signal": rating,  # keep backward-compatible key for US dashboard consumers
        "rating_color": rating_color,
        "action": action,
        "dimensions": {
            "valuation": {"score": val_score, "grade": _grade(val_score), "weight": int(pillar_weights["valuation"] * 100)},
            "growth": {"score": gro_score, "grade": _grade(gro_score), "weight": int(pillar_weights["growth"] * 100)},
            "quality": {"score": qual_score, "grade": _grade(qual_score), "weight": int(pillar_weights["quality"] * 100)},
            "catalyst": {"score": cat_score, "grade": _grade(cat_score), "weight": int(pillar_weights["catalyst"] * 100)},
            "consensus": {"score": cons_score, "grade": _grade(cons_score), "weight": int(pillar_weights["consensus"] * 100)},
            "technical": {"score": tech_score, "grade": _grade(tech_score), "weight": int(pillar_weights["technical"] * 100)},
        },
        "fundamentals": fundamentals,
        "technical": tech,
        "news_catalyst": news_analysis,
        "valuation_zones": zones,
        "price_data": {
            "current": round(current_price, 2),
            "high_52w": fundamentals.get("week52_high") or tech.get("high_52w"),
            "low_52w": fundamentals.get("week52_low") or tech.get("low_52w"),
            "ipo_price": playbook_entry.get("ipo_price"),
            "vs_ipo_pct": tech.get("vs_ipo_pct"),
        },
        "playbook": {
            "core_thesis": playbook_entry.get("core_thesis", ""),
            "key_kpis": playbook_entry.get("key_kpis", []),
            "thesis_breakers": playbook_entry.get("thesis_breakers", []),
            "lockup_note": playbook_entry.get("lockup_note"),
        },
        "bull_case": "；".join(bull_points[:2]),
        "bear_risk": "；".join(bear_points[:2]),
        "reasons": [f"🟢 {bull_points[0]}", f"🔴 {bear_points[0]}"],
    }
