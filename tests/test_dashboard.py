from pathlib import Path
from datetime import date
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from services import saved_scan, portfolio


class Dashboard(unittest.TestCase):
    def test_six_views_and_relock(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "latest.scan"
            pwd = "test-passphrase-for-local-tests"
            old = dict(session="2026-12-29", format=1, rows=[])
            path.write_bytes(saved_scan.pack(old, pwd))
            with patch.object(saved_scan, "FILE", path):
                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "app.py"),
                    default_timeout=30,
                ).run()
                self.assertEqual(
                    app.sidebar.radio[0].options,
                    [
                        "Portfolios",
                        "Performance",
                        "Trade history",
                        "AI strategy lab",
                        "F&O scanner",
                        "Swing research",
                    ],
                )
                app.text_input[0].set_value(pwd)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertTrue(app.info, repr(app))
                self.assertIn("predates", app.info[0].value)
                books = {k: portfolio.account() for k in portfolio.BOOKS}
                for k, b in books.items():
                    for day in [date(2026, 12, 31), date(2027, 1, 1)]:
                        portfolio.advance(
                            b,
                            k,
                            day,
                            {"K": dict(symbol="TEST", open=200, close=210)},
                            {},
                            (105, 100, 90),
                            [dict(key="K", symbol="TEST", atr=0.04, close=200)],
                        )
                new = dict(
                    format=1,
                    rows=[],
                    session="2027-01-01",
                    paper_version=4,
                    books=books,
                    saved="Test",
                    index=[105, 100, 90],
                    quotes=1000,
                    rank_count=200,
                    tri={"2026-12-31": 100, "2027-01-01": 101},
                    lab={"error": "Waiting"},
                    lab_history=[],
                )
                path.write_bytes(saved_scan.pack(new, pwd))
                app.run()
                self.assertTrue(app.text_input)
                app.text_input[0].set_value(pwd)
                app.button[0].click().run()
                for mode in app.sidebar.radio[0].options:
                    app.sidebar.radio[0].set_value(mode).run()
                    self.assertFalse(app.exception)
                    self.assertEqual(app.title[0].value, mode)
                app.sidebar.button[0].click().run()
                self.assertTrue(app.text_input)
                self.assertFalse(app.dataframe)
