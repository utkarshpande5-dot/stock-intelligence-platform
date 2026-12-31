"""Causal structure, equity accounting and FYERS simulation checks."""

from copy import deepcopy
from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

from services import fyers as f, smc, smc_options as so, swing
from services import options as o, live_paper as lp

END = datetime(2026, 12, 31, 11, tzinfo=f.IST)
DAY = END.date()
PLAN = dict(
    symbol="PAPER",
    kind="CE",
    token="123",
    expiry="2027-01-25",
    strike=100,
    lot=250,
    due=str(DAY),
    trigger=10,
    maximum=10.3,
)
BOOK = dict(o.blank(), through="2026-12-30", due=str(DAY), plan=[PLAN], ban="Verified")
MASTER = {
    (tok, "PAPER", PLAN["expiry"], 100, kind, 250): (
        "NSE:PAPER27JAN100" + kind,
        "00" + tok,
    )
    for kind, tok in [("CE", "123"), ("PE", "456")]
}


def bars(mirror=False):
    times = [
        d.to_pydatetime().replace(hour=9, minute=15, tzinfo=f.IST) + i * so.BAR
        for d in pd.bdate_range(end=DAY, periods=5)
        for i in range(75)
    ]
    times = [t for t in times if t < END][-252:]
    hi, lo, cl = [np.full(252, x, dtype=float) for x in (101, 99, 100)]
    lo[0], hi[60], lo[120] = 80, 120, 90
    hi[180], cl[180] = 125, 121
    lo[210], hi[220] = 96, 108
    lo[240], cl[240] = 94, 95
    lo[249] = 89
    hi[251], cl[251] = 110, 109
    if mirror:
        hi, lo, cl = 300 - lo, 300 - hi, 300 - cl
    return [
        [int(t.timestamp()), 200 if mirror else 100, float(h), float(l), float(c), 100]
        for t, h, l, c in zip(times, hi, lo, cl)
    ]


def quote(price, stamp):
    return dict(
        last_trade_time=stamp.isoformat(),
        last_price=price,
        ohlc=dict(open=10, high=200, low=1),
    )


def setup(mirror=False):
    now = END + timedelta(seconds=12)
    rows = []
    with patch.object(f, "five_minute", return_value=bars(mirror)) as get:
        rot = f.Rotation()
        assert so.check_one(rot, ("app", "test"), BOOK, MASTER, rows, now, lambda: now)
        rot.next_history = 0
        assert not so.check_one(
            rot, ("app", "test"), BOOK, MASTER, rows, now, lambda: now
        )
        get.assert_called_once()
    return rows


