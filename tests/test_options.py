from datetime import date
from io import BytesIO
import json
import unittest
from zipfile import ZipFile
import pandas as pd

from services import options as o
from services.portfolio import following

DAY = date(2026, 12, 30)
NEXT = following(DAY)


def cash():
    return pd.DataFrame(
        [
            dict(
                symbol="ALPHA",
                key="K",
                isin="INE00",
                series="EQ",
                open=99,
                low=98,
                high=100,
                close=100,
                volume=3000000,
                date=pd.Timestamp(DAY),
            ),
            dict(
                symbol="BETA",
                key="J",
                isin="INE01",
                series="EQ",
                open=101,
                low=100,
                high=102,
                close=100,
                volume=3000000,
                date=pd.Timestamp(DAY),
            ),
        ]
    )


def chain(**edits):
    row = dict(
        token=301,
        symbol="ALPHA",
        kind="CE",
        expiry="2027-01-25",
        strike=100,
        lot=500,
        open=9,
        high=9.95,
        low=9,
        close=9.8,
        spot=100,
        volume=1000,
        oi=100000,
        trades=200,
    )
    return pd.DataFrame([{**row, **edits}])


def initial():
    return o.update_options(None, DAY, cash(), lambda _: chain(), lambda _: set(), {})


def step(book, day, **edits):
    return o.update_options(
        book, day, cash(), lambda _: chain(**edits), lambda _: set(), {}
    )


class OptionTests(unittest.TestCase):
    def test_filters(self):
        for change in [
            dict(spot=80),
            dict(volume=99),
            dict(oi=100),
            dict(expiry="2027-01-05"),
            dict(kind="PE"),
            dict(strike=104),
            dict(high=90),
        ]:
            self.assertEqual(o.shortlist(cash(), chain(**change), DAY, set()), [])
        both = pd.concat([chain(), chain(kind="PE", symbol="BETA", token=302)])
        p = o.shortlist(cash(), both, DAY, {"ALPHA"})
        self.assertEqual([(x["symbol"], x["kind"]) for x in p], [("BETA", "PE")])
        self.assertEqual(
            o.update_options(
                None, DAY, cash(), lambda _: both, lambda _: {"BETA"}, {DAY: {"K": {}}}
            )["plan"],
            [],
        )

    def test_ban_date(self):
        txt = b"Securities in Ban For Trade Date 30-DEC-2026:\n1,TEST\n"
        self.assertEqual(o.ban_list(txt, DAY), {"TEST"})
        self.assertIsNone(o.ban_list(txt, NEXT))
        self.assertIsNone(o.ban_list(txt + b"bad line", DAY))

    def test_entry_and_exit(self):
        book = initial()
        self.assertEqual(book["plan"][0]["trigger"], 10)
        two = step(book, NEXT, open=10, high=10.5, low=9, close=10.3)
        self.assertFalse(book["pairs"])
        a = two["pairs"][0]["Intraday"]
        self.assertEqual(
            (a["entry"], a["exit"], a["reason"]), (10.05, 10.3, "Official close")
        )
        self.assertAlmostEqual(
            a["net"], a["gross"] - a["costs"] - a["close_friction"], delta=0.011
        )
        self.assertEqual(o.comparison(two)[0]["Pairs"], 0)
        self.assertEqual(step(two, NEXT), two)
        third = following(NEXT)
        four = step(step(two, third), following(third))
        b = four["pairs"][0]["Swing"]
        self.assertEqual((b["entry"], b["held"], b["exit"]), (10.05, 3, 9.8))
        self.assertEqual([r["Pairs"] for r in o.comparison(four)], [1, 1])
        self.assertEqual(four["daily"][-1]["Swing"], b["net"])
        self.assertEqual(json.loads(json.dumps(four, allow_nan=False)), four)

    def test_missing_then_catch_up(self):
        book = initial()
        missing = step(book, NEXT, lot=600)
        self.assertIn("error", missing)
        self.assertEqual(missing["through"], DAY.isoformat())
        self.assertEqual(book["plan"], missing["plan"])
        final = step(missing, following(NEXT), open=10, high=11)
        self.assertNotIn("error", final)
        self.assertEqual(len(final["pairs"]), 1)
        self.assertEqual(final["pairs"][0]["Swing"]["held"], 2)

    def test_skips_and_loss(self):
        no = step(initial(), NEXT)
        self.assertEqual(no["skipped"][0]["reason"], "Trigger not reached")
        gap = step(initial(), NEXT, open=11, high=12)
        self.assertEqual(gap["skipped"][0]["reason"], "Opening gap")
        lost = step(initial(), NEXT, high=25, low=5)["pairs"][0]
        for k in o.STYLES:
            self.assertEqual(lost[k]["reason"], "Stop")
            self.assertTrue(lost[k]["ambiguous"])
            self.assertAlmostEqual(-lost[k]["net"], lost[k]["risk"])
        first = step(initial(), NEXT, open=10, high=11)
        crash = step(first, following(NEXT), open=4, low=3, high=10)
        self.assertEqual(crash["pairs"][0]["Swing"]["reason"], "Gap below stop")
        self.assertLess(crash["pairs"][0]["Swing"]["exit"], 4)
        win = step(initial(), NEXT, open=10, high=25, low=9)["pairs"][0]
        for k in o.STYLES:
            self.assertGreaterEqual(win[k]["net"], 2 * win[k]["risk"])

    def test_stop_order_at_open_and_after_trigger(self):
        for opening, ambiguous in [(10.15, False), (9.95, True)]:
            pair = step(initial(), NEXT, open=opening, high=10.5, low=5)["pairs"][0]
            for style in o.STYLES:
                self.assertEqual(pair[style]["reason"], "Stop")
                self.assertEqual(bool(pair[style].get("ambiguous")), ambiguous)

    def test_file_date_and_segment(self):
        raw = BytesIO()
        rows = [
            [
                str(DAY),
                "FO",
                "NSE",
                "STO",
                i,
                f"X{i}",
                "2027-01-25",
                100,
                "CE",
                10,
                11,
                9,
                10,
                100,
                2000,
                400,
                200,
                500,
            ]
            for i in range(101)
        ]
        rows[-1][4] = 500
        rows[-1][3] = "IDO"
        with ZipFile(raw, "w") as z:
            z.writestr(
                "data.csv", pd.DataFrame(rows, columns=o.COLS).to_csv(index=False)
            )
        self.assertEqual(len(o.read_fo(raw.getvalue(), DAY)), 100)
        with self.assertRaises(ValueError):
            o.read_fo(raw.getvalue(), NEXT)
