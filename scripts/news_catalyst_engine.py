#!/usr/bin/env python3
"""Keyless institutional news & catalyst engine.

Primary source: Equation News (方程式新闻, https://api.eqn.news/public/v1/news, free, keyless, built-in AI overview).
Secondary supplements: yfinance Ticker news + bilingual Google News RSS + official AI blog RSS.
"""

from __future__ import annotations

import math
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple

import requests

try:
    import feedparser
    FEEDPARSER_AVAILABLE = True
except ImportError:
    feedparser = None
    FEEDPARSER_AVAILABLE = False

try:
    import yfinance as yf
    YF_AVAILABLE = True
except ImportError:
    yf = None
    YF_AVAILABLE = False

from stock_config import to_yf_symbol

EQN_API_BASE = "https://api.eqn.news/public/v1/news"
REQUEST_TIMEOUT = 12
LOOKBACK_DAYS = 7

# Filter pure crypto-exchange listing / futures spam on Equation News
CRYPTO_NOISE_CHANNELS = {"binance", "earn", "oi", "pricechange", "tier2", "tier3", "hl"}
CRYPTO_NOISE_PATTERNS = (
    "永续合约",
    "闪兑交易对",
    "bstocks",
    "挂单手续费",
    "perpetual contract",
    "okx将上线",
    "币安交易所新增",
    "@cz_binance",
    "bybit",
    "upbit",
    "bithumb",
)

# Institutional bilingual catalyst scoring lexicon: (pattern, weight, tag)
POSITIVE_CATALYSTS: List[Tuple[str, float, str]] = [
    (r"beat|beats|exceeds expectations|record revenue|raises guidance|raised outlook|超预期|上调指引|业绩大增|净利大增|营收大增", 1.8, "财报/指引超预期"),
    (r"multi-year|billion.*deal|billion.*agreement|supply agreement|partnership with|扩产|长单|战略合作|大单|中标", 1.5, "大单/战略合作"),
    (r"nasdaq[- ]100|s&p 500|index inclusion|纳入.*指数|快轨纳入", 1.3, "指数纳入资金流"),
    (r"upgrade|outperform|overweight|price target raised|raises target|上调目标价|上调评级|强烈推荐|买入评级", 1.2, "大行上调评级/目标价"),
    (r"buyback|share repurchase|dividend hike|special dividend|回购|增持|提高分红", 1.1, "回购/股东回报"),
    (r"launches|unveils|new model|next-gen|breakthrough|发布.*模型|全新模型|量产|突破", 0.9, "重磅产品/技术催化"),
    (r"funding|valuation.*trillion|s-1|ipo filing|融资|估值", 0.8, "资本/估值进展"),
]

NEGATIVE_CATALYSTS: List[Tuple[str, float, str]] = [
    (r"miss|misses|cuts guidance|lowered outlook|revenue falls|profit plunges|不及预期|下调指引|业绩下滑|亏损扩大|暴雷", -1.8, "业绩/指引不及预期"),
    (r"antitrust|export control|sanction|ban|probe|investigation|lawsuit|doj|反垄断|出口管制|制裁|调查|禁令|起诉", -1.6, "监管/管制风险"),
    (r"downgrade|underperform|underweight|price target cut|cuts target|下调目标价|下调评级|卖出评级", -1.2, "大行下调评级/目标价"),
    (r"lockup|secondary offering|dilution|insider selling|减持|解禁|配售|增发|摊薄", -1.1, "解禁/减持/稀释压力"),
    (r"delay|delays|recall|outage|price war|margin pressure|推迟|延迟|价格战|毛利承压|离职", -0.9, "交付/竞争/经营逆风"),
    (r"espionage|spy|间谍|指控", -1.2, "地缘/合规舆情风险"),
]


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    s = str(raw).strip()
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(s)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _is_crypto_noise(title: str, channels: Optional[List[str]] = None) -> bool:
    low = (title or "").lower()
    if any(p in low for p in CRYPTO_NOISE_PATTERNS):
        return True
    ch = set(c.lower() for c in (channels or []))
    if ch and ch.issubset(CRYPTO_NOISE_CHANNELS):
        return True
    return False


def _extract_eqn_ai_summary(item: Dict[str, Any]) -> Optional[str]:
    """Extract built-in Chinese AI overview from Equation News when status is ready."""
    ai = item.get("ai")
    if not isinstance(ai, dict):
        return None
    overview = ai.get("overview")
    if isinstance(overview, dict) and overview.get("status") == "ready":
        zh = overview.get("zh")
        if isinstance(zh, dict):
            paragraphs = zh.get("paragraphs", [])
            if isinstance(paragraphs, list) and paragraphs:
                first_text = str(paragraphs[0].get("text", "")).strip()
                if first_text:
                    return first_text[:180]
    summary = ai.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()[:180]
    return None


