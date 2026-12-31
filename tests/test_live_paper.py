from copy import deepcopy
from datetime import date, datetime, timedelta
from unittest import TestCase

from cryptography.fernet import InvalidToken
import pandas as pd

from services import live_paper as lp, options as o, swing as s
from services.option_quotes import IST
from services.live_view import events

NOW = datetime(2027, 1, 1, 9, 15, 20, tzinfo=IST)
PLAN = dict(
    symbol="PAPER",
    token="123",
    lot=500,
    strike=100,
    kind="CE",
    expiry="2027-01-25",
    due="2027-01-01",
    trigger=10,
    maximum=10.3,
)
BOOK = dict(
    o.blank(), plan=[PLAN], due=PLAN["due"], ban="Verified", through="2026-12-31"
)


def sample(price, now=NOW, opening=9):
    return dict(
        last_trade_time=now.isoformat(),
        last_price=price,
        ohlc=dict(open=opening, high=26, low=4),
    )


def tick(rows, price, offset=0, book=BOOK, opening=9):
    now = NOW + timedelta(seconds=offset)
    return lp.observe(rows, book, PLAN, sample(price, now, opening), now)


class ObservedPaper(TestCase):
    def test_no_backdated_fills_and_no_duplicate(self):
        rows = []
        original = deepcopy(BOOK)
        self.assertTrue(tick(rows, 9.5))
        self.assertNotIn("Swing", rows[0])
        self.assertFalse(tick(rows, 10))
        self.assertTrue(tick(rows, 10.1, 5))
        p = rows[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(p["Swing"]["entry"], 10.2)
        self.assertNotIn("net", p["Intraday"])
        self.assertFalse(tick(rows, 6, 4))
        self.assertTrue(tick(rows, 7.8, 10))
        self.assertEqual(p["Intraday"]["exit"], o.down(7.8 * 0.995))
        self.assertNotIn("net", p["Swing"])
        self.assertTrue(tick(rows, 24, 15))
        self.assertEqual(p["Swing"]["exit"], o.down(p["Swing"]["target"] * 0.995))
        self.assertFalse(tick(rows, 10, 20))
        self.assertEqual(BOOK, original)
        self.assertEqual(len(list(events(rows))), 2)
        self.assertEqual(lp.summary(rows)[1][1]["Pairs"], 1)

    def test_limits_and_ledger_safety(self):
        for price, opening in [(11, 9), (10.15, 11)]:
            rows = []
            tick(rows, price, opening=opening)
            self.assertIn("skip", rows[0])
            self.assertFalse(tick(rows, 10.1, 30))
        for when in (
            NOW - timedelta(seconds=31),
            NOW + timedelta(seconds=1),
            NOW - timedelta(seconds=24),
        ):
            self.assertFalse(lp.observe([], BOOK, PLAN, sample(10, when), NOW))
        self.assertFalse(lp.observe([], BOOK, dict(PLAN, token="999"), sample(10), NOW))
        self.assertFalse(tick([], 10, book=dict(BOOK, error="late")))
        self.assertFalse(tick([], 10, offset=86400))
        self.assertFalse(tick([], 10, offset=7 * 3600))
        self.assertFalse(tick([], float("nan")))
        self.assertFalse(lp.observe([], BOOK, PLAN, None, NOW))

    def test_official_close_after_daily_stop(self):
        b = deepcopy(BOOK)
        rows = []
        tick(rows, 10)
        for i, day in enumerate(lp.dates(PLAN)):
            chain = pd.DataFrame(
                [dict(PLAN, token=123, open=9, high=14, low=4, close=11 + i)]
            )
            o.settle_day(b, date.fromisoformat(day), chain)
            lp.reconcile(rows, b)
            if i == 0:
                self.assertEqual(b["pairs"][0]["Swing"]["reason"], "Stop")
                self.assertEqual(rows[0]["Intraday"]["exit"], 11)
                self.assertEqual(
                    rows[0]["Intraday"]["net"],
                    round(o.pnl(10.05, 11, 500)["net"] - 27.5, 2),
                )
                self.assertNotIn("net", rows[0]["Swing"])
                self.assertTrue(rows[0]["partial"])
        self.assertEqual(rows[0]["Swing"]["exit"], 13)
        self.assertEqual(lp.summary(rows)[0][0]["Pairs"], 1)
        self.assertEqual(lp.summary(rows)[1][0]["Pairs"], 0)
        old = deepcopy(rows)
        lp.reconcile(rows, b)
        self.assertEqual(rows, old)

    def test_missing_and_changed_marks_never_use_next_close(self):
        rows = []
        tick(rows, 10)
        day = PLAN["due"]
        for marks in [[], [dict(PLAN, lot=100, close=11)], [dict(PLAN, close=12)] * 2]:
            lp.reconcile(rows, dict(through=day, closing_marks={day: marks}))
            self.assertNotIn("net", rows[0]["Intraday"])
        tomorrow = dict(BOOK, due="2027-01-04", plan=[dict(PLAN, due="2027-01-04")])
        self.assertEqual(lp.watch(rows, tomorrow, tomorrow["due"]), rows)
        self.assertTrue(tick(rows, 5, 3 * 86400, book=tomorrow))
        self.assertEqual(rows[0]["Swing"]["reason"], "Stop")
        self.assertNotIn("net", rows[0]["Intraday"])
        self.assertEqual(lp.summary(rows)[0][0]["Pairs"], 0)

    def test_late_and_missing_observations(self):
        rows = []
        tick(rows, 9)
        tick(rows, 10, 91)
        self.assertTrue(rows[0]["partial"])
        other = []
        tick(other, 9, 90)
        self.assertTrue(other[0]["partial"])
        lp.reconcile(other, dict(through="2027-01-01"))
        self.assertEqual(other[0]["skip"], "No observed entry")
        self.assertEqual(lp.summary(other)[0][0]["Pairs"], 0)

    def test_encrypted_round_trip_integrity(self):
        v = lp.Vault("test-only-no-user-password")
        v.restore("")
        tick(v.rows, 10)
        v.save()
        blob = v.blob
        self.assertNotIn("PAPER", blob)
        fresh = lp.Vault("test-only-no-user-password")
        fresh.restore(blob)
        self.assertEqual(fresh.rows, v.rows)
        with self.assertRaises(ValueError):
            fresh.restore(blob)
        with self.assertRaises(InvalidToken):
            lp.Vault("wrong").restore(blob)
        with self.assertRaises(ValueError):
            lp.Vault("test-only-no-user-password").restore(
                "changed." + blob.split(".")[1]
            )


class SameStart(TestCase):
    def test_two_profiles(self):
        p = dict(price=100, atr=2)
        self.assertEqual(s.size(p, 100)["stop"] - s.size(p, 100, wide=True)["stop"], 3)
        h = dict(stop=90, target=120, sessions=10)
        bar = dict(open=101, low=99, high=110, close=102)
        self.assertEqual(s.exit_price(h, bar)[0], 102)
        self.assertIsNone(s.exit_price(h, bar, wide=True)[0])
        self.assertEqual(s.exit_price(dict(h, sessions=30), bar, wide=True)[0], 102)
        d = date(2027, 1, 1)
        frame = pd.DataFrame(
            [dict(bar, date=pd.Timestamp(d), key=k) for k in range(1001)]
        )
        study = s.update_trial(None, d, frame, {}, (1, 2, 3), [])
        self.assertEqual(len(study), 2)
        self.assertEqual(study, s.update_trial(study, d, None, None, None, None))
        for arm in study.values():
            for rule in s.RULES:
                self.assertEqual(arm[rule]["daily"][0]["date"], d.isoformat())
                self.assertEqual(arm[rule]["cash"], 500000)

    def test_window(self):
        b = dict(daily=[dict(nav=s.CAPITAL)] * 62, closed=[])
        self.assertIsNone(s.consistency(b)["Positive windows %"])
        b["daily"] += [dict(nav=s.CAPITAL * 1.01), dict(nav=s.CAPITAL * 0.98)]
        self.assertEqual(s.consistency(b)["Positive windows %"], 50)
        self.assertEqual(s.consistency(b)["Worst window %"], -2)