class StructureTests(TestCase):
    def test_strong_levels_and_reversal(self):
        for mirror, kind, level, broken in [
            (False, "CE", 90, 108),
            (True, "PE", 210, 192),
        ]:
            data = bars(mirror)
            actual = so.read_chart(data, END)
            self.assertEqual(
                (actual["kind"], actual["level"], actual["broken"]),
                (kind, level, broken),
            )
            # A still-forming candle must have no impact.
            self.assertEqual(
                so.read_chart(data + [[END.timestamp(), 0, 0, 0, 0]], END), actual
            )
            self.assertNotIn(
                "kind",
                smc.reversal(
                    [END] * 252,
                    *[
                        np.array([row[i] for row in [data[0]] + data[:-1]])
                        for i in (2, 3, 4)
                    ]
                ),
            )
            data[249][2 if mirror else 3] = 201 if mirror else 99
            self.assertNotIn("kind", so.read_chart(data, END))

    def test_no_weak_or_stale_signal(self):
        for i, j, value in [(180, 4, 100), (240, 4, 100), (249, 4, 90), (251, 4, 108)]:
            data = bars()
            data[i][j] = value
            self.assertNotIn("kind", so.read_chart(data, END))
        data = bars()
        data[248][3], data[249][3] = 89, 99
        self.assertNotIn("kind", so.read_chart(data, END))
        for data in [bars()[:-1], bars()[:241] + bars()[242:], bars()[1:]]:
            with self.assertRaises(ValueError):
                so.read_chart(data, END)
        data = bars()
        data[97][0] = data[96][0]
        with self.assertRaises(ValueError):
            so.read_chart(data, END)

    def test_cash_plan_is_next_open_and_split_adjusted(self):
        data = bars()
        days = pd.bdate_range(end=DAY, periods=252)
        prices = np.array(data)[:, 2:5]
        h = pd.DataFrame(prices, columns=["high", "low", "close"]).assign(
            key="K", date=days, open=100
        )
        extra = pd.DataFrame(
            dict(key=range(1000), date=days[-1], open=100, high=101, low=99, close=100)
        )
        history = pd.concat([h, extra], ignore_index=True)
        prices[:230] *= 2
        units = np.ones((252, 1))
        units[230:] = 2
        matrix = dict(
            days=days,
            keys=pd.Index(["K"]),
            units=units,
            high=prices[:, 0:1],
            low=prices[:, 1:2],
            close=prices[:, 2:3],
        )
        ranked = [dict(key="K", symbol="PAPER", close=109, atr=0.02)]

        def run(book):
            return swing.update_cash(
                book, DAY, history, {}, (110, 100, 90), ranked, structure=matrix
            )

        accounts = run(None)
        self.assertEqual(accounts, run(accounts))
        self.assertEqual(set(accounts), {swing.SMC})
        b = accounts[swing.SMC]
        self.assertFalse(b["held"])
        (p,) = b["plan"]
        self.assertEqual(p["level"], 108)
        self.assertEqual(p["confirmed"], str(days[225].date()))
        self.assertEqual(p["prior_break"], str(days[240].date()))
        self.assertEqual(p["due"], "2027-01-01")
        swing.advance(
            b,
            swing.SMC,
            swing.following(DAY),
            {"K": dict(open=109, high=110, low=108, close=109)},
            {},
            ranked,
            swing.following(swing.following(DAY)),
        )
        self.assertEqual(len(b["held"]), 1)
        self.assertFalse(b["plan"])
        self.assertLess(b["cash"], swing.CAPITAL)

    def test_swing_screen(self):
        app = AppTest.from_string(
            """
from services import swing, swing_view
b=swing.blank()
swing.advance(b,swing.SMC,swing.date(2026,12,31),{}, {}, [], swing.date(2027,1,1))
swing_view.render(dict(session="2026-12-31",smc={swing.SMC:b}))
""",
            default_timeout=20,
        ).run()
        app.radio[0].set_value("Smart Money").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.dataframe[1].value.iloc[0]["Return %"], -7.12)
        app.radio[1].set_value("2013–23").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.dataframe[2].value.iloc[0]["Closed"], 880)


