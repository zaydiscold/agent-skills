"""Run independent macOS XCTest methods together with one incremental SwiftPM build."""

import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

SELECTOR = re.compile(r"[A-Za-z_]\w*\.[A-Za-z_]\w*/test\w*", re.ASCII)
PASSED = re.compile(r"Test Case '-\[([\w.]+) (\w+)\]' passed \(")


def test_filter(names):
    if (
        not names
        or len(set(names)) != len(names)
        or not all(map(SELECTOR.fullmatch, names))
    ):
        raise ValueError(
            "Use unique Target.Suite/testMethod names from swift test list"
        )
    return "^(" + "|".join(map(re.escape, names)) + ")$"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-path", type=Path, default=Path.cwd())
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("methods", nargs="+")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        pattern = test_filter(args.methods)
    except ValueError as exc:
        parser.error(str(exc))
    command = [
        "swift",
        "test",
        "--package-path",
        str(args.package_path.resolve()),
        "--jobs",
        str(args.jobs),
        "--filter",
        pattern,
    ]
    seen = Counter()
    with subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as child:
        for line in child.stdout:
            print(line, end="", flush=True)
            match = PASSED.match(line)
            if match:
                seen["/".join(match.groups())] += 1
    if child.returncode:
        return child.returncode if child.returncode > 0 else 128 - child.returncode
    if seen != Counter(args.methods):
        print(
            "Could not confirm exactly one macOS XCTest pass per method. Check the log for "
            "missing, skipped, extra or renamed tests or an unsupported format.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
