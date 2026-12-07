import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import archive_run
import stock_config


class StockConfigAndArchiveTests(unittest.TestCase):
    def test_config_loads_exact_4_hk_and_6_us_and_1_private(self):
        hk = stock_config.load_hk_stocks()
        us = stock_config.load_us_stocks()
        priv = stock_config.load_private_companies()
        self.assertEqual(set(hk.keys()), {"09988.HK", "00700.HK", "00100.HK", "02513.HK"})
        self.assertEqual(set(us.keys()), {"NVDA.US", "TSM.US", "GOOGL.US", "AMD.US", "GLW.US", "ANT.US"})
        self.assertEqual([c["id"] for c in priv], ["OPENAI"])

    def test_us_symbol_normalization_without_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "stocks.json"
            cfg.write_text(json.dumps({"us_stocks": {"NVDA": "英伟达", "GLW.US": "康宁"}}), encoding="utf-8")
            us = stock_config.load_us_stocks(cfg)
            self.assertEqual(us, {"NVDA.US": "英伟达", "GLW.US": "康宁"})

    def test_archive_bundle_includes_private_data_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "output"
            out_dir.mkdir()
            (out_dir / "hk-data.json").write_text(
                json.dumps({"update_time": "2026-12-06 16:00:10", "stocks": [{"symbol": "00100.HK"}]}),
                encoding="utf-8",
            )
            (out_dir / "us-data.json").write_text(
                json.dumps({"update_time": "2026-12-06 16:00:20", "stocks": [{"symbol": "ANT.US"}]}),
                encoding="utf-8",
            )
            (out_dir / "private-data.json").write_text(
                json.dumps({"update_time": "2026-12-06 16:00:05", "companies": [{"id": "OPENAI"}]}),
                encoding="utf-8",
            )
            (out_dir / "push-state.json").write_text(json.dumps({"hk": {}, "us": {}}), encoding="utf-8")

            delivery_file = tmp_path / "delivery-summary.json"
            delivery_file.write_text(
                json.dumps({
                    "channel": "feishu",
                    "attempted": True,
                    "delivered": True,
                    "http_status": 200,
                    "business_code": 0,
                    "sent_symbols": ["00100.HK", "ANT.US"],
                    "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/should-be-stripped",
                }),
                encoding="utf-8",
            )

            bundle_root = tmp_path / "archive_bundle"
            ts1 = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)
            run1 = archive_run.build_archive_bundle(out_dir, bundle_root, delivery_file, now_utc=ts1, run_id="2001")

            self.assertTrue(run1.as_posix().endswith("stock-dashboards/2026-12/2026-12-06/1600_run-2001"))
            meta = json.loads((run1 / "run-meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["markets"]["hk"]["stock_count"], 1)
            self.assertEqual(meta["markets"]["us"]["stock_count"], 1)
            self.assertEqual(meta["markets"]["private"]["company_count"], 1)
            self.assertIn("private-data.json", meta["files_sha256"])

            delivery_text = (run1 / "delivery.json").read_text(encoding="utf-8")
            self.assertNotIn("should-be-stripped", delivery_text)
            self.assertNotIn("webhook", delivery_text)

    def test_deploy_doc_has_no_plaintext_longport_key(self):
        deploy_text = (REPO_ROOT / "DEPLOY.md").read_text(encoding="utf-8")
        self.assertNotRegex(deploy_text, re.compile(r"\b[0-9a-f]{32}\b"))
        self.assertNotIn("m_eyJ", deploy_text)

    def test_archive_writes_step_summary_and_schedule_delay(self):
        import os
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "output"
            out_dir.mkdir()
            (out_dir / "hk-data.json").write_text(json.dumps({"stocks": [{"symbol": "00700.HK"}]}), encoding="utf-8")
            (out_dir / "us-data.json").write_text(json.dumps({"stocks": [{"symbol": "NVDA.US"}]}), encoding="utf-8")
            (out_dir / "private-data.json").write_text(json.dumps({"companies": [{"id": "OPENAI"}]}), encoding="utf-8")
            summary_file = tmp_path / "summary.md"
            ts = datetime(2026, 12, 7, 1, 45, 0, tzinfo=timezone.utc)
            with patch.dict(
                os.environ,
                {
                    "GITHUB_EVENT_NAME": "schedule",
                    "GITHUB_EVENT_SCHEDULE": "25 1 * * 1-5",
                    "GITHUB_STEP_SUMMARY": str(summary_file),
                },
            ):
                run_dir = archive_run.build_archive_bundle(out_dir, tmp_path / "bundle", now_utc=ts, run_id="3001")
            meta = json.loads((run_dir / "run-meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["schedule_delay_minutes"], 20)
            md = summary_file.read_text(encoding="utf-8")
            self.assertIn("Daily Stock Dashboards Run Summary", md)
            self.assertIn("20 min", md)


if __name__ == "__main__":
    unittest.main()
