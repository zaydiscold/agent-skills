import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "qmd_exact.py"
spec = importlib.util.spec_from_file_location("qmd_exact", SCRIPT)
exact = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exact)


class ExactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.index = Path(temp.name) / "index #1?.sqlite"
        with closing(sqlite3.connect(self.index)) as db:
            db.executescript("""
                CREATE TABLE documents(id INTEGER PRIMARY KEY,collection,path,title,active);
                CREATE TABLE store_collections(name TEXT PRIMARY KEY,include_by_default);
                CREATE VIRTUAL TABLE documents_fts USING fts5(
                    filepath, title, body, tokenize='porter unicode61'
                );
                INSERT INTO store_collections VALUES ('docs',1), ('opt-in',0);
            """)
            for i, (name, active, body) in enumerate(
                [
                    ("opt-in", 1, "build-tool"),
                    ("docs", 0, "build-tool"),
                    ("docs", 1, "build tool"),
                    ("docs", 1, "Build-Tool"),
                    ("docs", 1, 'build-tool and "nested" quotes'),
                    ("docs", 1, "other"),
                ],
                start=1,
            ):
                path = f"{i}.md"
                title = f"Doc {i}"
                db.execute(
                    "INSERT INTO documents VALUES (?,?,?,?,?)",
                    (i, name, path, title, active),
                )
                db.execute(
                    "INSERT INTO documents_fts(rowid,filepath,title,body) VALUES (?,?,?,?)",
                    (i, name + "/" + path, title, body),
                )
            db.commit()

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, SCRIPT, "--index-path", self.index, *args],
            capture_output=True,
            text=True,
            timeout=5,
        )

    def test_default_scope_literal_and_read_only(self):
        before = self.index.read_bytes()
        self.assertEqual(
            exact.lookup(self.index, "build-tool", limit=1),
            [{"file": "qmd://docs/5.md", "title": "Doc 5"}],
        )
        self.assertEqual(self.index.read_bytes(), before)

    def test_collection_can_opt_in_and_limit_applies_after_filter(self):
        self.assertEqual(
            exact.lookup(self.index, "build-tool", "opt-in")[0]["file"],
            "qmd://opt-in/1.md",
        )
        self.assertEqual(len(exact.lookup(self.index, "Doc", limit=2)), 2)
        self.assertEqual(exact.lookup(self.index, "docs/6.md")[0]["title"], "Doc 6")

    def test_literals_cannot_change_query(self):
        self.assertEqual(
            exact.lookup(self.index, '"nested" quotes')[0]["title"], "Doc 5"
        )
        self.assertEqual(exact.lookup(self.index, 'absent" OR "other'), [])
        self.assertEqual(exact.lookup(self.index, "other", "docs' OR 1=1 --"), [])

    def test_missing_index_is_an_error_and_does_not_create_a_db(self):
        missing = self.index.with_name("missing.sqlite")
        result = self.cli("--index-path", missing, "other")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(missing.exists())

    def test_cli_hit_and_miss(self):
        hit = self.cli("other")
        self.assertEqual(hit.returncode, 0, hit.stderr)
        self.assertEqual(json.loads(hit.stdout)[0]["title"], "Doc 6")
        miss = self.cli("-c", "docs", "absent")
        self.assertEqual(miss.returncode, 1)
        self.assertEqual(json.loads(miss.stdout), [])
        self.assertIn("qmd query", miss.stderr)
        self.assertNotIn("docs", miss.stderr)
        self.assertNotIn("absent", miss.stderr)

    def test_bounds(self):
        for term in (" ", ":", "a\0b", "x" * 257):
            with self.assertRaises(ValueError):
                exact.lookup(self.index, term)
        for kwargs in (
            {"limit": 0},
            {"limit": 51},
            {"timeout_ms": 0},
            {"timeout_ms": 30001},
        ):
            with self.assertRaises(ValueError):
                exact.lookup(self.index, "other", **kwargs)

    def test_budget_expiry_is_not_a_miss(self):
        with closing(sqlite3.connect(self.index)) as db:
            db.executemany(
                "INSERT INTO documents VALUES (?, 'docs', 'item.md', 'test', 1)",
                ((i,) for i in range(7, 1007)),
            )
            db.executemany(
                "INSERT INTO documents_fts(rowid,body) VALUES (?, 'needle')",
                ((i,) for i in range(7, 1007)),
            )
            db.commit()
        with patch.object(exact.time, "monotonic", side_effect=[0.0, 5.0]):
            with self.assertRaisesRegex(sqlite3.OperationalError, "interrupted"):
                exact.lookup(self.index, "needle", timeout_ms=1000)

    def test_environment(self):
        with patch.dict(os.environ, {"INDEX_PATH": "", "XDG_CACHE_HOME": "/cache"}):
            self.assertEqual(exact.default_index(), Path("/cache/qmd/index.sqlite"))
            os.environ["INDEX_PATH"] = str(self.index)
            self.assertEqual(exact.default_index(), self.index)


if __name__ == "__main__":
    unittest.main()
