# Verification record

**Package:** GridWise Benchmark Reproducibility Package, 0.1.0-review  
**Scope:** local package verification only; no publishing or repository changes.

## Checks completed

- Package unit tests: **4 passed** (`python -m pytest -q`). These test fold determinism, held-out household leakage protection, and fixed-cutoff behavior on software-test fixtures.
- Static checks: **passed** (`ruff check --select E4,E7,E9,F,I,UP,RUF --ignore E501 scripts src tests`).
- Full WPuQ benchmark: rerun using the packaged benchmark code and the already available official WPuQ source file. The runner checked the published byte size and MD5; an independent SHA-256 calculation also matched the pinned digest. The six-row aggregate summary was byte-for-byte identical to the included expected CSV (`diff -u` returned success).
- Household bootstrap: 50,000 replicates, seed `20261203`; all four paired contrasts passed the package’s validation and matched the aggregate reference point estimates and adjusted interval limits with maximum absolute difference **4.78×10⁻¹¹ W**.
- Package scope: the temporary validation directory containing per-household scores, fold rosters, data-quality rows, and the run manifest was removed after verification. Only aggregate benchmark outputs and aggregate bootstrap results remain in the package.

These checks verify the implementation and package integrity for the bounded WPuQ path. They do not validate broader GridWise claims, independent-dataset performance, model-refit uncertainty, or publication readiness.
