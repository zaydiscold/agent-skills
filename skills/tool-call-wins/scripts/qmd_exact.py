#!/usr/bin/env python3
"""Look up a known literal in an existing QMD index without loading a model.

The FTS phrase supplies token candidates. A case-sensitive substring check
rejects punctuation and stemming false positives. Results are pointers only.
Exit 0 for matches, 1 for a miss, 2 if the lookup could not be completed.
"""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from contextlib import closing


def default_index():
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return Path(os.environ.get("INDEX_PATH") or cache / "qmd/index.sqlite")


def lookup(index, term, collection=None, limit=5, timeout_ms=2000):
    if (
        not term.strip()
        or len(term) > 256
        or "\0" in term
        or not any(c.isalnum() for c in term)
    ):
        raise ValueError(
            "provide a literal of at most 256 characters containing a letter or digit"
        )
    if not 1 <= limit <= 50 or not 1 <= timeout_ms <= 30000:
        raise ValueError("limit must be 1–50 and timeout-ms must be 1–30000")
    deadline = time.monotonic() + timeout_ms / 1000
    uri = Path(index).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=timeout_ms / 1000)) as db:
        db.execute("PRAGMA query_only=ON")
        db.set_progress_handler(lambda: time.monotonic() >= deadline, 1000)
        # Keep MATCH first even for small collections. Let FTS rank candidates,
        # then apply scope and literal checks before counting towards the limit.
        rows = db.execute(
            """
            SELECT d.collection, d.path, substr(d.title, 1, 180)
            FROM documents_fts
            CROSS JOIN documents AS d ON d.id = documents_fts.rowid
            JOIN store_collections AS s ON s.name = d.collection
            WHERE documents_fts MATCH :phrase AND rank MATCH 'bm25(1.5,4.0,1.0)'
              AND d.active = 1
              AND ((:collection IS NULL AND s.include_by_default = 1)
                   OR d.collection = :collection)
              AND (instr(documents_fts.filepath, :term) OR instr(d.title, :term)
                   OR instr(documents_fts.body, :term))
            ORDER BY rank
            LIMIT :n
        """,
            {
                "phrase": '"' + term.replace('"', '""') + '"',
                "term": term,
                "collection": collection,
                "n": limit,
            },
        )
        return [
            {"file": f"qmd://{name}/{path}", "title": title}
            for name, path, title in rows
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "term", help="case-sensitive phrase or identifier with complete tokens"
    )
    parser.add_argument("--index-path", type=Path, default=default_index())
    parser.add_argument(
        "-c",
        "--collection",
        help="restrict to this indexed collection, including opt-in ones",
    )
    parser.add_argument("-n", "--limit", type=int, default=5)
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=2000,
        help="SQLite query budget in milliseconds",
    )
    args = parser.parse_args()
    try:
        results = lookup(
            args.index_path, args.term, args.collection, args.limit, args.timeout_ms
        )
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"QMD exact lookup failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(results))
    if results:
        return 0
    print(
        "No literal hit. For semantic search run qmd query with the same index and collection.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
