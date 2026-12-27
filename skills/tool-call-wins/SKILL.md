---
name: tool-call-wins
description: Audit slow T3 calls and reduce repeated waits, macOS shell startup, local QMD literal lookups and independent SwiftPM XCTest invocations.
---

# TOOL CALL WINS

Use Python 3.9 or newer. Run examples from this directory. The scripts use the standard library. They do not change T3 settings.

## Measure first

Run `python3 scripts/audit.py` against local T3 v2 history. Use `--db PATH` for a different database and `--until 2026-01-31T00:00:00Z` for a fixed cutoff. This reads the projection in a single read-only transaction and prints aggregates. A full scan can take minutes. Keep the database and results local.

- Compare `within_closed_runs.wall_h` with `closed_runs.wall_h`. Both count simultaneous work once across the machine. Compare `sum_of_per_run_tool_union_h` with `closed_runs.sum_h` to count each run separately. Neither measures human idle time.
- The script includes completed and failed items with both timestamps, removes recognized user questions and subagent envelopes from machine totals, and clips linked intervals to their closed run. Unlinked items still contribute to all-history totals. Provider timestamps can reflect batch delivery. Check shared read endings and the five-minute sensitivity figure.
- Group names come from a fixed list. Shell classification matches command starts, including common shell wrappers and a leading directory change. A whole compound command can run longer than its first part. Fixed probe time caps the requested sleep at the observed duration. The login estimate caps each call at a hypothetical 500 ms. Both are scenarios, never guaranteed savings.

## Replace blind sleeps

Prefer completion notifications when available. Otherwise wait for a concrete state that belongs to this operation. A mutable log may exist before its first write. Use a **unique per-run success marker** created atomically by the producer only on success. The file check accepts an already published marker.

```sh
python3 scripts/wait_ready.py --timeout 20 --file "$RUN_DIR/success"
python3 scripts/wait_ready.py --timeout 5 --probe /bin/test -S "$SOCKET"
python3 scripts/wait_ready.py --timeout 8 --udid "$SIMULATOR_UDID" --label 'Continue'
```

Put a repeatable read-only local probe last. It must exit 0 when ready, 1 when pending and another code on error. Do not retry a tap, job launch or other mutation. The helper returns 0 for success, 1 for timeout or 2 on error. For a simulator, prefer native wait_for_ui when available. AXe 2.2.0 can check an exact label or value intersecting the app frame after one action. Choose a label unique to the **next** screen. This does not prove the target is enabled or unobstructed. Keep deliberate timing tests, rate limits and required animation waits intact.

## Test shell startup

On Apple Silicon with the supported Homebrew and pyenv profile lines, run `python3 scripts/shell_fast.py --trials 15`. It runs the existing login scripts, including their normal side effects. Only use it with trusted profiles. It compares exported variables and tool paths before alternating fresh processes. An unfamiliar setup stops the comparison.

Use `--stage /absolute/new/private-directory` to keep candidate files outside any repository. They contain personal startup settings. Inspect both diffs before adopting them. The script never overwrites your profiles. The shortcuts only run in noninteractive shells with T3CODE_THREAD_ID set. Set T3_FULL_INIT=1 **before** starting zsh to bypass them. Use pyenv rehash after installing new commands. Recheck after changes to Homebrew, pyenv or shell startup files.

## Batch independent macOS XCTest methods

Use full method names from `swift test list` on a trusted local package.

```sh
python3 scripts/swift_batch.py --package-path "$PACKAGE" AppTests.Suite/testA AppTests.Suite/testB
```

One anchored filter keeps incremental build and test execution enabled. Each requested method must have exactly one observed pass. Skips, missing tests and unsupported output formats fail closed. Use separate invocations for isolation-sensitive tests, retries, differing configurations and other test frameworks.

## Look up an exact QMD identifier

Run `python3 scripts/qmd_exact.py -n 5 'KnownIdentifier'` for a case-sensitive whole-token phrase in a local QMD 2.9 index. The SQLite build needs FTS5. Use `--index-path PATH` or `-c COLLECTION` to narrow scope. Results contain local titles and paths. Keep them private. Exit 1 means a literal miss and 2 means an error. For concepts, paraphrases, partial tokens or uncertain results, use QMD's regular search with the intended collection and ranking. Literal lookup changes retrieval and can miss relevant documents.

## Verification

Run `python3 -B -m unittest discover -s tests` and see [benchmark notes](docs/benchmarks.md) for measurements and limits.
