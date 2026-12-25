"""Offline regression for a slow Windows scheduled worker."""

import os
import shutil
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

    def test_stale_task_from_another_install_is_not_current(self):
        # The exact failure: a sign-in task still pointing at a deleted/other copy. Windows accepts
        # "schtasks /Run", reports success, and no worker ever starts.
        xml = (
            "<Task><Actions><Exec>"
            "<Command>C:\\Users\\someone\\Downloads\\openhopLatest.exe</Command>"
            "<Arguments>--worker guard</Arguments>"
            "</Exec></Actions></Task>"
        )
        with patch.object(app, "_task_xml", return_value=xml):
            self.assertFalse(app._task_is_current(app.TASK_GUARD, "guard"))

    def test_task_matches_this_frozen_build_only(self):
        current_exe = os.environ.get("COMSPEC") or shutil.which("cmd.exe")
        other_exe = sys.executable
        if not current_exe or not other_exe or current_exe == other_exe:
            self.skipTest("needs two existing executables")
        xml_for = lambda cmd, args: (
            f"<Task><Actions><Exec><Command>{cmd}</Command><Arguments>{args}</Arguments>"
            "</Exec></Actions></Task>"
        )
        with patch.object(app.sys, "frozen", True, create=True), \
                patch.object(app.sys, "executable", current_exe), \
                patch.object(app, "_task_xml", return_value=xml_for(current_exe, "--worker keeper")):
            self.assertTrue(app._task_is_current(app.TASK_KEEPER, "keeper"))
        with patch.object(app.sys, "frozen", True, create=True), \
                patch.object(app.sys, "executable", current_exe), \
                patch.object(app, "_task_xml", return_value=xml_for(other_exe, "--worker keeper")):
            self.assertFalse(app._task_is_current(app.TASK_KEEPER, "keeper"))

    def test_source_task_matches_deployed_script(self):
        py = sys.executable
        script = str(app.SCRIPTS_DIR / "zen_guard.py")
        xml = (
            f"<Task><Actions><Exec><Command>{py}</Command>"
            f"<Arguments>\"{script}\"</Arguments></Exec></Actions></Task>"
        )
        with patch.object(app.sys, "frozen", False, create=True), \
                patch.object(app, "_task_xml", return_value=xml):
            self.assertTrue(app._task_is_current(app.TASK_GUARD, "guard"))

    def test_missing_task_xml_is_not_current(self):
        with patch.object(app, "_task_xml", return_value=""):
            self.assertFalse(app._task_is_current(app.TASK_GUARD, "guard"))

    def test_stale_task_is_replaced_and_launched_directly(self):
        clock = SimpleNamespace(now=0.0)
        proc = SimpleNamespace(poll=lambda: None)
        with (
            patch.dict(app._worker_start_until, clear=True),
            patch.object(app, "_is_mutex_held", return_value=False),
            patch.object(app, "_deploy_scripts_and_shims"),
            patch.object(app, "_task_exists", return_value=True),
            patch.object(app, "_task_is_current", return_value=False),
            patch.object(app, "_register_worker_tasks") as register,
            patch.object(app, "run_hidden") as run,
            patch.object(app, "_find_pythonw", return_value=None),
            patch.object(app.sys, "frozen", True, create=True),
            patch.object(app.subprocess, "Popen", return_value=proc) as popen,
            patch.object(app.time, "monotonic", side_effect=lambda: clock.now),
            patch.object(app.time, "sleep", side_effect=lambda s: setattr(clock, "now", clock.now + s)),
        ):
            self.assertEqual(app._start_worker("guard", wait=0.5), (True, "starting"))
            register.assert_called_once()
            run.assert_not_called()       # never ask Windows to run the stale task
            popen.assert_called_once()
            self.assertIn("--worker", popen.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
