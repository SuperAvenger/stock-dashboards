#!/usr/bin/env python3
"""Multi-currency & ADR-calibrated fundamental + K-line provider (Longport + yfinance)."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    yf = None
    YF_AVAILABLE = False

from stock_config import to_yf_symbol

# Conservative fallback FX rates (only used if live FX quote is unreachable)
DEFAULT_FX_TO_USD: Dict[str, float] = {
    "USD": 1.0,
    "HKD": 1.0 / 7.78,
    "CNY": 1.0 / 7.20,
    "RMB": 1.0 / 7.20,
    "TWD": 1.0 / 32.0,
    "EUR": 1.08,
    "JPY": 1.0 / 150.0,
}

_FX_CACHE: Dict[str, float] = {}


def _safe_float(value: Any, multiplier: float = 1.0) -> Optional[float]:
    if value is None:
        return None
    try:
        num = float(value)
        if not math.isfinite(num):
            return None
        return num * multiplier
    except (TypeError, ValueError):
        return None


def get_fx_rate(from_ccy: Optional[str], to_ccy: Optional[str]) -> float:
    """Return multiplier converting 1 unit of from_ccy into to_ccy."""
    src = (from_ccy or "").strip().upper()
    dst = (to_ccy or "").strip().upper()
    if not src or not dst or src == dst:
        return 1.0
    if src == "RMB":
        src = "CNY"
    if dst == "RMB":
        dst = "CNY"
    cache_key = f"{src}->{dst}"
    if cache_key in _FX_CACHE:
        return _FX_CACHE[cache_key]

    rate: Optional[float] = None
    if YF_AVAILABLE:
        try:
            pair = f"{src}{dst}=X"
            hist = yf.Ticker(pair).history(period="5d")
            if hist is not None and not hist.empty:
                last_close = _safe_float(hist["Close"].iloc[-1])
                if last_close and last_close > 0:
                    rate = last_close
        except Exception:
            rate = None

    if rate is None:
        src_usd = DEFAULT_FX_TO_USD.get(src)
        dst_usd = DEFAULT_FX_TO_USD.get(dst)
        if src_usd and dst_usd:
            rate = src_usd / dst_usd
        else:
            rate = 1.0

    _FX_CACHE[cache_key] = rate
    return rate


def normalize_fundamentals(
    raw_info: Dict[str, Any],
    current_price: Optional[float] = None,
    adr_ratio: float = 1.0,
    fx_rate_override: Optional[float] = None,
) -> Dict[str, Any]:
    """Deterministically normalize yfinance raw info across currencies & ADR ratios.

    Fixes real-world Yahoo Finance distortions:
      - TSM (USD ADR / TWD financials, 1 ADR = 5 shares): raw PS=0.38 -> ~12.0, raw PB=68.8 -> ~13.8
      - 0100.HK MiniMax (HKD price / USD financials): raw PS=328.6 -> ~42.2
      - 9988/0700/2513.HK (HKD price / CNY financials): ~9% CNY/HKD alignment
    """
    trade_ccy = (raw_info.get("currency") or "USD").strip().upper()
    fin_ccy = (raw_info.get("financialCurrency") or trade_ccy).strip().upper()
    fx = fx_rate_override if fx_rate_override is not None else get_fx_rate(fin_ccy, trade_ccy)

    px = _safe_float(current_price) or _safe_float(raw_info.get("currentPrice")) or _safe_float(raw_info.get("regularMarketPrice"))
    mcap = _safe_float(raw_info.get("marketCap"))
    shares = _safe_float(raw_info.get("sharesOutstanding"))
    rev_raw = _safe_float(raw_info.get("totalRevenue"))
    cash_raw = _safe_float(raw_info.get("totalCash"))
    debt_raw = _safe_float(raw_info.get("totalDebt"))
    fcf_raw = _safe_float(raw_info.get("freeCashflow"))
    ebitda_raw = _safe_float(raw_info.get("ebitda"))

    rev_trade = rev_raw * fx if rev_raw is not None else None
    cash_trade = cash_raw * fx if cash_raw is not None else None
    debt_trade = debt_raw * fx if debt_raw is not None else None
    fcf_trade = fcf_raw * fx if fcf_raw is not None else None
    ebitda_trade = ebitda_raw * fx if ebitda_raw is not None else None

    # Enterprise Value in trade currency (prefer recomputed when cash/debt available so currency is guaranteed consistent)
    if mcap is not None and cash_trade is not None and debt_trade is not None:
        ev_trade = mcap + debt_trade - cash_trade
    else:
        ev_raw = _safe_float(raw_info.get("enterpriseValue"))
        # Yahoo occasionally returns EV in financialCurrency for ADRs (e.g. TSM EV in TWD!)
        if ev_raw is not None and mcap is not None and ev_raw > mcap * 3.0 and fx < 0.5:
            ev_trade = ev_raw * fx
        else:
            ev_trade = ev_raw

    # FX-calibrated PS and EV/Sales
    ps_ttm = (mcap / rev_trade) if (mcap and rev_trade and rev_trade > 0) else _safe_float(raw_info.get("priceToSalesTrailing12Months"))
    ev_to_sales = (ev_trade / rev_trade) if (ev_trade and rev_trade and rev_trade > 0) else None
    ev_to_ebitda = (ev_trade / ebitda_trade) if (ev_trade and ebitda_trade and ebitda_trade > 0) else None
    fcf_yield = (fcf_trade / mcap * 100.0) if (fcf_trade is not None and mcap and mcap > 0) else None
    fcf_margin = (fcf_trade / rev_trade * 100.0) if (fcf_trade is not None and rev_trade and rev_trade > 0) else None
    net_cash = (cash_trade - debt_trade) if (cash_trade is not None and debt_trade is not None) else None
    net_cash_ratio = (net_cash / mcap * 100.0) if (net_cash is not None and mcap and mcap > 0) else None

    # Cash runway in months (when burning cash)
    cash_runway_months: Optional[float] = None
    if cash_trade is not None and cash_trade > 0:
        if fcf_trade is not None and fcf_trade < 0:
            cash_runway_months = round((cash_trade / abs(fcf_trade)) * 12.0, 1)
        elif fcf_trade is not None and fcf_trade >= 0:
            cash_runway_months = 120.0  # Self-funding / FCF positive

    # ADR-calibrated PB
    pb_raw = _safe_float(raw_info.get("priceToBook"))
    bv_raw = _safe_float(raw_info.get("bookValue"))
    if adr_ratio > 1.0 and pb_raw is not None and pb_raw > 0:
        pb = pb_raw / adr_ratio
    elif pb_raw is not None and pb_raw > 0:
        pb = pb_raw
    else:
        pb = None

    forward_pe = _safe_float(raw_info.get("forwardPE"))
    trailing_pe = _safe_float(raw_info.get("trailingPE"))
    forward_eps = _safe_float(raw_info.get("forwardEps"))
    trailing_eps = _safe_float(raw_info.get("trailingEps"))

    # Per-share revenue in trading currency (for Regime B PS-based valuation anchors)
    rev_per_share = None
    if px and ps_ttm and ps_ttm > 0:
        rev_per_share = px / ps_ttm
    elif rev_trade and shares and shares > 0:
        rev_per_share = rev_trade / shares

    rev_growth_pct = _safe_float(raw_info.get("revenueGrowth"), 100.0)
    earn_growth_pct = _safe_float(raw_info.get("earningsGrowth"), 100.0)
    gross_margin_pct = _safe_float(raw_info.get("grossMargins"), 100.0)
    op_margin_pct = _safe_float(raw_info.get("operatingMargins"), 100.0)
    roe_pct = _safe_float(raw_info.get("returnOnEquity"), 100.0)
    debt_to_equity = _safe_float(raw_info.get("debtToEquity"), 0.01)

    # Yahoo dividendYield: in newer yfinance versions it's already %, e.g. 0.66 for 0.66%, or 0.0066 in older versions
    dy_raw = _safe_float(raw_info.get("dividendYield"))
    dividend_yield = dy_raw if (dy_raw is not None and dy_raw >= 0) else None

    # Compute PEG using Forward PE and available growth rate
    peg_ratio = None
    growth_basis = None
    if earn_growth_pct is not None and earn_growth_pct > 5:
        growth_basis = min(earn_growth_pct, 80.0)
    elif rev_growth_pct is not None and rev_growth_pct > 5:
        growth_basis = min(rev_growth_pct, 80.0)
    if forward_pe is not None and forward_pe > 0 and growth_basis:
        peg_ratio = forward_pe / growth_basis

    # Rule of 40 (Revenue Growth % + FCF Margin % or Operating Margin % fallback)
    rule_of_40 = None
    if rev_growth_pct is not None:
        margin_term = fcf_margin if fcf_margin is not None else op_margin_pct
        if margin_term is not None:
            rule_of_40 = rev_growth_pct + margin_term

    # Consensus targets & ratings
    tgt_low = _safe_float(raw_info.get("targetLowPrice"))
    tgt_mean = _safe_float(raw_info.get("targetMeanPrice"))
    tgt_high = _safe_float(raw_info.get("targetHighPrice"))
    num_analysts = raw_info.get("numberOfAnalystOpinions")
    try:
        num_analysts = int(num_analysts) if num_analysts is not None else None
    except (TypeError, ValueError):
        num_analysts = None
    rec_mean = _safe_float(raw_info.get("recommendationMean"))
    rec_key = raw_info.get("recommendationKey")
    target_upside_pct = ((tgt_mean - px) / px * 100.0) if (tgt_mean and px and px > 0) else None

    def r2(v: Optional[float]) -> Optional[float]:
        return round(v, 2) if v is not None else None

    return {
        "currency": trade_ccy,
        "financial_currency": fin_ccy,
        "fx_rate_applied": round(fx, 4),
        "adr_ratio": adr_ratio,
        "market_cap": mcap,
        "enterprise_value": ev_trade,
        "pe_ttm": r2(trailing_pe),
        "forward_pe": r2(forward_pe),
        "peg": r2(peg_ratio),
        "pb": r2(pb),
        "ps_ttm": r2(ps_ttm),
        "ev_to_sales": r2(ev_to_sales),
        "ev_to_ebitda": r2(ev_to_ebitda),
        "dividend_yield": r2(dividend_yield),
        "eps_ttm": r2(trailing_eps),
        "forward_eps": r2(forward_eps),
        "bps": r2(bv_raw),
        "rev_per_share": r2(rev_per_share),
        "revenue_growth": r2(rev_growth_pct),
        "earnings_growth": r2(earn_growth_pct),
        "gross_margin": r2(gross_margin_pct),
        "operating_margin": r2(op_margin_pct),
        "fcf_margin": r2(fcf_margin),
        "fcf_yield": r2(fcf_yield),
        "rule_of_40": r2(rule_of_40),
        "roe": r2(roe_pct),
        "debt_to_equity": r2(debt_to_equity),
        "net_cash_ratio": r2(net_cash_ratio),
        "cash_runway_months": cash_runway_months,
        "target_low": r2(tgt_low),
        "target_mean": r2(tgt_mean),
        "target_high": r2(tgt_high),
        "target_upside_pct": r2(target_upside_pct),
        "num_analysts": num_analysts,
        "recommendation_mean": r2(rec_mean),
        "recommendation_key": rec_key,
        "week52_low": r2(_safe_float(raw_info.get("fiftyTwoWeekLow"))),
        "week52_high": r2(_safe_float(raw_info.get("fiftyTwoWeekHigh"))),
        "source": "Yahoo Finance (FX/ADR Calibrated)",
    }


def fetch_fundamentals(
    symbol: str,
    current_price: Optional[float] = None,
    playbook_entry: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Fetch normalized fundamentals via yfinance with graceful fallback."""
    yf_sym = to_yf_symbol(symbol, playbook_entry)
    adr_ratio = float((playbook_entry or {}).get("adr_ratio", 1.0) or 1.0)
    raw_info: Dict[str, Any] = {}
    if YF_AVAILABLE:
        try:
            raw_info = yf.Ticker(yf_sym).info or {}
        except Exception as exc:
            print(f"⚠️ {symbol} ({yf_sym}) Yahoo Finance 基本面获取失败：{exc}")
    if not raw_info:
        out = normalize_fundamentals({}, current_price=current_price, adr_ratio=adr_ratio)
        out["source"] = "Unavailable"
        return out
    return normalize_fundamentals(raw_info, current_price=current_price, adr_ratio=adr_ratio)


