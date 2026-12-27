#!/usr/bin/env python3
"""Wait for a fresh marker, successful read-only probe, or simulator label."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid


def visible_label(snapshot, label):
    """Match exact labels and text values inside the app's accessibility frame."""
    if isinstance(snapshot, dict) and "data" in snapshot:
        if snapshot.get("didError"):
            raise ValueError("AXe reported an error")
        snapshot = snapshot["data"]["result"]
    if isinstance(snapshot, dict):
        snapshot = snapshot.get("elements")
    if not isinstance(snapshot, list):
        raise ValueError("unrecognized AXe tree")

    def bounds(node):
        box = node["frame"]
        x, y = box["x"], box["y"]
        return x, y, x + box["width"], y + box["height"]

    for root in snapshot:
        left, top, right, bottom = bounds(root)
        stack = [root]
        while stack:
            node = stack.pop()
            if node.get("hidden") or node.get("visible") is False:
                continue
            if label in (node.get("AXLabel"), node.get("AXValue")):
                x, y, xmax, ymax = bounds(node)
                if max(x, left) < min(xmax, right) and max(y, top) < min(ymax, bottom):
                    return True
            stack.extend(node.get("children", []))
    return False


def probe(argv, deadline, label=None):
    output = subprocess.PIPE if label is not None else subprocess.DEVNULL
    with subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    ) as process:
        try:
            data, _ = process.communicate(timeout=max(0, deadline - time.monotonic()))
        finally:
            if process.returncode is None:
                # A probe can have children holding the output pipe open.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        if label is None and process.returncode == 1:
            return False
        if process.returncode != 0:
            raise ValueError(f"probe exited with status {process.returncode}")
        return label is None or visible_label(json.loads(data), label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--timeout", type=float, default=10, help="total seconds (default 10)"
    )
    parser.add_argument(
        "--udid", type=uuid.UUID, help="booted simulator UUID, required with --label"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--file",
        type=Path,
        help="unique per-run success marker published atomically, never an existing log",
    )
    mode.add_argument("--label", help="exact AXe accessibility label or text value")
    mode.add_argument(
        "--probe",
        nargs=argparse.REMAINDER,
        metavar="ARGV",
        help="repeatable read-only command last (0 ready, 1 pending, other error)",
    )
    args = parser.parse_args()
    if not 0 < args.timeout <= 86400:
        parser.error("--timeout must be positive and at most 86400 seconds")
    if args.probe == []:
        parser.error("--probe needs an executable")
    if (args.udid is None) != (args.label is None) or args.label == "":
        parser.error("provide --udid and a nonempty --label together")
    argv = args.probe
    if args.label is not None:
        argv = [
            "axe",
            "describe-ui",
            "--minimal-keys",
            "--udid",
            str(args.udid).upper(),
        ]

    deadline = time.monotonic() + args.timeout
    interval = 0.025 if args.file else 0.1
    try:
        while time.monotonic() < deadline:
            if args.file is not None:
                ready = args.file.is_file()
            else:
                ready = probe(argv, deadline, args.label)
            remaining = deadline - time.monotonic()
            if ready and remaining >= 0:
                return 0
            if remaining <= 0:
                break
            time.sleep(min(interval, remaining))
            interval = min(interval * 1.5, 0.5)
    except subprocess.TimeoutExpired:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"wait_ready: {exc}", file=sys.stderr)
        return 2
    print(f"wait_ready: timed out after {args.timeout:g}s", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
