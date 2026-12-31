import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock

from streamlit.testing.v1 import AppTest
from services import option_quotes as q, saved_scan, options as o

NOW = datetime(2026, 12, 31, 11, 0, tzinfo=q.IST)
PLAN = dict(
    symbol="TEST",
    expiry="2027-01-25",
    strike=100,
    kind="CE",
    token="789",
    lot=250,
    trigger=10,
    maximum=10.3,
    move=1.2,
    volume=130,
    due="2026-12-31",
)
QUOTE = dict(
    instrument_token=345,
    last_trade_time="2026-12-31 10:59:55",
    last_price=10.5,
    ohlc={"open": 9.5, "low": 9, "high": 11},
)
KITE = b"exchange,segment,exchange_token,name,expiry,strike,instrument_type,lot_size,tradingsymbol,instrument_token\nNFO,NFO-OPT,789,TEST,2027-01-25,100,CE,250,TEST27JAN100CE,345\n"
DHAN = b"EXCH_ID,SEGMENT,INSTRUMENT,SECURITY_ID,UNDERLYING_SYMBOL,SM_EXPIRY_DATE,STRIKE_PRICE,OPTION_TYPE,LOT_SIZE,UNDERLYING_SECURITY_ID\nNSE,D,OPTSTK,789,TEST,2027-01-25,100,CE,250.0,100\n"


class Quotes(unittest.TestCase):
    def test_identity_and_freshness(self):
        for provider, blob in [("Dhan", DHAN), ("Zerodha", KITE)]:
            directory = q.directory(provider, blob)
            self.assertTrue(q.match(directory, PLAN))
            for k, v in [
                ("symbol", "OLD"),
                ("expiry", "2027-02-23"),
                ("strike", 105),
                ("kind", "PE"),
                ("lot", 200),
                ("token", "780"),
            ]:
                self.assertIsNone(q.match(directory, {**PLAN, k: v}))
        for stamp in [
            "2026-12-31 10:59:29",
            "2026-12-31 11:10:00",
            None,
            "2026-12-30 11:00:00",
        ]:
            self.assertIsNone(q.assess(PLAN, dict(QUOTE, last_trade_time=stamp), NOW))
        self.assertIsNone(q.assess(PLAN, QUOTE, NOW.replace(hour=16)))
        self.assertIsNone(q.assess(PLAN, dict(QUOTE, last_price=float("nan")), NOW))
        self.assertIsNone(q.assess(PLAN, None, NOW))
        result = q.assess(PLAN, QUOTE, NOW)
        self.assertEqual(result["entry"], 10.05)
        self.assertEqual(len(result["statuses"]), 2)
        self.assertEqual(
            q.assess(PLAN, dict(QUOTE, ohlc=dict(QUOTE["ohlc"], open=10.4)), NOW)[
                "state"
            ],
            "Opening gap",
        )

    def test_broker_boundaries(self):
        for provider, blob, method in [
            ("Dhan", DHAN, "post"),
            ("Zerodha", KITE, "get"),
        ]:
            which = q.match(q.directory(provider, blob), PLAN)
            resp = Mock(status_code=200)
            data = {which[0]: QUOTE}
            resp.json.return_value = dict(
                status="success",
                data=data if provider == "Zerodha" else {"NSE_FNO": data},
            )
            with patch.object(q.requests, method, return_value=resp) as request:
                self.assertEqual(
                    q.snapshots(provider, ("id", "dummy"), {"789": which}),
                    {"789": QUOTE},
                )
                self.assertEqual(request.call_count, 1)
                self.assertTrue(request.call_args.args[0].endswith("/quote"))
                self.assertFalse(request.call_args.kwargs["allow_redirects"])
                resp.status_code = 403
                with self.assertRaises(PermissionError):
                    q.snapshots(provider, ("id", "dummy"), {"789": which})

    def test_authenticated_app(self):
        from services import option_view as ui

        doc = dict(
            format=1,
            rows=[],
            session="2026-12-30",
            options=dict(
                o.blank(),
                through="2026-12-30",
                due=PLAN["due"],
                plan=[PLAN],
                eligible=150,
                ban="Unverified",
            ),
        )
        pwd = "testing a locked session only"
        with TemporaryDirectory() as folder, patch.object(
            ui, "settings", return_value=("Dhan", ("123", "dummy"))
        ), patch.object(
            ui, "instruments", return_value=q.directory("Dhan", DHAN)
        ), patch.object(
            ui, "datetime"
        ) as dt, patch.object(
            q, "snapshots", return_value={"789": QUOTE}
        ) as snapshots:
            dt.now.return_value = NOW
            path = Path(folder) / "latest.scan"
            with patch.object(saved_scan, "FILE", path):
                path.write_bytes(saved_scan.pack(doc, pwd))
                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "app.py"),
                    default_timeout=30,
                ).run()
                app.sidebar.radio[0].set_value("F&O scanner").run()
                self.assertFalse(snapshots.called)
                app.text_input[0].set_value(pwd)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertTrue(snapshots.called)
                self.assertTrue(any("Triggered" in m.value for m in app.markdown))
                snapshots.reset_mock()
                app.sidebar.button[0].click().run()
                self.assertFalse(snapshots.called)
                self.assertFalse(app.dataframe)
                self.assertFalse(app.exception)
