import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import fundamental_provider as fp
import news_catalyst_engine as nce
import private_tracker
import push_to_feishu as ptf
import stock_config
import wallstreet_scoring as ws


class WallStreetV4Tests(unittest.TestCase):
    def test_playbook_covers_all_10_listed_stocks(self):
        playbook = stock_config.load_wallstreet_playbook()
        expected = set(stock_config.load_hk_stocks().keys()) | set(stock_config.load_us_stocks().keys())
        self.assertTrue(expected.issubset(set(playbook.keys())))
        for sym in expected:
            entry = playbook[sym]
            self.assertTrue(entry.get("core_thesis"))
            self.assertGreaterEqual(len(entry.get("key_kpis", [])), 2)
            self.assertGreaterEqual(len(entry.get("thesis_breakers", [])), 1)

    def test_fx_and_adr_calibration_fixes_tsm_and_minimax_ps_pb(self):
        # TSM: USD trading price, TWD financials, 1 ADR = 5 shares
        tsm_raw = {
            "currency": "USD",
            "financialCurrency": "TWD",
            "currentPrice": 358.41,
            "marketCap": 1_858_883_813_376,
            "totalRevenue": 4_944_817_553_408,
            "totalCash": 4_016_968_302_592,
            "totalDebt": 1_069_741_834_240,
            "freeCashflow": 1_042_594_725_888,
            "priceToSalesTrailing12Months": 0.376,
            "priceToBook": 68.84,
            "forwardPE": 15.31,
            "forwardEps": 23.42,
            "revenueGrowth": 0.509,
            "earningsGrowth": 0.687,
            "grossMargins": 0.658,
            "returnOnEquity": 0.419,
        }
        tsm = fp.normalize_fundamentals(tsm_raw, current_price=358.41, adr_ratio=5.0, fx_rate_override=1.0 / 32.0)
        self.assertAlmostEqual(tsm["ps_ttm"], 12.03, delta=0.2)
        self.assertAlmostEqual(tsm["pb"], 13.77, delta=0.1)

        # MiniMax 0100.HK: HKD trading price, USD financials
        mm_raw = {
            "currency": "HKD",
            "financialCurrency": "USD",
            "currentPrice": 155.4,
            "marketCap": 54_271_164_416,
            "totalRevenue": 165_182_000,
            "totalCash": 1_223_289_984,
            "totalDebt": 137_423_008,
            "priceToSalesTrailing12Months": 328.55,
            "revenueGrowth": 2.831,
            "grossMargins": 0.225,
        }
        mm = fp.normalize_fundamentals(mm_raw, current_price=155.4, adr_ratio=1.0, fx_rate_override=7.78)
        self.assertAlmostEqual(mm["ps_ttm"], 42.23, delta=0.5)
        self.assertGreater(mm["net_cash_ratio"], 10.0)

    def test_regime_b_18c_and_new_ipo_adaptive_scoring(self):
        # 11-bar brand new IPO dataframe (like Anthropic ANT.US)
        dates = pd.date_range("2026-11-19", periods=11, freq="B")
        df = pd.DataFrame({
            "open": [100 + i * 2 for i in range(11)],
            "high": [104 + i * 2 for i in range(11)],
            "low": [98 + i * 2 for i in range(11)],
            "close": [102 + i * 2.4 for i in range(11)],
            "volume": [10_000_000] * 11,
        }, index=dates)
        tech = ws.compute_technical_analysis(df, ipo_price=83.0)
        self.assertEqual(tech["mode"], "ipo_adaptive")
        self.assertEqual(tech["bars"], 11)
        self.assertGreater(tech["vs_ipo_pct"], 40.0)

        playbook = stock_config.load_wallstreet_playbook()
        ant_fund = fp.normalize_fundamentals({
            "currency": "USD",
            "financialCurrency": "USD",
            "currentPrice": 126.0,
            "marketCap": 1_684_000_000_000,
            "totalRevenue": 35_282_000_000,
            "totalCash": 131_845_000_000,
            "totalDebt": 134_986_000_000,
            "revenueGrowth": 11.27,
            "grossMargins": 0.223,
            "targetLowPrice": 90.0,
            "targetMeanPrice": 131.09,
            "targetHighPrice": 300.0,
            "recommendationMean": 1.61,
        }, current_price=126.0, fx_rate_override=1.0)
        news = {"score": 68.0, "label": "强利好催化", "has_material_catalyst": True, "top_news": []}
        res = ws.score_asset_v4("ANT.US", "Anthropic", 126.0, ant_fund, tech, news, playbook["ANT.US"])
        self.assertGreater(res["total_score"], 60.0)
        z = res["valuation_zones"]
        self.assertLess(z["entry_zone"][0], z["entry_zone"][1])
        self.assertLess(z["entry_zone"][1], z["fair_value"])
        self.assertLess(z["fair_value"], z["trim_zone"][0])

    def test_equation_news_filters_crypto_spam_and_scores_catalysts(self):
        self.assertTrue(nce._is_crypto_noise("OKX将上线AGPU、AMDL的TradFi永续合约", ["main"]))
        self.assertTrue(nce._is_crypto_noise("币安交易所新增Tencent、Minimax bStocks现货", ["binance"]))
        self.assertFalse(nce._is_crypto_noise("Corning signs $6 billion optical fiber supply agreement with Meta", ["tradfi"]))

        now = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
        scored = nce.score_news_items([
            {
                "title": "Corning signs $6 billion multi-year supply agreement with Meta for AI data centers",
                "title_en": "Corning signs $6 billion multi-year supply agreement with Meta",
                "ai_summary": "康宁与Meta签署最高60亿美元多年光纤供货协议",
                "source": "方程式新闻",
                "url": "https://eqn.news/tradfi/99999",
                "published_at": "2026-12-06T02:00:00Z",
            }
        ], now_utc=now)
        self.assertGreater(scored["score"], 60.0)
        self.assertTrue(scored["has_material_catalyst"])
        self.assertEqual(scored["top_news"][0]["source"], "方程式新闻")

    def test_private_spillover_and_feishu_v4_formatting(self):
        spill = private_tracker.infer_spillover(
            {"top_news": [{"title": "OpenAI expands Stargate data center compute cluster", "ai_summary": ""}]},
            {"capex_infra_bullish": ["NVDA.US", "TSM.US", "GLW.US"], "model_competition_watch": ["ANT.US"]},
        )
        self.assertTrue(any("NVDA.US" in s for s in spill))

        priv_lines = ptf.format_private_section({
            "companies": [{
                "name": "OpenAI",
                "status": "未上市",
                "valuation_anchor": {"anchor_summary": "$852B-$1.25T"},
                "news_catalyst": {"score": 62.0, "label": "偏利好", "top_news": [{"source": "方程式新闻", "title": "OpenAI Stargate 扩建"}]},
                "spillover_notes": spill,
            }]
        })
        self.assertTrue(any("OpenAI" in l for l in priv_lines))


if __name__ == "__main__":
    unittest.main()
