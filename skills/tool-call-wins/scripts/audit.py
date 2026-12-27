"""Aggregate a local T3 v2 database. Never emit tool input, output, names or IDs."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3

KINDS = (
    "command_execution",
    "dynamic_tool",
    "file_search",
    "web_search",
    "file_change",
    "subagent",
)
PERSON = {
    "askuserquestion",
    "ask_user_question",
    "request_user_input",
    "request_user_input_async",
    "request_secret",
    "get_user_input",
    "ask_user",
    "askuser",
}
TERMINAL = {"completed", "failed"}


def millis(text):
    if not text:
        return None
    date = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("Use an ISO date with a timezone")
    return round(date.timestamp() * 1000)


def union_ms(times):
    end = total = 0
    for a, b in sorted(times):
        total += max(0, b - max(a, end))
        end = max(b, end)
    return total


def group(kind, entry):
    if kind == "dynamic_tool":
        name = (entry.get("toolName") or "").lower().split(".")[-1].split("__")[-1]
        if name in PERSON:
            return "human"
        if name in (
            "wait",
            "wait_agent",
            "t3_thread_wait",
            "wait_for_task",
            "t3_background_wait",
            "sleep",
            "taskoutput",
        ):
            return "explicit wait"
        if name in ("read", "read_file", "view_file"):
            return "file read"
        if (
            name in ("qmd_search", "query", "qmd_query")
            and "qmd" in entry["toolName"].lower()
        ):
            return "QMD"
        if name == "tap" and "xcodebuildmcp" in entry["toolName"].lower():
            return "simulator tap"
        if name == "t3_thread_read":
            return "thread read"
        return "other tool"
    if kind != "command_execution":
        return kind
    cmd = shell_body(entry)
    for prefix in ("sleep", "swift test", "xcodebuild", "git status"):
        if re.match(prefix + r"(?:\s|$)", cmd):
            return prefix
    return "shell"


def shell_body(entry):
    cmd = entry.get("input") or ""
    if not isinstance(cmd, str):
        return ""
    cmd, wrapped = re.subn(r"^/bin/(?:ba|z)?sh -[lc]+ ", "", cmd.strip(), count=1)
    if wrapped and len(cmd) >= 2 and cmd[0] in ("'", '"') and cmd[-1] == cmd[0]:
        cmd = cmd[1:-1]
    cmd = cmd.lstrip()
    cmd = re.sub(r"^cd [^;&\n]+(?:&&|;)\s*", "", cmd)
    return cmd


def fixed_probe(cmd):
    if "<<" in cmd or re.search(r"\b(?:while|until|for)\b", cmd):
        return None
    match = re.match(
        r"sleep\s+(\d+(?:\.\d+)?)(?:s)?\s*(?:;|&&|\n)\s*"
        r"(?:cat|tail|head|ls|stat|ps|pgrep|grep|rg|wc|test|curl|git status|gh run view)\b",
        cmd,
    )
    return float(match[1]) if match else None


def summary(times):
    d = sorted(b - a for a, b in times)
    out = {
        "n": len(d),
        "sum_h": round(sum(d) / 3600000, 4),
        "wall_h": round(union_ms(times) / 3600000, 4),
    }
    if d:
        for p in (50, 95, 99):
            out[f"p{p}_ms"] = d[math.ceil(p * len(d) / 100) - 1]
    return out


def audit(db, until):
    runs = {}
    for (
        i,
        t,
        b,
        e,
    ) in db.execute("""SELECT run_id,thread_id,json_extract(payload_json,'$.startedAt'),
        completed_at FROM orchestration_v2_projection_runs WHERE completed_at IS NOT NULL"""):
        b, e = millis(b), millis(e)
        if b is not None and b <= e <= until:
            runs[i] = (t, b, e)
    by_run, groups = defaultdict(list), defaultdict(list)
    counts = Counter()
    machines, all_timed, linked, logins = [], [], [], []
    collisions = Counter()
    probes, capped = [], []
    probe_ms = 0
    taps = {"delay": [], "no_delay": []}
    requested = 0
    for i, k, status, raw in db.execute(
        """SELECT run_id,type,status,payload_json
        FROM orchestration_v2_projection_turn_items WHERE type IN (?,?,?,?,?,?)""",
        KINDS,
    ):
        item = json.loads(raw)
        b, e = millis(item.get("startedAt")), millis(item.get("completedAt"))
        if (b is not None and b > until) or (e is not None and e > until):
            continue
        if b is None or e is None or e < b or status not in TERMINAL:
            counts["excluded_status_or_time"] += 1
            continue
        g = group(k, item)
        all_timed.append((b, e))
        groups[g].append((b, e))
        if (
            g == "simulator tap"
            and status == "completed"
            and item.get("toolName") == "mcp__XcodeBuildMCP__tap"
        ):
            args = item.get("input")
            if isinstance(args, dict) and {"x", "y"} <= args.keys() <= {
                "x",
                "y",
                "preDelay",
                "postDelay",
                "simulatorId",
            }:
                delays = [args.get(k) or 0 for k in ("preDelay", "postDelay")]
                if all(
                    isinstance(d, (int, float)) and math.isfinite(d) and d >= 0
                    for d in delays
                ):
                    requested += sum(delays)
                    taps["delay" if sum(delays) else "no_delay"].append((b, e))
        if g == "sleep":
            delay = fixed_probe(shell_body(item))
            if delay is not None:
                probes.append((b, e))
                probe_ms += min(e - b, delay * 1000)
        if g == "file read" and i and e - b > 10000:
            collisions[i, e] += 1
        if k == "command_execution" and str(item.get("input")).startswith(
            "/bin/zsh -lc "
        ):
            logins.append(e - b)
        if g in ("human", "subagent"):
            continue
        machines.append((b, e))
        if i not in runs:
            counts["no_closed_run"] += 1
            continue
        _, start, stop = runs[i]
        a, z = max(b, start), min(e, stop)
        if z < a:
            counts["outside_run"] += 1
            continue
        by_run[i].append((a, z))
        linked.append((a, z))
        capped.append((a, min(z, a + 300000)))
    return {
        "until_ms": until,
        "threads_with_closed_runs": len({t for t, _, _ in runs.values()}),
        "closed_runs": summary([(b, e) for _, b, e in runs.values()]),
        "all_timed": summary(all_timed),
        "excluding_human_and_subagent": summary(machines),
        "within_closed_runs": summary(linked),
        "coordinate_tap_samples": {key: summary(v) for key, v in taps.items()},
        "coordinate_tap_requested_delay_s": round(requested, 3),
        "fixed_probes": summary(probes),
        "fixed_probes_requested_capped_h": round(probe_ms / 3600000, 4),
        "login_capped_at_500ms_h": round(sum(min(t, 500) for t in logins) / 3600000, 4),
        "sensitivity_cap_each_call_at_5min_wall_h": round(
            union_ms(capped) / 3600000, 4
        ),
        "sum_of_per_run_tool_union_h": round(
            sum(map(union_ms, by_run.values())) / 3600000, 4
        ),
        "slow_read_count": sum(collisions.values()),
        "slow_reads_sharing_run_and_end_ms": sum(
            n for n in collisions.values() if n > 1
        ),
        "zsh_login_calls": len(logins),
        "login_under_10ms": sum(t < 10 for t in logins),
        "exclusions": dict(counts),
        "groups": {g: summary(v) for g, v in sorted(groups.items())},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, default=Path.home() / ".t3/userdata/statev2.sqlite"
    )
    parser.add_argument(
        "--until",
        type=millis,
        default=round(datetime.now(timezone.utc).timestamp() * 1000),
    )
    args = parser.parse_args()
    conn = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        conn.execute("BEGIN")
        print(json.dumps(audit(conn, args.until), indent=2))
    finally:
        conn.close()
