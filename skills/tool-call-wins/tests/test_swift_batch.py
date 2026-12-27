from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import swift_batch as batch


class SwiftBatchTests(unittest.TestCase):
    def test_literal_selection(self):
        pattern = batch.test_filter(["Target.Suite/testOne", "Target.Suite/testTwo"])
        self.assertTrue(re.match(pattern, "Target.Suite/testOne"))
        self.assertFalse(re.match(pattern, "TargetXSuite/testOne"))
        self.assertFalse(re.match(pattern, "Target.Suite/testOneExtra"))
        for invalid in ([], ["A.B/test.*"], ["A.B/testX"] * 2):
            with self.assertRaises(ValueError):
                batch.test_filter(invalid)

    def test_require_every_pass(self):
        line = "Test Case '-[Target.Suite testOne]' passed (0.001 seconds).\n"
        for output, code, expected in [
            ([], 0, 1),
            ([line], 0, 0),
            ([line, line], 0, 1),
            ([line], 9, 9),
        ]:
            child = MagicMock(stdout=output, returncode=code)
            with (
                patch.object(sys, "argv", ["swift_batch", "Target.Suite/testOne"]),
                patch.object(batch.subprocess, "Popen") as process,
                patch("builtins.print"),
            ):
                process.return_value.__enter__.return_value = child
                self.assertEqual(batch.main(), expected)
                self.assertNotIn("--skip-build", process.call_args.args[0])
