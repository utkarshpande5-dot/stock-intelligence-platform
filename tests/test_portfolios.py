import json, unittest
from datetime import date, timedelta, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from unittest.mock import patch
from cryptography.fernet import InvalidToken
from services import portfolio as p, saved_scan as store
from services.feed import parse_actions, index_values, action
from after_close import run, build, archive
import numpy as np
import pandas as pd

D = date(2026, 12, 31)
UP = (110, 100, 90)
ORDER = [dict(key=str(i), symbol=f"EQ{i}", atr=0.03, close=100) for i in range(70)]


def quotes(price=100, mark=100):
    return {r["key"]: dict(symbol=r["symbol"], open=price, close=mark) for r in ORDER}


def step(b, d, mode="monthly", q=None, actions=None, index=UP, ranked=ORDER, live=True):
    p.advance(
        b, mode, d, quotes() if q is None else q, actions or {}, index, ranked, live
    )


class Papers(unittest.TestCase):
    def test_periods(self):
        self.assertTrue(p.review("monthly", D))
        self.assertFalse(p.review("weekly", D))
        self.assertTrue(p.review("weekly", p.following(D)))
        self.assertEqual(p.following(date(2027, 3, 25)), date(2027, 3, 29))
        self.assertTrue(p.review("weekly", date(2027, 3, 25)))

    def test_next_open_and_cash_cap(self):
        b = p.account()
        step(b, D)
        self.assertEqual(len(b["holdings"]), 0)
        self.assertEqual(len(b["plan"]["buys"]), 25)
        day = p.following(D)
        step(b, day, q=quotes(105, 103))
        self.assertEqual(b["trades"][0]["signal"], D.isoformat())
        self.assertAlmostEqual(b["holdings"]["0"]["entry_price"], 105 * 1.001)
        self.assertGreaterEqual(b["cash"], 0)
        self.assertLess(sum(h["shares"] for h in b["holdings"].values()), 5000)
        self.assertAlmostEqual(
            b["cash"] + sum(h["cost"] for h in b["holdings"].values()), p.CAPITAL
        )
        copy = deepcopy(b)
        step(b, day)
        self.assertEqual(b, copy)
        with self.assertRaises(ValueError):
            step(b, day + timedelta(days=1))

    def test_empty_slot_and_retention(self):
        b = p.account()
        step(b, D)
        q = quotes(90, 90)
        del q["0"]
        step(b, p.following(D), q=q)
        self.assertIn("20", b["holdings"])
        self.assertEqual(len(b["holdings"]), 20)
        self.assertEqual(b["trades"][0]["event"], "Skipped")
        b["holdings"] = {"59": {}, "60": {}}
        plan = p.make_plan("monthly", b, D, ORDER, UP, 500000)
        self.assertEqual(plan["sells"], ["60"])
        self.assertEqual(
            p.make_plan("monthly", b, D, ORDER, (90, 95, 90), 500000)["slots"], 0
        )

    def test_risk_sizing_brake_and_drawdown(self):
        b = p.account()
        ranked = [dict(x, atr=0.06 if i else 0.01) for i, x in enumerate(ORDER)]
        step(b, D, "monthly_mix", index=(101, 110, 90), ranked=ranked)
        self.assertEqual(b["plan"]["slots"], 10)
        self.assertEqual([o["qty"] for o in b["plan"]["buys"][:2]], [312, 125])
        day = p.following(D)
        step(b, day, "monthly_mix", q=quotes(100, 40))
        self.assertEqual(b["pause"], 20)
        self.assertTrue(b["plan"]["sells"])
        for i in range(20):
            day = p.following(day)
            step(b, day, "monthly_mix", q=quotes(40, 40))
        self.assertGreater(b["max_dd"], 0.12)
        self.assertEqual(b["pause"], 0)
        self.assertEqual(b["holdings"], {})
        self.assertTrue(
            all(
                t["reason"] == "12% drawdown"
                for t in b["trades"]
                if t["event"] == "Sell"
            )
        )

    def test_missed_review_and_quotes(self):
        b = p.account()
        step(b, D, live=False)
        self.assertIsNone(b["plan"])
        self.assertEqual(b["daily"][0]["note"], "Review missed")
        b = p.account()
        step(b, D)
        step(b, p.following(D), live=False)
        self.assertTrue(b["holdings"])
        with self.assertRaises(ValueError):
            step(b, date(2027, 1, 4), q={})
        with self.assertRaises(ValueError):
            step(b, date(2027, 1, 5))

    def test_dividends_splits_before_sale(self):
        b = p.account()
        step(b, D, ranked=ORDER[:1])
        day = p.following(D)
        step(b, day, actions={"0": {"dividend": 5.0}})
        self.assertEqual(b["dividends"], 0)
        b["plan"] = p.make_plan("monthly", b, day, ORDER, (70, 80, 90), p.CAPITAL)
        day = p.following(day)
        step(b, day, q=quotes(60, 60), actions={"0": {"factor": 2, "dividend": 3}})
        self.assertEqual(b["dividends"], 750)
        self.assertEqual(b["trades"][-1]["shares"], 500)
        self.assertAlmostEqual(b["cash"], p.CAPITAL + 750 + b["trades"][-1]["realised"])
        self.assertGreater(p.reserve(b), 0)
        self.assertAlmostEqual(
            b["cash"], p.CAPITAL + sum(t["cash_change"] for t in b["trades"])
        )

    def test_tax_and_metrics(self):
        b = p.account()
        b["gains"] = 10000.0
        b["carry"] = 5000.0
        step(b, date(2027, 3, 31), index=(80, 90, 90))
        self.assertEqual(b["paid"], 1000.0)
        self.assertEqual(b["cash"], 499000.0)
        self.assertEqual(b["daily"][0]["change"], -1000.0)
        self.assertIsNone(p.statistics(b, {})["benchmark"])
        self.assertIsNone(p.statistics(b, {})["cagr"])
        b["daily"].append(dict(date="2028-04-01", nav=600000.0))
        r = p.statistics(b, {"2027-03-31": 100.0, "2028-04-01": 110.0})
        self.assertAlmostEqual(r["benchmark"], 0.1)
        self.assertGreater(r["excess"], 0.09)

    def test_action_and_benchmark_validation(self):
        aa = [
            dict(isin="INE323A01026", series="EQ", exDate="23-Dec-2026", subject=x)
            for x in [
                "Bonus 3:1",
                "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
                "Bonus 3:1",
            ]
        ]
        a = parse_actions(aa, D - timedelta(days=10), D)[date(2026, 12, 23)][
            "INE323A01"
        ]
        self.assertEqual(a["factor"], 20)
        self.assertFalse(a["review"])
        self.assertTrue(action("Rights 3:4")["review"])
        self.assertAlmostEqual(
            action("Interim Dividend - Rs 8.50 Per Share")["dividend"], 8.5
        )
        vals = index_values(
            [
                {
                    "Index Name": "Nifty 500",
                    "Date": "31 Dec 2026",
                    "TotalReturnsIndex": "150.2",
                    "NTR_Value": "90",
                },
                {
                    "Index Name": "Nifty 50",
                    "Date": "31 Dec 2026",
                    "TotalReturnsIndex": "888",
                },
            ],
            True,
        )
        self.assertEqual(vals, {D: 150.2})

    def test_legacy_and_auth(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "x"
            old = dict(
                format=1,
                session="2026-12-29",
                rows=[],
                leaders=dict(journal={"a": "b"}),
                forward=[1],
            )
            password = "example-testing-password"
            self.assertTrue(store.publish(old, password, path))
            self.assertEqual(archive(old)["journal"], {"a": "b"})
            self.assertEqual(archive(old)["forward"], [1])
            before = path.read_bytes()
            with self.assertRaises(InvalidToken):
                run(datetime(2026, 12, 31, 18), "wrong", path)
            self.assertFalse(run(datetime(2026, 12, 31, 10), password, path))
            self.assertEqual(before, path.read_bytes())
            self.assertFalse(
                store.publish(dict(old, session="2026-12-28"), password, path)
            )
            self.assertTrue(store.publish(dict(old, paper_version=4), password, path))
            self.assertFalse(store.publish(dict(old, paper_version=4), password, path))

    def test_engine_to_report(self):
        class Fake:
            def collect(self, d):
                return None, None, {}, UP

            def series(self, start, end, total):
                return {}

        with patch("after_close.assemble", return_value=(ORDER, {})), patch(
            "after_close.day_quotes",
            side_effect=lambda _, days: {d: quotes() for d in days},
        ), patch("services.lab.research", side_effect=RuntimeError):
            one = build(None, D, Fake())
            self.assertIsNone(build(one, D, Fake()))
            self.assertEqual(len(one["books"]), 3)
            self.assertIn("error", one["lab"])
            two = build(one, p.following(D), Fake())
            self.assertEqual(two["tri"], {})
            self.assertTrue(two["books"]["monthly"]["holdings"])
            self.assertFalse(two["books"]["weekly"]["holdings"])
            self.assertFalse(one["books"]["monthly"]["holdings"])
            self.assertTrue(two["books"]["weekly"]["plan"])
            three = build(two, date(2027, 1, 4), Fake())
            self.assertTrue(three["books"]["weekly"]["holdings"])
            self.assertEqual(json.loads(json.dumps(three, allow_nan=False)), three)

    def test_research_separation(self):
        from services.lab import research

        rng = np.random.default_rng(7)
        days = pd.bdate_range("2025-01-01", periods=456)
        c = pd.DataFrame(
            200 * np.exp(np.cumsum(rng.normal(0, 0.02, (456, 75)), axis=0))
        )
        result = research(
            days,
            c,
            c.values,
            np.ones(c.shape, bool),
            np.zeros(c.shape, bool),
            c * 0 + 0.02,
        )
        self.assertLess(result["train_end"], result["test_start"])
        self.assertEqual(
            result["test"]["trades"],
            result["early"]["trades"] + result["late"]["trades"],
        )
        c.iloc[-100:] *= 1.1
        altered = research(
            days,
            c,
            c.values,
            np.ones(c.shape, bool),
            np.zeros(c.shape, bool),
            c * 0 + 0.02,
        )
        self.assertEqual(result["conditions"], altered["conditions"])