def fetch_equation_news(queries: List[str], limit_per_query: int = 8) -> List[Dict[str, Any]]:
    """Fetch keyless real-time TradFi/AI news from Equation News REST API."""
    results: List[Dict[str, Any]] = []
    seen_nos = set()
    for q in queries[:3]:
        q_clean = str(q).strip()
        if not q_clean:
            continue
        try:
            resp = requests.get(
                EQN_API_BASE,
                params={"query": q_clean, "limit": limit_per_query},
                headers={"User-Agent": "stock-dashboards-v4/1.0"},
                timeout=REQUEST_TIMEOUT,
            )
            if resp.status_code != 200:
                continue
            payload = resp.json()
            for item in payload.get("items", []):
                no = item.get("no")
                if no in seen_nos:
                    continue
                seen_nos.add(no)
                zh = str(item.get("zh") or "").strip()
                en = str(item.get("en") or "").strip()
                title = (zh or en).replace("\n", " ").strip()
                channels = item.get("channels") or []
                if not title or _is_crypto_noise(title, channels):
                    continue
                pub = _parse_iso_utc(item.get("time"))
                ai_summary = _extract_eqn_ai_summary(item)
                results.append({
                    "title": title[:160],
                    "title_en": en[:160],
                    "ai_summary": ai_summary,
                    "source": "方程式新闻",
                    "url": item.get("url") or item.get("source_url") or "",
                    "published_at": pub.isoformat() if pub else None,
                    "_dt": pub,
                })
        except Exception:
            continue
    return results


def fetch_yfinance_news(symbol: str, playbook_entry: Optional[Dict[str, Any]] = None, limit: int = 6) -> List[Dict[str, Any]]:
    """Fetch company-specific news from yfinance Ticker.news (keyless)."""
    if not YF_AVAILABLE:
        return []
    yf_sym = to_yf_symbol(symbol, playbook_entry)
    results: List[Dict[str, Any]] = []
    try:
        items = yf.Ticker(yf_sym).news or []
        for raw in items[:limit]:
            content = raw.get("content") if isinstance(raw.get("content"), dict) else raw
            title = str(content.get("title") or "").strip()
            if not title:
                continue
            pub_raw = content.get("pubDate") or content.get("providerPublishTime")
            pub_dt = None
            if isinstance(pub_raw, (int, float)):
                pub_dt = datetime.fromtimestamp(pub_raw, tz=timezone.utc)
            else:
                pub_dt = _parse_iso_utc(str(pub_raw)) if pub_raw else None
            url = ""
            canonical = content.get("canonicalUrl")
            if isinstance(canonical, dict):
                url = canonical.get("url") or ""
            elif content.get("link"):
                url = str(content.get("link"))
            provider = content.get("provider")
            src_name = provider.get("displayName") if isinstance(provider, dict) else (content.get("publisher") or "Yahoo Finance")
            results.append({
                "title": title[:160],
                "title_en": title[:160],
                "ai_summary": None,
                "source": str(src_name),
                "url": url,
                "published_at": pub_dt.isoformat() if pub_dt else None,
                "_dt": pub_dt,
            })
    except Exception:
        pass
    return results


def fetch_google_news_rss(queries: List[str], limit_per_query: int = 4) -> List[Dict[str, Any]]:
    """Fetch targeted equity/company news from free Google News RSS."""
    if not FEEDPARSER_AVAILABLE:
        return []
    results: List[Dict[str, Any]] = []
    for q in queries[:2]:
        q_clean = str(q).strip()
        if not q_clean:
            continue
        is_zh = any("\u4e00" <= ch <= "\u9fff" for ch in q_clean)
        hl, gl, ceid = ("zh-CN", "CN", "CN:zh-Hans") if is_zh else ("en-US", "US", "US:en")
        url = (
            f"https://news.google.com/rss/search?"
            f"q={urllib.parse.quote(q_clean + ' when:7d')}&hl={hl}&gl={gl}&ceid={ceid}"
        )
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                continue
            feed = feedparser.parse(resp.text)
            for entry in feed.entries[:limit_per_query]:
                title = str(entry.get("title") or "").strip()
                if not title or _is_crypto_noise(title):
                    continue
                pub_dt = _parse_iso_utc(entry.get("published"))
                results.append({
                    "title": title[:160],
                    "title_en": "" if is_zh else title[:160],
                    "ai_summary": None,
                    "source": "Google News",
                    "url": str(entry.get("link") or ""),
                    "published_at": pub_dt.isoformat() if pub_dt else None,
                    "_dt": pub_dt,
                })
        except Exception:
            continue
    return results