class OptionChecks(TestCase):
    def test_stock_history_request(self):
        resp = Mock(status_code=200)
        resp.json.return_value = dict(s="ok", candles=bars())
        with patch.object(f.requests, "get", return_value=resp) as get:
            self.assertEqual(f.five_minute(("abc", "testing"), "PAPER", END), bars())
            self.assertEqual(
                get.call_args.args[0], "https://api-t1.fyers.in/data/history"
            )
            params = get.call_args.kwargs["params"]
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual(
                (params["symbol"], params["resolution"], int(params["range_to"])),
                ("NSE:PAPER-EQ", "5", int(END.timestamp()) - 1),
            )
            resp.status_code = 429
            with self.assertRaises(f.LimitReached):
                f.five_minute(("abc", "testing"), "PAPER", END)

    def test_entry_after_confirmation_then_stop_or_target(self):
        for bearish, token, exit_price, reason in [
            (True, "456", 6, "Stop"),
            (False, "123", 20, "Target"),
        ]:
            rows = setup(bearish)
            (r,) = rows
            self.assertEqual(r["token"], token)
            now = END + timedelta(seconds=26)
            for stamp in [END, END + timedelta(seconds=12), now + timedelta(seconds=1)]:
                self.assertFalse(so.observe(rows, BOOK, token, quote(10, stamp), now))
            self.assertFalse(so.observe(rows, BOOK, "111", quote(10, now), now))
            self.assertTrue(so.observe(rows, BOOK, token, quote(10, now), now))
            self.assertFalse(so.observe(rows, BOOK, token, quote(exit_price, now), now))
            leg = r["leg"]
            self.assertEqual(leg["entry"], 10.05)
            self.assertNotIn("net", leg)
            later = now + timedelta(seconds=6)
            self.assertTrue(
                so.observe(rows, BOOK, token, quote(exit_price, later), later)
            )
            self.assertEqual(leg["reason"], reason)
            self.assertEqual(leg["net"] > 0, not bearish)
            self.assertEqual(so.pending(rows, BOOK, later), [])
            with patch.object(f, "five_minute") as fetch:
                so.check_one(f.Rotation(), ("", ""), BOOK, MASTER, rows, later + so.BAR)
                fetch.assert_not_called()

    def test_missing_side_or_expired_quote(self):
        ambiguous = {
            **MASTER,
            ("789", "PAPER", PLAN["expiry"], 100, "PE", 250): ("OTHER", "ID"),
        }
        for master in ({}, ambiguous):
            self.assertIsNone(so.option_side(master, PLAN, "PE"))
        rows = setup()
        now = END + timedelta(seconds=66)
        self.assertFalse(
            so.observe(rows, BOOK, "123", quote(10, now - timedelta(seconds=31)), now)
        )
        now = END + timedelta(seconds=90)
        self.assertFalse(so.observe(rows, BOOK, "123", quote(10, now), now))
        so.reconcile(rows, BOOK, now)
        self.assertIn("skip", rows[0])
        rows = setup()
        self.assertTrue(
            so.observe(
                rows, BOOK, "123", quote(195, now - so.BAR / 5), now - so.BAR / 5
            )
        )
        self.assertNotIn("leg", rows[0])
        self.assertIn("skip", rows[0])

    def test_separate_browser_journal_and_matching_close(self):
        rows = setup(True)
        now = END + timedelta(seconds=32)
        self.assertTrue(so.observe(rows, BOOK, "456", quote(10, now), now))
        vault = lp.Vault("local sample password")
        vault.restore("")
        vault.five = rows
        vault.save()
        restored = lp.Vault("local sample password")
        restored.restore(vault.blob)
        self.assertFalse(restored.rows)
        self.assertEqual(rows, restored.five)
        b = deepcopy(BOOK)
        chain = pd.DataFrame(
            [
                dict(PLAN, token=123, open=10, high=11, low=7, close=9),
                dict(PLAN, kind="PE", token=456, open=11, high=15, low=7, close=12),
            ]
        )
        o.settle_day(b, DAY, chain)
        later = END + timedelta(hours=6)
        mismatch = deepcopy(b)
        mismatch["closing_marks"][str(DAY)][1]["token"] = "123"
        so.reconcile(rows, mismatch, later)
        self.assertNotIn("net", rows[0]["leg"])
        so.reconcile(rows, b, later)
        self.assertEqual(rows[0]["leg"]["exit"], 12)
        self.assertEqual(
            rows[0]["leg"]["net"], round(o.pnl(10.05, 12, 250)["net"] - 15, 2)
        )
        self.assertTrue(rows[0]["partial"])
        done = deepcopy(rows)
        so.reconcile(rows, b, later)
        self.assertEqual(done, rows)
        app = AppTest.from_string(
            """
from datetime import datetime
from services import live_view
live_view.five_results(ROWS,datetime.fromisoformat('2026-12-31T17:00:00+05:30'))
""".replace("ROWS", repr(rows)),
            default_timeout=20,
        ).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.dataframe[1].value.iloc[0]["Side"], "PE")

    def test_shared_monitor_separate_ledgers(self):
        from services import option_view as ui

        app = AppTest.from_string(
            """
import streamlit as st
from services import option_view as ui, live_paper, fyers
if 'paper_vault' not in st.session_state:
    v=live_paper.Vault('a test of browser storage')
    v.restore("")
    st.session_state.paper_vault=v
    st.session_state.fy_rotation=fyers.Rotation()
ui.fyers_monitor(BOOK)
""".replace("BOOK", repr(BOOK)),
            default_timeout=20,
        )
        now = END + timedelta(seconds=9)
        with patch.object(ui, "datetime") as clock, patch.object(
            ui.fyers_view, "current", return_value=True
        ), patch.object(
            ui, "settings", return_value=("FYERS", ("test", "only"))
        ), patch.object(
            ui, "instruments", return_value=MASTER
        ), patch.object(
            ui.lv, "storage", return_value=Mock(problem=None)
        ), patch.object(
            f, "five_minute", return_value=bars(True)
        ) as candles, patch.object(
            f, "depth", return_value=quote(10, now)
        ) as depth:
            clock.now.return_value = now
            app.run()
            self.assertFalse(app.exception)
            vault = app.session_state["paper_vault"]
            self.assertEqual(vault.rows[0]["kind"], "CE")
            self.assertEqual(vault.five[0]["kind"], "PE")
            self.assertNotIn("leg", vault.five[0])
            now += timedelta(seconds=6)
            app.session_state["fy_rotation"].next_call = 0
            clock.now.return_value = now
            depth.return_value = quote(11, now)
            app.run()
            self.assertFalse(app.exception)
            self.assertTrue(depth.call_args.args[1][0].endswith("PE"))
            self.assertEqual(vault.five[0]["leg"]["entry"], 11.10)
            self.assertEqual(vault.rows[0]["Intraday"]["entry"], 10.05)
            self.assertNotIn("PAPER", vault.blob)
            candles.assert_called_once()
            self.assertTrue(any("Strong High" in x.value for x in app.markdown))
