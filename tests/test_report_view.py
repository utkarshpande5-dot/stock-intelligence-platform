"""Saved report navigation, including upgrades in a running Streamlit process."""
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from screeners.first_green import Study
from services import saved_scan, strategy_panel, first_panel, report_view


class ReportView(unittest.TestCase):
    def test_unknown_modes_fail_closed(self):
        with patch("streamlit.error") as error:
            report_view.panel(None, None, "Unsupported strategy")
            strategy_panel.show({}, "Trend formula")
            strategy_panel.show({}, "First green")
            first_panel.show({}, "Swing strategy")
            self.assertEqual(error.call_count, 4)

    def test_page_switch_and_lock(self):
        # Controlled examples exercise the UI only. No external data or real credentials.
        session = "2025-12-31"
        study = Study(None, {}, "2025-01-01").finish(session)
        table = study["exchanges"]["NSE"]["table"]
        table["pair10"].update(trades=42, mean=0.129)
        table["pair63"].update(trades=42, mean=-0.084)
        report = dict(format=1, rows=[{}], scope="Starter check", session=session,
                      started="test", trigger="Manual test", price=20, volume=50000,
                      reason="", requested=1, comparisons=study)
        key = secrets.token_urlsafe(30)
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        def body():
            self.assertFalse(list(at.exception))
            return "\n".join(item.value for item in at.markdown)

        with TemporaryDirectory() as folder, patch.object(
            saved_scan, "panel", side_effect=AssertionError("Legacy report path")
        ), patch.object(saved_scan, "FILE", Path(folder)/"private.scan"):
            saved_scan.FILE.write_bytes(saved_scan.pack(report, key))
            at = AppTest.from_file(str(app_path), default_timeout=30).run()
            at.sidebar.checkbox[0].check().run()
            at.sidebar.selectbox[0].select("Trend formula").run()
            self.assertNotIn("matched entries", body())
            at.text_input[0].set_value(key)
            at.button[0].click().run()
            self.assertIn("EMA 8 / 32 crossover", body())
            self.assertIn("**NSE** · 42 matched entries", body())
            self.assertIn("**BSE** · 0 matched entries", body())
            self.assertIn("Ten-day mean +0.129 R", body())
            self.assertIn("Trend exit mean -0.084 R", body())
            self.assertNotIn("20-day breakout", body())
            at.sidebar.selectbox[0].select("First green").run()
            self.assertIn("first green candle", body())
            self.assertNotIn("matched entries", body())
            at.sidebar.selectbox[0].select("Swing strategy").run()
            self.assertNotIn("matched entries", body())
            self.assertTrue(any("predates" in item.value for item in at.info))
            at.sidebar.selectbox[0].select("Trend formula").run()
            self.assertIn("matched entries", body())
            at.button[0].click().run()
            self.assertNotIn("matched entries", body())
            self.assertEqual(at.text_input[0].label, "Report password")

    def test_no_unpaired_comparison(self):
        exchanges = {"NSE": {"table": {"pair10": {"trades": 2}, "pair63": {"trades": 1}}}}
        with patch.object(first_panel, "st") as ui:
            first_panel.compare_exits(exchanges)
            self.assertEqual(ui.warning.call_count, 2)
            ui.write.assert_not_called()
