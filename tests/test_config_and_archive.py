import json
import os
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
    def test_config_loads_exact_9_hk_and_6_us_stocks(self):
        hk = stock_config.load_hk_stocks()
        us = stock_config.load_us_stocks()
        self.assertEqual(len(hk), 9)
        self.assertNotIn("01211.HK", hk)
        self.assertNotIn("01060.HK", hk)
        self.assertIn("09988.HK", hk)
        self.assertEqual(len(us), 6)
        self.assertTrue(all(sym.endswith(".US") for sym in us))

    def test_us_symbol_normalization_without_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "stocks.json"
            cfg.write_text(json.dumps({"us_stocks": {"NVDA": "英伟达", "TSM.US": "台积电"}}), encoding="utf-8")
            us = stock_config.load_us_stocks(cfg)
            self.assertEqual(us, {"NVDA.US": "英伟达", "TSM.US": "台积电"})

    def test_archive_bundle_is_append_only_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "output"
            out_dir.mkdir()
            (out_dir / "hk-data.json").write_text(
                json.dumps({"update_time": "2026-12-04 09:21:16", "stocks": [{"symbol": "09988.HK"}]}),
                encoding="utf-8",
            )
            (out_dir / "us-data.json").write_text(
                json.dumps({"update_time": "2026-12-04 09:21:23", "stocks": [{"symbol": "NVDA.US"}]}),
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
                    "sent_symbols": ["09988.HK"],
                    "webhook": "https://open.feishu.cn/open-apis/bot/v2/hook/should-be-stripped",
                }),
                encoding="utf-8",
            )

            bundle_root = tmp_path / "archive_bundle"
            ts1 = datetime(2026, 12, 4, 1, 21, 0, tzinfo=timezone.utc)
            ts2 = datetime(2026, 12, 4, 9, 30, 0, tzinfo=timezone.utc)
            run1 = archive_run.build_archive_bundle(out_dir, bundle_root, delivery_file, now_utc=ts1, run_id="1001")
            run2 = archive_run.build_archive_bundle(out_dir, bundle_root, delivery_file, now_utc=ts2, run_id="1002")

            self.assertNotEqual(run1, run2)
            self.assertTrue(run1.as_posix().endswith("stock-dashboards/2026-12/2026-12-04/0921_run-1001"))
            self.assertTrue(run2.as_posix().endswith("stock-dashboards/2026-12/2026-12-04/1730_run-1002"))

            meta = json.loads((run1 / "run-meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["markets"]["hk"]["stock_count"], 1)
            self.assertEqual(meta["markets"]["us"]["stock_count"], 1)
            self.assertIn("hk-data.json", meta["files_sha256"])

            delivery_text = (run1 / "delivery.json").read_text(encoding="utf-8")
            self.assertNotIn("should-be-stripped", delivery_text)
            self.assertNotIn("webhook", delivery_text)

    def test_deploy_doc_has_no_plaintext_longport_key(self):
        deploy_text = (REPO_ROOT / "DEPLOY.md").read_text(encoding="utf-8")
        self.assertNotRegex(deploy_text, re.compile(r"\b[0-9a-f]{32}\b"))
        self.assertNotIn("m_eyJ", deploy_text)


if __name__ == "__main__":
    unittest.main()