def fetch_official_rss(urls: List[str], source_label: str = "Official Blog", limit: int = 5) -> List[Dict[str, Any]]:
    if not FEEDPARSER_AVAILABLE:
        return []
    results: List[Dict[str, Any]] = []
    for url in urls:
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                continue
            feed = feedparser.parse(resp.text)
            for entry in feed.entries[:limit]:
                title = str(entry.get("title") or "").strip()
                if not title:
                    continue
                pub_dt = _parse_iso_utc(entry.get("published") or entry.get("updated"))
                results.append({
                    "title": title[:160],
                    "title_en": title[:160],
                    "ai_summary": None,
                    "source": source_label,
                    "url": str(entry.get("link") or ""),
                    "published_at": pub_dt.isoformat() if pub_dt else None,
                    "_dt": pub_dt,
                })
        except Exception:
            continue
    return results


def score_news_items(
    items: List[Dict[str, Any]],
    now_utc: Optional[datetime] = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> Dict[str, Any]:
    """Deduplicate, time-decay score, and summarize recent news catalysts (0-100, neutral=50)."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = now - timedelta(days=lookback_days)

    deduped: List[Dict[str, Any]] = []
    seen_titles = set()
    for it in items:
        title = str(it.get("title") or "").strip()
        norm_key = re.sub(r"\W+", "", title.lower())[:50]
        if not norm_key or norm_key in seen_titles:
            continue
        dt = it.get("_dt")
        if dt is None and it.get("published_at"):
            dt = _parse_iso_utc(it["published_at"])
        if dt is not None and dt < cutoff:
            continue
        seen_titles.add(norm_key)

        combined_text = f"{title} {it.get('title_en') or ''} {it.get('ai_summary') or ''}".lower()
        raw_impact = 0.0
        tags: List[str] = []
        for pat, weight, tag in POSITIVE_CATALYSTS:
            if re.search(pat, combined_text, re.IGNORECASE):
                raw_impact += weight
                tags.append(tag)
        for pat, weight, tag in NEGATIVE_CATALYSTS:
            if re.search(pat, combined_text, re.IGNORECASE):
                raw_impact += weight
                tags.append(tag)

        # Clamp single-article impact to [-2.0, +2.0]
        raw_impact = max(-2.0, min(2.0, raw_impact))
        age_days = max(0.0, (now - dt).total_seconds() / 86400.0) if dt else 3.0
        decay = math.exp(-0.30 * age_days)
        weighted_impact = raw_impact * decay

        deduped.append({
            "title": title,
            "ai_summary": it.get("ai_summary"),
            "source": it.get("source", "News"),
            "url": it.get("url", ""),
            "published_at": dt.isoformat().replace("+00:00", "Z") if dt else None,
            "impact": round(raw_impact, 2),
            "weighted_impact": round(weighted_impact, 3),
            "tags": tags[:2],
        })

    # Sort by |weighted_impact| then recency, preferring Equation News / AI summaries
    deduped.sort(
        key=lambda x: (
            abs(x["weighted_impact"]),
            1 if x.get("ai_summary") else 0,
            x.get("published_at") or "",
        ),
        reverse=True,
    )

    total_weighted = sum(x["weighted_impact"] for x in deduped[:8])
    # Smoothly map net catalyst signal into [10, 90] with baseline 50 (no news = neutral 50)
    catalyst_score = round(max(10.0, min(90.0, 50.0 + total_weighted * 12.0)), 1)

    if catalyst_score >= 68:
        label = "强利好催化"
    elif catalyst_score >= 56:
        label = "偏利好"
    elif catalyst_score > 44:
        label = "中性平稳"
    elif catalyst_score > 32:
        label = "偏利空"
    else:
        label = "强风险预警"

    has_material = any(abs(x["impact"]) >= 1.2 for x in deduped[:5])
    return {
        "score": catalyst_score,
        "label": label,
        "net_impact": round(total_weighted, 2),
        "news_count_7d": len(deduped),
        "has_material_catalyst": has_material,
        "top_news": deduped[:3],
    }


def analyze_asset_news(
    symbol: str,
    playbook_entry: Optional[Dict[str, Any]] = None,
    include_yfinance: bool = True,
    official_rss: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Aggregate Equation News (primary) + yfinance + Google News RSS for one asset."""
    nq = (playbook_entry or {}).get("news_queries", {})
    eqn_queries = nq.get("eqn", [])
    rss_queries = nq.get("rss", [])

    items: List[Dict[str, Any]] = []
    if eqn_queries:
        items.extend(fetch_equation_news(eqn_queries))
    if include_yfinance:
        items.extend(fetch_yfinance_news(symbol, playbook_entry))
    if rss_queries:
        items.extend(fetch_google_news_rss(rss_queries))
    if official_rss:
        items.extend(fetch_official_rss(official_rss, source_label="Official Blog"))

    return score_news_items(items)
