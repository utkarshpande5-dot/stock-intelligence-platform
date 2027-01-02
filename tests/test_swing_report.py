"""Forward-only comparison with synthetic dates, marks and encrypted reports."""

from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from services import saved_scan, swing
from services.swing_report import compare_cash


def sessions(n):
    days = [date(2026, 12, 30)]
    for _ in range(n - 1):
        days.append(swing.following(days[-1]))
    return [d.isoformat() for d in days]


def account(days, values):
    book = swing.blank()
    book["through"] = days[-1]
    book["daily"] = [
        dict(date=d, nav=v, missed=False) for d, v in zip(days, values, strict=True)
    ]
    return book


def sample():
    days = sessions(5)
    rank = account(days, [600000, 400000, 440000, 396000, 420000])
    rank["closed"] = [{"end": d} for d in days[:3]]
    return dict(
        session=days[-1],
        format=1,
        rows=[],
        swings={"Rank only": rank, "Pullback": account(days, [500000] * 5)},
        smc={swing.SMC: account(days[1:], [500000, 490000, 480000, 510000])},
    )


class ForwardReport(TestCase):
    def test_shared_dates_rebase_each_account_and_reset_drawdown(self):
        doc = sample()
        before = deepcopy(doc)
        report = compare_cash(doc)
        self.assertEqual(report["days"], sessions(5)[1:])
        rank, pullback, smc = report["results"]
        self.assertEqual(rank, {
            "Rule": "Rank only", "Return %": 5.0, "Drawdown %": -10.0, "Exits": 1
        })
        self.assertEqual(pullback["Return %"], 0)
        self.assertEqual(smc["Return %"], 2)
        self.assertEqual(smc["Drawdown %"], -4)
        self.assertEqual(doc, before)

    def test_missing_marks_even_if_all_rules_skip_the_same_session(self):
        doc = sample()
        for book in [*doc["swings"].values(), doc["smc"][swing.SMC]]:
            del book["daily"][-2]
        report = compare_cash(doc)
        self.assertFalse(report["results"])
        self.assertTrue(all("2027-01-04" in r["Status"] for r in report["coverage"]))
        self.assertFalse(report["checks"])

    def test_paused_legacy_stale_and_bad_values(self):
        for case, status in [
            ("paused", "Paused"), ("legacy", "Waiting"), ("behind", "Behind"),
            ("duplicate", "Invalid history"), ("unordered", "Invalid history"),
            ("bad_mark", "Invalid history"), ("through", "Invalid history"),
        ]:
            with self.subTest(case=case):
                doc = sample()
                b = doc["smc"][swing.SMC]
                if case == "paused":
                    doc["smc"]["error"] = "private diagnostic"
                elif case == "legacy":
                    del doc["smc"]
                elif case == "behind":
                    b["daily"].pop()
                    b["through"] = b["daily"][-1]["date"]
                elif case == "duplicate":
                    b["daily"].append(b["daily"][-1])
                elif case == "unordered":
                    b["daily"].reverse()
                elif case == "bad_mark":
                    b["daily"][0]["nav"] = float("nan")
                else:
                    b["through"] = None
                report = compare_cash(doc)
                self.assertEqual(report["coverage"][-1]["Status"], status)
                self.assertFalse(report["results"])
                self.assertNotIn("private diagnostic", repr(report))

    def test_missed_decisions_and_skips_use_different_date_boundaries(self):
        doc = sample()
        rank = doc["swings"]["Rank only"]
        days = sessions(5)
        for i in [0, 1, 4]:
            rank["daily"][i]["missed"] = True
        rank["skipped"] = [
            dict(due=days[1], reason="No opening print"),
            dict(due=days[2], reason="Share event"),
            dict(due=days[-1], reason="No opening print"),
        ]
        report = compare_cash(doc)
        self.assertEqual(report["checks"][0], {
            "Rule": "Rank only", "Missed reviews": 1, "Skipped": 2, "Missing open": 1
        })
        self.assertEqual(report["checks"][1]["Missed reviews"], 0)
        self.assertEqual(report["results"][0]["Return %"], 5.0)

    def test_accounting_and_missed_review_use_recorded_values(self):
        first, second, last = map(date.fromisoformat, sessions(3))
        doc = dict(session=last.isoformat(), swings={}, smc={})
        candidate = dict(key="K", price=100, atr=2, reversal=True, level=99)
        bar = dict(open=100, low=99, high=101, close=100)
        for rule in (*swing.RULES, swing.SMC):
            book = swing.blank()
            doc["smc" if rule == swing.SMC else "swings"][rule] = book
            swing.advance(book, rule, first, {}, {}, [candidate], second)
            swing.advance(book, rule, second, {"K": bar}, {}, None, last)
            swing.advance(book, rule, last, {"K": bar}, {}, [], swing.following(last))
        report = compare_cash(doc)
        held = doc["smc"][swing.SMC]["held"]["K"]
        loss = held["cost"] - held["qty"] * 100
        self.assertGreater(loss, 0)
        for row in report["results"]:
            self.assertEqual(row["Exits"], 0)
            self.assertEqual(row["Return %"], round(-100 * loss / swing.CAPITAL, 3))
        self.assertEqual([r["Missed reviews"] for r in report["checks"]], [1, 1, 1])

    def test_exact_windows_respect_calendar_and_include_starting_mark(self):
        days = sessions(64)
        self.assertNotIn("2027-01-26", days)
        doc = sample()
        doc["session"] = days[-1]
        for group in [doc["swings"], doc["smc"]]:
            for key in group:
                group[key] = account(days, [500000 + 1000 * i for i in range(64)])
        for span in (21, 63):
            result = compare_cash(doc, span)
            self.assertEqual(result["days"], days[-span - 1:])
            expected = 100 * (563 / (563 - span) - 1)
            self.assertEqual(result["results"][0]["Return %"], round(expected, 3))
        doc["smc"][swing.SMC]["daily"].pop(0)
        self.assertFalse(compare_cash(doc, 63)["results"])
        self.assertTrue(compare_cash(doc, 21)["results"])
        doc["smc"][swing.SMC]["daily"] = doc["smc"][swing.SMC]["daily"][-1:]
        self.assertFalse(compare_cash(doc)["results"])

    def test_dashboard_locked_period_change_and_paused_refresh(self):
        doc = sample()
        password = "temporary fixture for screen tests"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "demo.scan"
            path.write_bytes(saved_scan.pack(doc, password))
            with patch.object(saved_scan, "FILE", path):
                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "app.py"),
                    default_timeout=30,
                ).run()
                app.sidebar.radio[0].set_value("Swing research").run()
                self.assertFalse(app.dataframe)
                app.text_input[0].set_value(password)
                app.button[0].click().run()
                app.main.radio[0].set_value("Forward comparison").run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.dataframe), 2)
                self.assertEqual(list(app.dataframe[0].value["Return %"]), [5, 0, 2])
                self.assertFalse(app.warning)
                app.selectbox[0].set_value("Last 21 sessions").run()
                self.assertIn("18", app.info[0].value)
                self.assertNotIn("Return %", app.dataframe[0].value.columns)
                app.selectbox[0].set_value("Shared history").run()
                doc["smc"]["error"] = "private diagnostic"
                path.write_bytes(saved_scan.pack(doc, password))
                app.run()
                self.assertFalse(app.dataframe)
                app.text_input[0].set_value(password)
                app.button[0].click().run()
                app.main.radio[0].set_value("Forward comparison").run()
                self.assertFalse(app.exception)
                self.assertIn("paused", app.warning[0].value)
                self.assertNotIn("Return %", app.dataframe[0].value.columns)
                app.sidebar.button[0].click().run()
                self.assertFalse(app.dataframe)
