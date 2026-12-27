import json
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit


class TimingTests(unittest.TestCase):
    def test_union(self):
        self.assertEqual(audit.union_ms([(7, 9), (1, 6), (8, 11), (2, 4), (1, 4)]), 9)
        self.assertEqual(audit.union_ms([]), 0)

    def test_wrapped_whole_command(self):
        for prefix in ("swift test", "git status"):
            self.assertEqual(
                audit.group("command_execution", {"input": f'/bin/zsh -lc "{prefix}"'}),
                prefix,
            )

    def test_probe_detection(self):
        self.assertEqual(
            audit.fixed_probe(
                audit.shell_body(
                    {"input": '/bin/zsh -lc "cd x && sleep 3; tail output"'}
                )
            ),
            3,
        )
        for cmd in (
            "sleep 3; for i in *",
            "sleep 3; cat <<EOF",
            "sleep 3; deploy",
            "echo sleep 3; cat file",
        ):
            self.assertIsNone(audit.fixed_probe(cmd))

    def test_simulator_delay_sample(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript("""
            CREATE TABLE orchestration_v2_projection_runs(run_id,thread_id,payload_json,completed_at);
            CREATE TABLE orchestration_v2_projection_turn_items(run_id,type,status,payload_json);
        """)
        for args in (
            {"x": 1, "y": 2, "postDelay": 1.5},
            {"x": 1, "y": 2},
            {"id": "ignore"},
        ):
            item = {
                "startedAt": "2026-01-01T00:00:00Z",
                "completedAt": "2026-01-01T00:00:02Z",
                "toolName": "mcp__XcodeBuildMCP__tap",
                "input": args,
            }
            conn.execute(
                "insert into orchestration_v2_projection_turn_items values (null,'dynamic_tool','completed',?)",
                (json.dumps(item),),
            )
        result = audit.audit(conn, audit.millis("2026-01-02T00:00:00Z"))
        self.assertEqual(result["coordinate_tap_requested_delay_s"], 1.5)
        for sample in result["coordinate_tap_samples"].values():
            self.assertEqual(sample["n"], 1)

    def test_closed_run_clipping_and_privacy(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript("""
            CREATE TABLE orchestration_v2_projection_runs(run_id,thread_id,payload_json,completed_at);
            CREATE TABLE orchestration_v2_projection_turn_items(run_id,type,status,payload_json);
        """)

        def stamp(t):
            return f"2026-01-01T00:00:{t:02d}Z"

        for run in ("a", "b"):
            conn.execute(
                "insert into orchestration_v2_projection_runs values (?,?,?,?)",
                (run, "private", json.dumps({"startedAt": stamp(2)}), stamp(12)),
            )

        def add(run, name, start, end, status="completed", kind="dynamic_tool"):
            data = {
                "startedAt": stamp(start),
                "completedAt": stamp(end) if end else None,
                "toolName": name,
                "input": "private",
            }
            conn.execute(
                "insert into orchestration_v2_projection_turn_items values (?,?,?,?)",
                (run, kind, status, json.dumps(data)),
            )

        add("a", "private", 1, 6)
        add("a", "private", 4, 8, "failed")
        add("b", "private", 5, 14)
        add("b", "mcp__t3-code__request_secret", 1, 14)
        add("a", "private", 1, 14, kind="subagent")
        add("a", "private", 1, 14, "interrupted")
        add("a", "private", 20, 21)
        add(None, "private", 3, 11)
        add("a", "private", 1, 40)
        add("a", "private", 31, None, "running")
        result = audit.audit(conn, audit.millis(stamp(30)))
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(result["within_closed_runs"]["n"], 3)
        self.assertEqual(result["within_closed_runs"]["wall_h"], round(10 / 3600, 4))
        self.assertEqual(result["sum_of_per_run_tool_union_h"], round(13 / 3600, 4))
        self.assertEqual(
            result["exclusions"],
            {"excluded_status_or_time": 1, "no_closed_run": 1, "outside_run": 1},
        )
