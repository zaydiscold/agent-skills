import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "wait_ready.py"
spec = importlib.util.spec_from_file_location("wait_ready", SCRIPT)
wait_ready = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wait_ready)
UDID = "AAAAAAAA-1111-4222-8333-BBBBBBBBBBBB"


class WaitReadyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def check(self, expected, *argv):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *argv],
            cwd=self.root,
            capture_output=True,
            timeout=3,
            text=True,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertEqual(result.stdout, "")
        return result.stderr

    def test_file_and_directory(self):
        marker = self.root / "ready"
        marker.touch()
        self.check(0, "--file", marker)
        self.check(1, "--timeout", ".05", "--file", self.root)

    def test_pending_then_success(self):
        marker = self.root / "ready"
        timer = threading.Timer(0.25, marker.touch)
        timer.start()
        self.addCleanup(timer.join)
        self.check(0, "--timeout", "2", "--probe", "/bin/test", "-f", marker)

    def test_probe_literal_arguments(self):
        self.check(0, "--probe", "/bin/test", "$(touch leak)", "=", "$(touch leak)")
        self.assertFalse((self.root / "leak").exists())

    def test_errors_are_distinct_from_timeout(self):
        self.check(2, "--probe", self.root / "missing")
        self.check(2, "--probe", sys.executable, "-c", "raise SystemExit(3)")
        self.check(1, "--timeout", ".1", "--probe", "/bin/sleep", "10")

    def test_invalid_arguments(self):
        for argv in [
            ["--probe"],
            ["--timeout", "nan", "--file", "x"],
            ["--timeout", "-1", "--file", "x"],
            ["--label", "Done"],
            ["--udid", UDID, "--file", "x"],
            ["--udid", "bad", "--label", "Done"],
        ]:
            with self.subTest(argv=argv):
                self.check(2, *argv)

    def test_axe_requests_only_the_selected_screen(self):
        argv = [str(SCRIPT), "--udid", UDID.lower(), "--label", "Continue"]
        with (
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(wait_ready, "probe", return_value=True) as observe,
        ):
            self.assertEqual(wait_ready.main(), 0)
            observe.assert_called_once_with(
                ["axe", "describe-ui", "--minimal-keys", "--udid", UDID],
                mock.ANY,
                "Continue",
            )

    def test_axe_visible_only(self):
        clip = dict(x=0, y=0, width=300, height=500)
        tree = [
            dict(
                frame=clip,
                children=[
                    dict(frame=clip, AXLabel="Continue"),
                    dict(frame=clip, AXValue="Complete"),
                    dict(frame=clip, AXLabel="Hidden", hidden=True),
                    dict(frame=dict(clip, y=501), AXLabel="Elsewhere"),
                ],
            )
        ]
        self.assertTrue(wait_ready.visible_label(tree, "Continue"))
        self.assertTrue(
            wait_ready.visible_label({"data": {"result": tree}}, "Complete")
        )
        for label in ["Hidden", "Elsewhere", "Cont"]:
            self.assertFalse(wait_ready.visible_label(tree, label))
        with self.assertRaises(ValueError):
            wait_ready.visible_label({"didError": True, "data": {}}, "Continue")
        with self.assertRaises(ValueError):
            wait_ready.visible_label({}, "Continue")


if __name__ == "__main__":
    unittest.main()
