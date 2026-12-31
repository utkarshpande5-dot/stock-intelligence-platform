import json
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

from services import swing as s, options as o, saved_scan

D = date(2026, 12, 30)
N = s.following(D)
T = s.following(N)
RULE = "Pullback"
NAME = dict(key="K", symbol="ALPHA", close=100.0, atr=0.02)
IDEA = s.candidate(NAME, 1, [104, 102, 98, 100], 99, False)
BAR = dict(open=100.0, high=101.0, low=99.0, close=100.0)


def planned():
    b = s.blank()
    s.advance(b, RULE, D, {}, {}, [IDEA], N)
    return b


def filled():
    b = planned()
    s.advance(b, RULE, N, {"K": BAR}, {}, [IDEA], T)
    return b


def option_fill(close=9):
    b = o.blank()
    p = dict(
        symbol="TEST",
        expiry="2027-01-25",
        strike=100,
        kind="PE",
        lot=100,
        token="301",
        trigger=10,
        maximum=10.3,
        due=D.isoformat(),
    )
    b["plan"] = [p]
    quote = dict(p, token=301, open=10, low=8.75, high=11, close=close)
    o.settle_day(b, D, pd.DataFrame([quote]))
    return b, quote


class SwingTests(unittest.TestCase):
    def test_entry_filters_and_slots(self):
        self.assertTrue(IDEA["reversal"])
        for closes, opening, change in [
            ([104, 102, 99, 100], 100, False),
            ([104, 102, 99, 100], 98, True),
            ([104, 102, 101, 100], 98, False),
            ([104, 103, 104, 105], 102, False),
        ]:
            self.assertFalse(s.candidate(NAME, 1, closes, opening, change)["reversal"])
        ideas = [dict(IDEA, key=str(i), reversal=i != 0) for i in range(4)]
        for rule, keys in [("Rank only", ["0", "1"]), ("Pullback", ["1", "2"])]:
            book = s.blank()
            s.advance(book, rule, D, {}, {}, ideas, N)
            self.assertEqual([p["key"] for p in book["plan"]], keys)
            self.assertEqual(book["cash"], s.CAPITAL)
            self.assertFalse(book["held"])
        self.assertEqual(s.select(None, {}, [NAME], (90, 95, 90)), [])
        self.assertFalse(filled()["plan"])

    def test_gap_skip_and_missing_open(self):
        for quotes in [{}, {"K": dict(BAR, open=101.01)}]:
            b = planned()
            s.advance(b, RULE, N, quotes, {}, [], T)
            self.assertEqual(len(b["skipped"]), 1)
            self.assertEqual(b["cash"], s.CAPITAL)
        with self.assertRaises(ValueError):
            s.advance(planned(), RULE, T, {"K": BAR}, {}, [], s.following(T))

    def test_risk_after_charges_and_order(self):
        for low, r, ambiguous in [(99, 2, False), (96, -1, True)]:
            b = planned()
            s.advance(b, RULE, N, {"K": dict(BAR, high=109, low=low)}, {}, [], T)
            trade = b["closed"][0]
            self.assertLessEqual(trade["cost"], 25000)
            self.assertLessEqual(trade["risk"], 1250)
            self.assertAlmostEqual(trade["net"], r * trade["risk"])
            self.assertAlmostEqual(b["cash"], s.CAPITAL + trade["net"])
            self.assertEqual(trade["ambiguous"], ambiguous)
        b = filled()
        s.advance(b, RULE, T, {"K": dict(BAR, open=90, low=89)}, {}, [], s.following(T))
        self.assertLess(b["closed"][0]["net"], -b["closed"][0]["risk"])
        self.assertEqual(b["closed"][0]["reason"], "Gap below stop")
        self.assertLess(s.drawdown(b), 0)

    def test_share_change_and_timeout(self):
        b = filled()
        qty = b["held"]["K"]["qty"]
        d = T
        for i in range(9):
            bar = {k: v / 2 for k, v in BAR.items()}
            s.advance(
                b,
                RULE,
                d,
                {"K": bar},
                {"K": {"factor": 2}} if i == 0 else {},
                [],
                s.following(d),
            )
            d = s.following(d)
        self.assertFalse(b["held"])
        x = b["closed"][0]
        self.assertEqual(
            (x["reason"], x["qty"], x["sessions"]), ("10th close", qty * 2, 10)
        )
        self.assertLess(x["net"], 0)

    def test_missed_and_duplicate_runs(self):
        old = {r: planned() for r in s.RULES}
        q = pd.DataFrame(
            [
                dict(BAR, key=k, date=pd.Timestamp(day))
                for k in ["K", *range(1000)]
                for day in (N, T)
            ]
        )
        current = s.update_cash(old, T, q, {}, (1, 2, 3), [])
        self.assertEqual(old[RULE], planned())
        b = current[RULE]
        self.assertEqual(b["held"]["K"]["sessions"], 2)
        self.assertTrue(b["daily"][-2]["missed"])
        self.assertFalse(b["plan"])
        self.assertEqual(s.update_cash(current, T, None, None, None, None), current)
        self.assertEqual(json.loads(json.dumps(current, allow_nan=False)), current)
        with self.assertRaises(ValueError):
            s.update_cash(old, T, q, {T: {"K": {"blocked": True}}}, (1, 2, 3), [])
        self.assertEqual(old[RULE], planned())

    def test_option_next_open_and_legacy(self):
        b, q = option_fill()
        other = deepcopy(b)
        del other["pairs"][0]["early_test"]
        for book in (b, other):
            self.assertFalse(o.matched_swings(book))
            o.settle_day(book, N, pd.DataFrame([dict(q, open=9.5)]))
            self.assertFalse(o.matched_swings(book))
            o.settle_day(book, T, pd.DataFrame([dict(q, open=11, high=12, close=12)]))
        self.assertEqual(b["daily"], other["daily"])
        self.assertEqual(o.comparison(b), o.comparison(other))
        self.assertFalse(o.matched_swings(other))
        row = o.matched_swings(b)[0]
        self.assertEqual(row["Early rule exit"], N.isoformat())
        self.assertEqual(
            row["Early rule ₹"], o.pnl(10.05, o.down(9.5 * (1 - o.SLIP)), 100)["net"]
        )
        self.assertGreater(row["Swing ₹"], row["Early rule ₹"])

    def test_strong_first_close(self):
        b, q = option_fill(10.1)
        for d in (N, T):
            o.settle_day(b, d, pd.DataFrame([q]))
        row = o.matched_swings(b)[0]
        self.assertFalse(row["Early close used"])
        self.assertEqual(row["Swing ₹"], row["Early rule ₹"])

    def test_encrypted_swing_dashboard(self):
        b, q = option_fill()
        for d in (N, T):
            o.settle_day(b, d, pd.DataFrame([q]))
        data = dict(
            session=T.isoformat(),
            format=1,
            rows=[],
            options=b,
            swings={r: filled() for r in s.RULES},
        )
        pw = "local-swing-testing-password"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot"
            path.write_bytes(saved_scan.pack(data, pw))
            with patch.object(saved_scan, "FILE", path):
                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "app.py"),
                    default_timeout=25,
                ).run()
                app.sidebar.radio[0].set_value("Swing research").run()
                self.assertFalse(app.dataframe)
                app.text_input[0].set_value(pw)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertIn("Cash paper accounts", [x.value for x in app.subheader])
                app.main.radio[0].set_value("Stock options").run()
                self.assertFalse(app.exception)
                self.assertIn("Matched paper entries", [x.value for x in app.subheader])
                self.assertEqual(len(app.main.dataframe[0].value), 3)
                app.selectbox[0].set_value("Puts").run()
                self.assertFalse(app.exception)
                app.sidebar.button[0].click().run()
                self.assertFalse(app.dataframe)


class ScreeningTests(unittest.TestCase):
    def test_reversal_uses_only_four_completed_sessions(self):
        dates = pd.to_datetime(["2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"])
        f = pd.DataFrame(
            {"date": dates, "key": "K", "open": 99.0, "close": [104, 102, 98, 100]}
        )
        up = (110, 105, 100)
        self.assertTrue(s.select(f, {}, [NAME], up)[0]["reversal"])
        ev = {dates[1].date(): {"K": {"factor": 2, "blocked": False}}}
        self.assertFalse(s.select(f, ev, [NAME], up)[0]["reversal"])
        self.assertFalse(s.select(f.iloc[1:], {}, [NAME], up))

    def test_daily_limit_and_total_capacity(self):
        b = s.blank()
        d = D
        ideas = [dict(IDEA, key=str(i)) for i in range(16)]
        for _ in range(7):
            s.advance(
                b, RULE, d, {p["key"]: BAR for p in ideas}, {}, ideas, s.following(d)
            )
            self.assertLessEqual(len(b["plan"]), 2)
            self.assertLessEqual(len(b["plan"]) + len(b["held"]), 10)
            d = s.following(d)
        self.assertEqual(len(b["held"]), 10)
        self.assertFalse(b["plan"])
