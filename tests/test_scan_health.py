"""Offline checks for the public, status-only GitHub Actions output."""

from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import after_close
from services.portfolio import BOOKS
from services.swing import RULES, SMC

NOW = datetime(2027, 1, 1, 18)
DAY = NOW.date()
STAMP = DAY.isoformat()


def account():
    return dict(through=STAMP, daily=[dict(date=STAMP)], plan=[])


def report():
    return dict(
        format=1,
        rows=[],
        paper_version=4,
        session=STAMP,
        books={name: account() for name in BOOKS},
        options=dict(account(), due="2027-01-04"),
        swings={rule: account() for rule in RULES},
        swing_trial={
            limit: {rule: account() for rule in RULES}
            for limit in ("10 sessions", "30 sessions")
        },
        smc={SMC: account()},
        lab=dict(test_end=STAMP),
    )


def health(item):
    output = StringIO()
    with redirect_stdout(output):
        after_close.log_health(item, DAY)
    return output.getvalue().strip()


class ScanHealth(TestCase):
    def test_no_signals_is_healthy_and_unchanged(self):
        doc = report()
        old = deepcopy(doc)
        self.assertEqual(health(doc), "Screener components current.")
        self.assertEqual(old, doc)

    def test_detects_stale_and_missing_sections_without_leaking_values(self):
        doc = report()
        doc["books"]["monthly"]["daily"] = []
        doc["options"]["due"] = "2027-01-02"
        doc["swings"]["Pullback"]["through"] = "old"
        del doc["swing_trial"]["30 sessions"]["Rank only"]
        doc["smc"]["error"] = "sensitive detail\n::error::private"
        doc["lab"]["test_end"] = "old"
        self.assertEqual(
            health(doc),
            "::warning::Screener components incomplete - cash portfolios, "
            "stock options, cash swings, swing comparison, Smart Money cash, AI research",
        )

    def test_component_error_visible_even_if_dates_look_current(self):
        doc = report()
        doc["options"]["error"] = "private failure"
        doc["options"]["plan"] = [{"symbol": "PRIVATE"}]
        self.assertEqual(
            health(doc), "::warning::Screener components incomplete - stock options"
        )
        doc["swings"] = None
        self.assertEqual(health(doc), "::warning::Screener health check unavailable")

    def test_only_new_encrypted_report_emits_health(self):
        item = report()
        item["smc"] = {"error": "private text"}
        password = "offline test of status messages"
        output = StringIO()
        with TemporaryDirectory() as folder, patch.dict(
            after_close.os.environ, {"GITHUB_ACTIONS": "false"}
        ), patch.object(after_close, "build", return_value=item), redirect_stdout(output):
            path = Path(folder) / "sample.scan"
            self.assertTrue(after_close.run(NOW, password, path, feed=object()))
            original = path.read_bytes()
            self.assertFalse(after_close.run(NOW, password, path, feed=object()))
            self.assertEqual(original, path.read_bytes())
            self.assertEqual(after_close.saved_scan.unpack(original, password), item)
        self.assertEqual(
            output.getvalue().strip(),
            "::warning::Screener components incomplete - Smart Money cash",
        )
