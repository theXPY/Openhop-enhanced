"""Offline regression for a slow Windows scheduled worker."""

import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import webview  # noqa: F401
except ImportError:  # backend tests don't open a window; let them run without the GUI dependency
    sys.modules["webview"] = types.ModuleType("webview")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
# Avoid writing the GUI startup log when importing the module.
with patch.object(sys, "argv", [__file__, "--doctor"]):
    import openhop_app as app


class TestStartWorker(unittest.TestCase):
    def test_late_mutex_does_not_launch_a_second_process(self):
        clock = SimpleNamespace(now=0.0)

        def sleep(seconds):
            clock.now += seconds

        with (
            patch.dict(app._worker_start_until, clear=True),
            patch.object(app, "_is_mutex_held", side_effect=lambda _: clock.now >= 7),
            patch.object(app, "_deploy_scripts_and_shims"),
            patch.object(app, "_task_exists", return_value=True),
            patch.object(app, "_task_is_current", return_value=True),
            patch.object(app, "run_hidden", return_value=SimpleNamespace(returncode=0)) as run,
            patch.object(app, "_find_pythonw") as fallback,
            patch.object(app.time, "monotonic", side_effect=lambda: clock.now),
            patch.object(app.time, "sleep", side_effect=sleep),
        ):
            self.assertEqual(app._start_worker("keeper"), (True, "starting"))
            self.assertEqual(app._start_worker("keeper"), (True, "starting"))
            clock.now = 7
            self.assertEqual(app._start_worker("keeper"), (True, "already running"))
            run.assert_called_once()
            fallback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
