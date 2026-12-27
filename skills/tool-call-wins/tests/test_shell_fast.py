from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import shell_fast as shell


@unittest.skipUnless(shutil.which("zsh"), "needs zsh")
class ShellTests(unittest.TestCase):
    def test_only_known_lines_can_be_staged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "stage"
            dest.mkdir()
            for name, line in ((".zshenv", shell.BREW), (".zprofile", shell.PYENV)):
                (root / name).write_text("echo untouched\n" + line + "\n")
            shell.stage(root, dest)
            self.assertIn("T3_FULL_INIT", (dest / ".zprofile").read_text())
            self.assertEqual(
                (root / ".zshenv").read_text(), "echo untouched\n" + shell.BREW + "\n"
            )
            self.assertTrue(
                (dest / ".zshenv").read_text().startswith("echo untouched\n")
            )
            with self.assertRaises(FileExistsError):
                shell.stage(root, dest)
            (root / ".zshenv").write_text(shell.BREW + "\n" + shell.BREW + "\n")
            with self.assertRaises(ValueError):
                shell.stage(root, dest)

    def test_shim_order_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "shims").mkdir()
            for name in ("python", "python3"):
                f = root / "shims" / name
                f.touch(mode=0o755)
            code = (
                r"""PYENV_ROOT=$1
T3CODE_THREAD_ID=$2
T3_FULL_INIT=$3
pyenv() { echo 'echo normal' }
path=("/bin" "$1/shims" "/usr/bin" "$1/shims")
"""
                + shell.PYENV_FAST
                + '\nprint -r -- "$PATH"'
            )

            def run(thread="test", full=""):
                return subprocess.check_output(
                    ["/bin/zsh", "-fc", code, "zsh", tmp, thread, full], text=True
                )

            self.assertEqual(run(), f"{root}/shims:/bin:/usr/bin\n")
            self.assertTrue(run("").startswith("normal\n"))
            self.assertTrue(run(full="1").startswith("normal\n"))
            (root / "shims/python").unlink()
            self.assertTrue(run().startswith("normal\n"))
