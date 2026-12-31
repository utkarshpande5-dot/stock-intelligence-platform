from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from streamlit.testing.v1 import AppTest

from services import fyers as f, fyers_view as fv, option_view as ui
from services import option_quotes as q, options, saved_scan

NOW = datetime(2026, 12, 31, 11, 0, tzinfo=f.IST)
PLAN = dict(
    symbol="TEST",
    token="789",
    lot=250,
    strike=100,
    kind="CE",
    expiry="2027-01-25",
    due="2026-12-31",
    trigger=10,
    maximum=10.3,
    move=1,
    volume=500,
)
MASTER = b"101127012500789,TEST 25 Jan 27 100 CE,15,250,0.05,,0915-1545:,2026-12-30,1800872100,NSE:TEST27JAN100CE,10,11,789,TEST,13061,100.0,CE,101000000013061,None,0,0.0\n"
INSTRUMENT = ("NSE:TEST27JAN100CE", "101127012500789")
KEYS = ("EXAMPLE-100", "unit-test-access")
DATA = dict(o=9.50, l=9, h=11, ltp=10.5, ltt=int(NOW.timestamp()) - 5)


def response(data):
    result = Mock(status_code=200)
    result.json.return_value = data
    return result


class FyersTests(TestCase):
    def test_master(self):
        d = q.directory("FYERS", MASTER)
        self.assertEqual(q.match(d, PLAN), INSTRUMENT)
        for key, change in dict(
            symbol="ABC", strike=99, token="10", lot=100, expiry="2027-01-26", kind="PE"
        ).items():
            self.assertIsNone(q.match(d, {**PLAN, key: change}))
        self.assertIsNone(q.match(q.directory("FYERS", MASTER + MASTER), PLAN))
        with self.assertRaises(ValueError):
            q.directory("FYERS", MASTER.replace(b",15,", b",14,"))

    def test_time_bounds(self):
        self.assertEqual(
            f.expiry(NOW), NOW.replace(hour=6, minute=30) + timedelta(days=1)
        )
        self.assertEqual(f.expiry(NOW.replace(hour=6)), NOW.replace(hour=6, minute=30))
        r = f.Relay()
        a, b = r.begin(KEYS[0]), r.begin(KEYS[0])
        self.assertFalse(r.deliver("wrong", "one"))
        self.assertTrue(r.deliver(a.state, "one"))
        self.assertIsNone(b.code)
        self.assertFalse(r.deliver(a.state, "two"))
        self.assertEqual(r.take(a), "one")
        self.assertIsNone(r.take(a))
        b.deadline = 0
        self.assertFalse(r.deliver(b.state, "late"))
        c = r.begin(KEYS[0])
        r.take(c)
        self.assertFalse(r.deliver(c.state, "cancelled"))

    def test_fyers_transport(self):
        t = f.Pending(KEYS[0])
        link = urlsplit(t.url())
        self.assertEqual(link.netloc, "api-t1.fyers.in")
        self.assertEqual(
            parse_qs(link.query),
            dict(
                state=[t.state],
                client_id=[KEYS[0]],
                response_type=["code"],
                redirect_uri=[f.REDIRECT],
            ),
        )
        ok = response(dict(s="ok", code=200, access_token=KEYS[1]))
        with patch.object(f.requests, "post", return_value=ok) as post:
            self.assertEqual(f.exchange(KEYS[0], "example", "once"), KEYS[1])
            self.assertEqual(
                post.call_args.args[0],
                "https://api-t1.fyers.in/api/v3/validate-authcode",
            )
            self.assertFalse(post.call_args.kwargs["allow_redirects"])
            self.assertEqual(
                post.call_args.kwargs["json"],
                dict(
                    grant_type="authorization_code",
                    code="once",
                    appIdHash=sha256(f"{KEYS[0]}:example".encode()).hexdigest(),
                ),
            )
            ok.status_code = 302
            with self.assertRaises(PermissionError):
                f.exchange(KEYS[0], "example", "once")
        ok = response(dict(s="ok", d={INSTRUMENT[0]: DATA}))
        with patch.object(f.requests, "get", return_value=ok) as get:
            quote = f.depth(KEYS, INSTRUMENT)
            self.assertEqual(
                get.call_args.args[0], "https://api-t1.fyers.in/data/depth"
            )
            self.assertEqual(
                get.call_args.kwargs["headers"]["Authorization"], ":".join(KEYS)
            )
            self.assertEqual(
                get.call_args.kwargs["params"], dict(symbol=INSTRUMENT[0], ohlcv_flag=1)
            )
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            self.assertEqual(q.assess(PLAN, quote, NOW)["entry"], 10.05)
            self.assertIsNone(q.assess(PLAN, quote, NOW + timedelta(seconds=26)))
            self.assertIsNone(f.depth(KEYS, ("NSE:OTHER", "000")))
            ok.json.return_value = {"code": -16, "s": "error"}
            with self.assertRaises(PermissionError):
                f.depth(KEYS, INSTRUMENT)
            ok.status_code = 429
            with self.assertRaises(f.LimitReached):
                f.depth(KEYS, INSTRUMENT)

    def test_round_robin(self):
        selected = {"789": INSTRUMENT, "918": ("NSE:OTHER", "1234")}
        rot = f.Rotation()
        with patch.object(f, "depth", return_value=DATA) as fetch, patch.object(
            f, "monotonic"
        ) as clock:
            clock.return_value = 100
            self.assertIsNone(rot.poll(KEYS, selected)["918"])
            self.assertEqual(fetch.call_args.args[1], INSTRUMENT)
            rot.poll(KEYS, selected)
            self.assertEqual(fetch.call_count, 1)
            clock.return_value += 5
            self.assertEqual(rot.poll(KEYS, selected)["918"], DATA)
            self.assertEqual(fetch.call_args.args[1], selected["918"])
            fetch.side_effect = f.LimitReached
            for _ in range(2):
                clock.return_value += 5
                with self.assertRaises(f.LimitReached):
                    rot.poll(KEYS, selected)
            self.assertEqual(fetch.call_count, 3)

    def test_private_login_across_tabs(self):
        root = Path(__file__).resolve().parents[1]

        def tab():
            return AppTest.from_file(str(root / "app.py"), default_timeout=30)

        options_doc = dict(
            options.blank(),
            through="2026-12-30",
            due=PLAN["due"],
            plan=[PLAN],
            eligible=130,
            ban="Verified",
        )
        doc = dict(session="2026-12-30", format=1, rows=[], options=options_doc)
        pwd = "only a test of report access"
        with TemporaryDirectory() as folder, patch.object(
            saved_scan, "FILE", Path(folder) / "report"
        ), patch.object(fv, "config", return_value=(KEYS[0], "example")), patch.object(
            ui, "instruments", return_value=q.directory("FYERS", MASTER)
        ), patch.object(
            ui, "datetime"
        ) as when, patch.object(
            fv, "datetime"
        ) as clock, patch.object(
            f.requests,
            "post",
            return_value=response(dict(s="ok", code=200, access_token=KEYS[1])),
        ) as post, patch.object(
            f.requests,
            "get",
            return_value=response(
                dict(s="ok", d={INSTRUMENT[0]: dict(DATA, ltp=10.1)})
            ),
        ) as get, patch.object(
            ui.lv, "storage", return_value=Mock(initial="empty", problem=None)
        ):
            when.now.return_value = clock.now.return_value = NOW
            saved_scan.FILE.write_bytes(saved_scan.pack(doc, pwd))
            app = tab().run()
            app.sidebar.radio[0].set_value("F&O scanner").run()
            self.assertNotIn("fy_pending", app.session_state)
            app.text_input[0].set_value(pwd)
            app.button[0].click().run()
            self.assertFalse(app.exception)
            ticket = app.session_state["fy_pending"]
            self.assertFalse(get.called or post.called)

            def redirect(state):
                new = tab()
                new.query_params.update(
                    state=state, s="ok", auth_code="only-a-mock-code"
                )
                new.run()
                self.assertFalse(new.exception)
                self.assertFalse(new.query_params)
                self.assertFalse(new.dataframe)
                self.assertNotIn("fy_auth", new.session_state)
                return new

            self.assertTrue(redirect("x" * 64).warning)
            self.assertTrue(redirect(ticket.state).success)
            self.assertTrue(redirect(ticket.state).warning)
            self.assertFalse(post.called or get.called)
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(post.call_count, 1)
            self.assertEqual(get.call_count, 1)
            self.assertTrue(any("Triggered" in m.value for m in app.markdown))
            self.assertEqual(len(app.session_state["paper_vault"].rows), 1)
            self.assertNotIn("TEST", app.session_state["paper_vault"].blob)
            self.assertFalse(app.toggle)
            self.assertEqual(app.button(key="fy_test").label, "Test FYERS quotes")
            self.assertIn("NSE stock", [x.label for x in app.selectbox])
            get.return_value.json.return_value["d"]["NSE:SBIN-EQ"] = DATA
            app.button(key="fy_test").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(any("SBIN · NSE share" in m.value for m in app.markdown))
            self.assertTrue(any("Triggered" in m.value for m in app.markdown))
            self.assertEqual(
                set(app.session_state["fy_rotation"].checked), {INSTRUMENT}
            )
            self.assertNotIn(KEYS[1], str(app.main))
            self.assertNotIn("only-a-mock-code", str(app.main))
            app.sidebar.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertNotIn("fy_auth", app.session_state)
            self.assertNotIn("fy_rotation", app.session_state)
            self.assertNotIn("paper_vault", app.session_state)
            self.assertFalse(app.dataframe)

    def test_empty_watchlist_quote_without_paper_entry(self):
        root = Path(__file__).resolve().parents[1]
        doc = dict(session="2026-12-30", format=1, rows=[])
        pwd = "local-only-report-password"
        with TemporaryDirectory() as folder, patch.object(
            saved_scan, "FILE", Path(folder) / "report"
        ), patch.object(fv, "config", return_value=(KEYS[0], "example")), patch.object(
            ui, "instruments", return_value=q.directory("FYERS", MASTER)
        ) as master, patch.object(
            ui, "datetime"
        ) as clock, patch.object(
            f, "monotonic"
        ) as timer, patch.object(
            f.requests,
            "get",
            return_value=response(dict(s="ok", d={INSTRUMENT[0]: DATA})),
        ) as get:
            clock.now.return_value = NOW
            timer.return_value = 100
            original = saved_scan.pack(doc, pwd)
            saved_scan.FILE.write_bytes(original)
            app = AppTest.from_file(str(root / "app.py"), default_timeout=30).run()
            app.sidebar.radio[0].set_value("F&O scanner").run()
            self.assertNotIn("fy_test", [b.key for b in app.button])
            app.text_input[0].set_value(pwd)
            app.button[0].click().run()
            self.assertNotIn("fy_test", [b.key for b in app.button])
            self.assertFalse(master.called or get.called)
            app.session_state["fy_auth"] = (*KEYS, f.expiry(NOW))
            app.session_state["fy_rotation"] = f.Rotation()
            app.run()
            self.assertFalse(app.exception)
            self.assertFalse(app.toggle)
            self.assertTrue(master.called)
            self.assertEqual(app.selectbox[0].label, "NSE stock")
            self.assertEqual(app.button(key="fy_test").label, "Test FYERS quotes")
            self.assertFalse(get.called)
            master.side_effect = ValueError("directory failed")
            get.return_value.json.return_value["d"]["NSE:SBIN-EQ"] = DATA
            app.button(key="fy_test").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.kwargs["params"]["symbol"], "NSE:SBIN-EQ")
            self.assertTrue(any("quote verified" in m.value for m in app.success))
            self.assertTrue(any("option list" in m.value for m in app.warning))
            self.assertFalse(app.session_state["fy_rotation"].checked)
            self.assertFalse(app.selectbox)
            master.side_effect = None
            get.reset_mock()
            timer.return_value += 6
            next(
                b for b in app.button if b.label == "Retry contract list"
            ).click().run()
            self.assertFalse(app.exception)
            app.selectbox[0].set_value("TEST").run()
            app.selectbox[2].set_value("₹100 CE").run()
            self.assertFalse(get.called)

            def check():
                app.button(key="fy_option").click().run()
                self.assertFalse(app.exception)

            check()
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.kwargs["params"]["symbol"], INSTRUMENT[0])
            self.assertTrue(any("quote verified" in x.value for x in app.success))
            self.assertTrue(any("₹10.50" in x.value for x in app.markdown))
            self.assertNotIn("Triggered", str(app.main))
            check()
            self.assertEqual(get.call_count, 1)
            timer.return_value += 6
            clock.now.return_value = NOW + timedelta(seconds=31)
            check()
            self.assertFalse(app.success)
            self.assertTrue(any("stale" in x.value for x in app.warning))
            timer.return_value += 6
            get.return_value.status_code = 403
            check()
            self.assertNotIn("fy_auth", app.session_state)
            self.assertNotIn("fy_rotation", app.session_state)
            self.assertFalse(app.session_state["paper_vault"].rows)
            self.assertNotIn("fy_test", [b.key for b in app.button])
            self.assertEqual(saved_scan.FILE.read_bytes(), original)
            self.assertEqual(app.session_state["unlocked_scan"][1], doc)

    def test_manual_quote_respects_shared_pause_and_does_not_change_automatic_queue(
        self,
    ):
        rot = f.Rotation()
        with patch.object(f, "depth", return_value=DATA) as get, patch.object(
            f, "monotonic"
        ) as timer:
            timer.return_value = 100
            rot.poll(KEYS, {"789": INSTRUMENT})
            stock = ("NSE:SBIN-EQ", None)
            self.assertEqual(f.check_once(rot, KEYS, stock), DATA)
            with self.assertRaises(f.CheckTooSoon):
                f.check_once(rot, KEYS, stock)
            self.assertEqual(rot.quotes, {INSTRUMENT: DATA})
            self.assertEqual(rot.checked, {INSTRUMENT: 100})
            timer.return_value += 5
            get.side_effect = f.LimitReached
            with self.assertRaises(f.LimitReached):
                f.check_once(rot, KEYS, stock)
            self.assertTrue(rot.paused)
            with self.assertRaises(f.LimitReached):
                rot.poll(KEYS, {"789": INSTRUMENT})
            with self.assertRaises(f.LimitReached):
                f.check_once(rot, KEYS, stock)
            self.assertEqual(get.call_count, 3)

    def test_fyers_choices_filter_expired_and_ambiguous_contracts(self):
        master = q.directory("FYERS", MASTER)
        self.assertEqual(
            ui.quote_choices(master, NOW.date())["TEST"][("2027-01-25", 100, "CE")],
            INSTRUMENT,
        )
        self.assertFalse(ui.quote_choices(master, (NOW + timedelta(days=30)).date()))
        master[("123", "TEST", "2027-01-25", 100, "CE", 250)] = ("NSE:OTHER", "000")
        self.assertFalse(ui.quote_choices(master, NOW.date()))