def fetch_kline_with_fallback(
    symbol: str,
    bars: int = 200,
    playbook_entry: Optional[Dict[str, Any]] = None,
) -> Optional[pd.DataFrame]:
    """Fetch OHLCV K-line: try Longport first, automatically fall back to yfinance (essential for new IPOs)."""
    df = None
    try:
        from longport_simple_client import get_kline

        kline = get_kline(symbol, bars)
        if kline and len(kline) > 0:
            df = pd.DataFrame([
                {
                    "date": str(c.timestamp)[:10],
                    "open": float(c.open),
                    "high": float(c.high),
                    "low": float(c.low),
                    "close": float(c.close),
                    "volume": float(c.volume),
                }
                for c in kline
            ])
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date").sort_index()
    except Exception as exc:
        print(f"ℹ️ {symbol} 长桥 K 线不可用 ({type(exc).__name__})，尝试 Yahoo Finance 回退...")

    if df is not None and not df.empty:
        return df

    if YF_AVAILABLE:
        try:
            yf_sym = to_yf_symbol(symbol, playbook_entry)
            hist = yf.Ticker(yf_sym).history(period="1y")
            if hist is not None and not hist.empty:
                hist = hist.tail(bars).copy()
                hist.index = pd.to_datetime(hist.index).tz_localize(None)
                df = pd.DataFrame({
                    "open": hist["Open"].astype(float),
                    "high": hist["High"].astype(float),
                    "low": hist["Low"].astype(float),
                    "close": hist["Close"].astype(float),
                    "volume": hist["Volume"].astype(float),
                })
                return df.sort_index()
        except Exception as exc:
            print(f"❌ {symbol} Yahoo Finance K 线回退失败：{exc}")

    return None
