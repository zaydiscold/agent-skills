# TOOL CALL WINS

Local macOS measurements on 2026-12-26. Each row compares elapsed medians for a defined operation. No production speedup is assumed.

| Operation | Baseline | Candidate | Ratio | Risk |
|---|---:|---:|---:|---|
| Wait for a fresh marker created after 50 ms | 2.012 s | 0.069 s | 29.3× | Low with a unique marker |
| Start a login shell | 532 ms | 31 ms | 17.1× | Medium |
| Run 15 independent XCTest methods | 19.720 s | 1.355 s | 14.6× | Medium |
| Retrieve five literal QMD paths | 261 ms | 66 ms | 3.9× | Low for known literals |
| Start a non-login shell | 51 ms | 14 ms | 3.8× | Medium |

## Reproduce

- **Readiness**. In each of seven alternating pairs start a producer that creates a new success file after 50 ms. Compare sleep 2 followed by test -f with wait_ready.py --timeout 2 --file on a separate run. Include interpreter startup. An operation taking two seconds leaves no comparable saving. The simulator path has fixture coverage only.
- **Shell**. Run shell_fast.py --trials 21 on a supported Mac. Compare fresh zsh -lc true and zsh -c true with their staged equivalents. Check fallback and normal tool selection. Load and shim count affect both measurements.
- **Swift**. Start with a warm package build. In three alternating pairs run the same 15 methods first individually and then as a batch, reversing order between pairs. Supply --jobs 4 on both sides and compare the full set of passed methods. Individual totals were 19.720, 19.435 and 19.936 seconds. Batches took 1.458, 1.355 and 1.297 seconds. This saves repeated process and build planning costs.
- **QMD**. On a disposable copy of the same index, compare qmd search with a quoted phrase and JSON output against qmd_exact.py, limiting both to five. Try swift-hot-reload, XcodeBuildMCP and simctl twice each. The same 30 paths appeared in the same order. Against qmd query with lex and reranking, three runs took 18.436, 11.214 and 10.198 seconds versus 0.153, 0.127 and 0.071 seconds. Only 7 of 15 paths overlapped. Substituting literal search for general reranking carries **high** relevance risk.
