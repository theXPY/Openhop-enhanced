"""Offline wallet tests. All state lives in a temporary folder."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import fichas

NOW = int(datetime(2026, 11, 24, 12, tzinfo=timezone.utc).timestamp())
ACTIVE = fichas.Policy(capacity=2, refill_seconds=60, bad_day_bonus=1, bad_day_after=2)


class CreditTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="openhop-fichas-")))
        self.path = tmp / "fichas.db"
        stack.enter_context(patch.dict(os.environ, {"LOCALAPPDATA": str(tmp), "XDG_DATA_HOME": str(tmp)}))
        stack.enter_context(patch.object(fichas, "WALLET_FILE", self.path))
        stack.enter_context(patch.object(fichas, "DEST_DIR", tmp))
        stack.enter_context(patch.object(fichas, "POLICY", ACTIVE))
        self.clock = stack.enter_context(patch.object(fichas.time, "time", return_value=NOW))

    def use(self, mode="warp"):
        with fichas.address_change(mode) as change:
            self.assertEqual(change.retry_at, 0)
            change.used = True

    def test_measurement_tracks_shared_ip_changes_without_limiting(self):
        with patch.object(fichas, "POLICY", fichas.Policy(0, 0, 0, 0)):
            self.assertEqual(fichas.snapshot()["history"], [])
            self.assertFalse(self.path.exists())
            for _ in range(3):
                self.use()
            self.use("vpn")
            self.use("custom")
            status = fichas.snapshot()
            self.assertEqual(status["used_today"], 3)
            self.assertFalse(status["active"])
            self.assertNotIn("balance", status)
            self.assertEqual({item["kind"] for item in status["history"]}, {"ip"})

    def test_spend_reload_refill_and_cap(self):
        self.use("warp")
        self.use("tor")
        status = fichas.snapshot()
        self.assertEqual((status["balance"], status["next_refill"]), (0, NOW + 60))
        with fichas.address_change("clean") as change:
            self.assertEqual(change.retry_at, NOW + 60)
        self.clock.return_value = NOW + 60
        self.assertEqual(fichas.snapshot()["balance"], 1)
        self.clock.return_value = NOW + 600
        self.assertEqual(fichas.snapshot()["balance"], 2)
        self.use()
        self.assertEqual(fichas.snapshot()["next_refill"], NOW + 660)

    def test_failure_releases_a_reserved_credit(self):
        with self.assertRaises(ValueError), fichas.address_change("warp"):
            raise ValueError("mock IP change failed")
        self.assertEqual(fichas.snapshot()["balance"], 2)
        self.assertEqual(fichas.snapshot()["history"], [])

    def test_concurrent_requests_cannot_spend_the_same_credit(self):
        self.use()
        completed = Barrier(2, timeout=5)

        def attempt():
            with fichas.address_change("warp") as change:
                allowed = not change.retry_at
                completed.wait()
                change.used = allowed
                return allowed

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(lambda _: attempt(), range(2))), [False, True])
        self.assertEqual(fichas.snapshot()["balance"], 0)

    def test_abandoned_reservation_expires(self):
        token, _ = fichas._reserve(NOW)
        self.assertIsNotNone(token)
        self.assertEqual(fichas.snapshot()["balance"], 1)
        self.clock.return_value = NOW + fichas.HOLD_SECONDS
        self.assertEqual(fichas.snapshot()["balance"], 2)

    def test_extra_for_bad_day_uses_threshold_and_is_once_per_utc_day(self):
        self.use()
        self.use()
        fichas.grant_bad_day_bonus(1)
        self.assertEqual(fichas.snapshot()["balance"], 0)
        fichas.grant_bad_day_bonus(2)
        self.assertEqual(fichas.snapshot()["balance"], 1)
        self.use()
        fichas.grant_bad_day_bonus(3)
        self.assertEqual(fichas.snapshot()["balance"], 0)
        self.clock.return_value = NOW + 86400
        self.use()
        fichas.grant_bad_day_bonus(2)
        self.assertEqual(fichas.snapshot()["balance"], 2)

    def test_guard_keeps_pending_chats_until_a_credit_refills(self):
        import zen_guard as guard

        self.use()
        self.use()
        state = {"pending": {"chat": NOW}}
        with (
            patch.object(guard, "_egress_mode", return_value="warp"),
            patch.object(guard, "_save_state"),
            patch.object(guard, "_maintenance_block", return_value=False),
            patch.object(guard, "_rotate_connection") as rotate,
        ):
            guard._rotate(state, "mock-warp")
            rotate.assert_not_called()
            self.assertIn("chat", state["pending"])
            self.assertEqual(state["fichas_wait_until"], NOW + 60)
            self.clock.return_value = NOW + 59
            guard._retry_fichas(state, "mock-warp", NOW + 59)
            rotate.assert_not_called()
            self.clock.return_value = NOW + 60
            guard._retry_fichas(state, "mock-warp", NOW + 60)
            rotate.assert_called_once()
            self.assertNotIn("fichas_wait_until", state)


if __name__ == "__main__":
    unittest.main()
