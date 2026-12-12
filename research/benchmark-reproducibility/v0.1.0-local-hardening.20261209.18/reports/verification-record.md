# Verification record

**Package:** GridWise Benchmark Reproducibility Package, 0.1.0-local-hardening.20261209.18  
**Scope:** version-specific hardening verification history; current approval, commit, push, and deployment status is not encoded here.

**Record scope:** Earlier sections are historical evidence and do not certify `.10`, `.11`, `.12`, `.13`, `.14`, `.15`, `.16`, or `.17`; results for `.6` through `.9` remain confined to their own version-specific sections, and this file records each later candidate in its own version-specific section, including `.18` below.

## Baseline v0.1.0 checks recorded during the original review

- Package unit tests: **4 passed** (`python -m pytest -q`). These test fold determinism, held-out household leakage protection, and fixed-cutoff behavior on software-test fixtures.
- Static checks: **passed** (`ruff check --select E4,E7,E9,F,I,UP,RUF --ignore E501 scripts src tests`).
- Full WPuQ benchmark: rerun using the packaged benchmark code and the already available official WPuQ source file. The runner checked the published byte size and MD5; an independent SHA-256 calculation also matched the pinned digest. The six-row aggregate summary was byte-for-byte identical to the included expected CSV (`diff -u` returned success).
- Household bootstrap: 50,000 replicates, seed `20261203`; all four paired contrasts passed the package’s validation and matched the aggregate reference point estimates and adjusted interval limits with maximum absolute difference **4.78×10⁻¹¹ W**.
- Package scope: the temporary validation directory containing per-household scores, fold rosters, data-quality rows, and the run manifest was removed after verification. Only aggregate benchmark outputs and aggregate bootstrap results remain in the package.

These checks verify the implementation and package integrity for the bounded WPuQ path. They do not validate broader GridWise claims, independent-dataset performance, model-refit uncertainty, or publication readiness.

## Initial local hardening checkpoint (2026-12-07)

- Package tests: **13 passed** (`PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`): the four existing software checks plus nine allowlist, manifest-coverage, and symlink regression checks.
- Static checks: **passed** (`ruff check --select E4,E7,E9,F,I,UP,RUF --ignore E501 scripts src tests`).
- Package integrity: the manifest lists **27 content files**; the strict validator passed with **30 allowlisted files**, exact manifest coverage, and **29 SHA256SUMS entries**.
- Negative control: in a disposable copy of the validated candidate, an unlisted root-level CSV was rejected both as unapproved and as absent from the manifest; the reviewed candidate was not modified by that test.
- Scope audit: test fixtures now use generic labels (`home_a`, etc.), not WPuQ household labels. No raw observations, per-household scores/IDs, fold rosters, or prediction rows are included. Scientific code and aggregate benchmark/bootstrap results are unchanged from v0.1.0.
- These checks harden package contents only. They add no scientific validation or new performance evidence; the gaps above remain.


## First local-candidate verification (2026-12-09)

- **Tests:** 61 passed with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`. **Lint:** `ruff check --no-cache .` passed across the complete candidate.
- **Real-data structure gate:** read-only preflight passed against the locally available official WPuQ file: 37 households total (33 `NO_PV`, 4 `WITH_PV`), 37 `HOUSEHOLD` tables, 37 `HEATPUMP` tables, and 4 excluded auxiliary `MISC` tables. No household names or row values were printed.
- **Full benchmark:** ran the candidate runner with the declared 0.2 compatibility argument, five household folds, seed 42, and fixed cutoff `2019-10-20T00:00:00Z`. The six-row aggregate summary matched the bundled reference byte-for-byte.
- **Bootstrap:** 50,000 household-clustered resamples with seed `20261203`; all four contrasts passed the reference check, with maximum absolute difference **4.7791×10⁻¹¹ W**.
- **Privacy and package integrity:** household-level metrics, fold details, quality rows, and run manifests existed only in a temporary directory outside the package and were deleted after verification. Both benchmark and bootstrap CLIs reject sensitive input/output paths inside the package. A disposable copy with an added unapproved CSV was rejected by manifest preflight; the reviewed candidate was not modified. The final manifest contains **33 content files**; validation passed with **35/35** checksum entries and both independent candidate source-code pins verified.
- Scoring semantics and aggregate benchmark/bootstrap results remain unchanged from merged v0.1.0. The candidate adds release-boundary and input-integrity checks, not new scientific evidence. It remains local-only and unpublished.

## Fresh verification of local hardening candidate .2 (2026-12-09)

- **Tests and lint:** all **77 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. A regression test exposed a Markdown table scanner that skipped the last row; the scanner now checks every row, and the regression passes.
- **Metadata and integrity:** the manifest was rebuilt after preflight; explicit metadata refresh succeeded, followed by read-only validation. All **36/36** SHA-256 entries were verified. The strict allowlist contains no caches or unapproved files; the validator records source-code pins for the hardened input, benchmark, bootstrap, and package-validation helpers.
- **Real WPuQ structure and benchmark:** read-only structure validation passed (37 households, 37 `HOUSEHOLD` tables, 37 `HEATPUMP` tables, and four excluded `MISC` tables; 33 `NO_PV` and four `WITH_PV`). The five-fold run's six-row aggregate summary was byte-identical to the packaged reference.
- **Bootstrap:** 50,000 household-clustered resamples with seed `20261203`; all four contrasts passed the runner's reference validation. The internal maximum absolute difference was **4.7791104407×10⁻¹¹ W**; the serialized effect and interval-bound columns independently matched the aggregate reference exactly.
- **Privacy:** row-level metrics, folds, quality records, and run manifests were generated only in a mode-700 temporary directory outside the package. The directory was removed after comparison. The raw dataset remains outside the package.
- The code changes strengthen path handling, input validation, package integrity, and privacy scanning; they do not change benchmark scoring or add scientific evidence. IDEAL, UCI, and repeated-seed evidence remains summary-only; StoreNet remains unscored; WPuQ alone does not establish independent-dataset generalization. This candidate remains local-only and unpublished.


## Fresh verification of local hardening candidate .3 (2026-12-09)

- **Tests and lint:** all **109 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **Reference-tolerance regression:** an initial complete-reference check rejected a **2.9216×10⁻¹¹ percentage-point** difference in the descriptive relative-improvement field because it applied a metadata-level tolerance to a rounded percentage. The validator now uses unit-specific limits (**2×10⁻⁹ W** for watt-scale estimates/intervals, **2×10⁻⁹ percentage points** for the descriptive percentage, and **1×10⁻¹²** for counts/settings). Tests verify that tiny rounding drift passes and a difference above the percentage limit fails. This changes validation only, not benchmark scoring or bootstrap calculations.
- **Dataset identity and structure:** the local official WPuQ file passed published byte-size, MD5, and SHA-256 checks. Read-only structure validation passed for 37 households (33 `NO_PV`, 4 `WITH_PV`), 37 `HOUSEHOLD` tables, 37 `HEATPUMP` tables, and four excluded `MISC` tables.
- **Full benchmark:** the final candidate runner completed with the fixed cutoff, five household folds, and seed 42. Its six-row aggregate summary matched the packaged reference byte-for-byte.
- **Bootstrap:** 50,000 household-clustered resamples with seed `20261203`; all four contrasts passed the complete reference schema, value, count, interval, and settings checks with the unit-specific tolerances above.
- **Privacy and package boundary:** benchmark and bootstrap outputs were generated in a private `0700` temporary directory outside the package and removed after comparison. No raw data, household-level results, fold rosters, or prediction rows were added to the candidate.
- These checks verify this bounded WPuQ reproduction path and its local release safeguards, not broader model performance. IDEAL, UCI, and repeated-seed evidence remain summary-only; StoreNet remains unscored; WPuQ alone does not establish independent-dataset generalization. The candidate remains local-only and unpublished.


## Fresh verification of local hardening candidate .4 (2026-12-09)

- **Tests and lint:** all **119 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **New boundary controls:** regression tests confirm that the bootstrap accepts the bundled reference only at its exact allowlisted path, rejects other in-package references and symlink/hardlink references, and allows a private external single-link reference. Package inventory now detects hardlinks, including aliases outside the package tree; private inputs are rejected if their inode is also named inside the package. A separate regression confirms unrelated local hardlinks outside the package remain allowed.
- **TOCTOU closure:** bootstrap metrics, folds, and reference are hashed and parsed through the same pinned descriptors. The WPuQ runner hashes the source stream and uses one descriptor-backed h5py handle for structure validation and panel parsing; standalone path-based loader calls use the same no-follow policy. CSV and HDF5 regression tests replace a pathname after open and confirm the reader still consumes the original inode. Independent review found and prompted closure of the standalone-loader gap; concurrent in-place writes to an already-open inode remain outside this safeguard.
- **Dataset identity and structure:** the locally available official WPuQ file passed its published size, MD5, and SHA-256 checks. Read-only structure preflight passed for 37 households (33 `NO_PV`, 4 `WITH_PV`), 37 `HOUSEHOLD` tables, 37 `HEATPUMP` tables, and four excluded `MISC` tables.
- **Full benchmark:** the five-fold candidate run completed with the fixed UTC cutoff and seed 42. Its six-row aggregate summary was byte-for-byte identical to the bundled reference.
- **Bootstrap:** 50,000 household-clustered resamples with seed `20261203`; all four contrasts matched the complete aggregate reference. The maximum internal difference was **4.9992454620×10⁻¹¹ W**; the serialized aggregate contrast CSV was byte-for-byte identical to the bundled output.
- **Package integrity:** manifest preflight and rebuild succeeded with **34 content files**; the read-only validator verified **36/36** SHA-256 entries and both candidate source-pin maps.
- **Privacy and scope:** the full run wrote household-level metrics, fold details, quality rows, and manifests only to a private temporary directory outside the package; that directory was deleted after comparison. No raw data, household-level scores, fold rosters, or prediction rows were added. Scoring formulas, aggregate results, and scientific claims are unchanged; this candidate adds package/input-boundary safeguards only and remains local-only and unpublished.
- **Remaining evidence limits:** IDEAL, UCI, and repeated-seed evidence remain summary-only; StoreNet remains unscored; WPuQ alone does not establish independent-dataset generalization. The benchmark is rolling one-step with observed history, and bootstrap intervals remain conditional on fixed fitted folds.


## Fresh verification of local hardening candidate .5

**Date:** 2026-12-09

- **Input-policy fixes from the official file:** after size, MD5, and SHA-256 verification, direct structure checking exposed scalar HDF5 attributes (`shape=None`) and three narrowly scoped variable-length byte-string metadata keys: `measure_device`, `measure_range`, and `unit`. Scalar size accounting is fixed; only those scalar byte strings on groups are allowed, under the existing 1 MiB-per-attribute and 64 MiB-total limits. Other variable-length forms remain rejected. Dataset hard links are also counted once per unique object for attribute budgets. Adversarial tests cover scalar attributes, hard-link aliases, unapproved names, arrays, and over-budget strings.
- **Tests and lint:** all **163 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. All Python CLIs with shebangs retain mode `755`; source-code pins were recalculated after the final code edits.
- **Dataset identity and structure:** the official file is **459,112,136 bytes**, MD5 `f8971419fa5138c9e69be58a79e2e5a8`, SHA-256 `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`. Read-only structure validation passed: 37 households (33 `NO_PV`, 4 `WITH_PV`), 37 tables for each scored channel, and four excluded auxiliary tables.
- **Full benchmark:** five household-held-out folds, seed `42`, cutoff `2019-10-20T00:00:00Z`. The six-row aggregate summary is byte-identical to the bundled reference. The pooled model's macro mean MAE was **141.724 W** for household load (persistence **143.254 W**, previous-24h **251.805 W**) and **670.787 W** for heat-pump load (persistence **798.537 W**, previous-24h **801.022 W**).
- **Household-clustered bootstrap:** **50,000** resamples, seed `20261203`, 34 paired households per channel, resampled within the fixed five folds. All four aggregate contrasts passed validation and matched the bundled bootstrap CSV byte-for-byte; the runner reports `reference matched=true`, with maximum internal difference **4.9992454620×10⁻¹¹ W**. Positive differences favor the pooled model:

  | Channel | Baseline | Mean paired difference (W) | Ordinary 95% CI (W) | Bonferroni simultaneous 95% FWER CI (W) |
  |---|---|---:|---:|---:|
  | Household | Persistence | 1.529 | [−2.617, 5.142] | [−3.853, 5.960] |
  | Household | Previous 24 h | 110.081 | [94.333, 126.197] | [90.392, 130.472] |
  | Heat pump | Persistence | 127.750 | [71.729, 191.667] | [57.979, 210.648] |
  | Heat pump | Previous 24 h | 130.235 | [98.610, 163.338] | [90.459, 172.778] |

  The household-load contrast against persistence includes zero even in the simultaneous interval; the other three contrasts are positive under this conditional analysis. Intervals cover household-sampling uncertainty conditional on the fitted folds, not model-refit or fold-selection uncertainty.
- **Privacy and scope:** raw data stayed outside the package. Per-household metrics, fold details, quality rows, and manifests were generated only under private `0700` directories outside the package, used for validation, then removed. No household-level scores, fold rosters, prediction rows, or raw observations were added. Results and scoring semantics are unchanged; `.5` remains local-only and unpublished.
- **Package integrity:** the manifest lists **35 content files**; `SHA256SUMS` covers **37 files**. After the record was completed, metadata refresh and a separate read-only validation passed with all 37 checksums verified and both candidate source-pin maps current.
- **Evidence limits:** IDEAL, UCI, and repeated-seed evidence remain summary-only; StoreNet remains unscored. WPuQ alone does not establish independent-dataset generalization. The benchmark is rolling one-step with observed history, and the bootstrap is conditional on the fixed fitted folds.


## Fresh verification of local hardening candidate .6

**Date:** 2026-12-09  

**Record scope:** Earlier sections are historical evidence and do not certify `.6`; this section records verification specific to candidate `.6` only.

- **Verification status:** Real-data and package-integrity checks passed; the source package has a refreshed manifest and a separate passing read-only validation.

- **Tests and static analysis:** the final privacy-scanner change passed all **189 tests** (`PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`); root-level `ruff check --no-cache .` passed. New regressions cover ISO, numeric and string epoch positional rows, timestamp-plus-numeric records with unknown measurement names, generic site-ID aliases paired with numeric scores, fenced JSON in Markdown, and safe date/number prose.
- **Dataset identity and structure:** the local official WPuQ file is **459,112,136 bytes** with SHA-256 `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`. Read-only structural validation passed: 37 households (33 `NO_PV`, 4 `WITH_PV`), 37 `HOUSEHOLD` tables, 37 `HEATPUMP` tables, and four excluded `MISC` tables.
- **Five-fold benchmark:** seed `42`, fixed cutoff `2019-10-20T00:00:00Z`. The six-row aggregate CSV matched the packaged reference byte-for-byte. Macro mean MAE was **141.724 W** for household load (persistence **143.254 W**, previous-24h **251.805 W**) and **670.787 W** for heat-pump load (persistence **798.537 W**, previous-24h **801.022 W**).
- **Household-clustered bootstrap:** **50,000** resamples, seed `20261203`, 34 paired homes per channel, stratified within the fixed five folds. All four contrasts passed reference validation; the maximum internal difference was **4.9992454620×10⁻¹¹ W**, and the aggregate contrast CSV was byte-identical to the bundled output. The household-load contrast against persistence includes zero; the other three contrasts are positive under this conditional analysis. Intervals remain conditional on the fitted folds and do not quantify refit or fold-selection uncertainty.
- **Privacy and scope:** benchmark and bootstrap row-level outputs were created only under mode-`0700` directories outside the package, compared, and deleted; no raw data, per-household scores, fold rosters, or prediction rows were added. Linux and mounted procfs access to `/proc/self/fd` are now documented in both READMEs and both protocol files. Both protocol source-pin maps were recalculated and verified current (10 primary pins, 2 bootstrap pins).
- **Package integrity:** manifest preflight/build passed with **35 content files**; explicit metadata refresh passed, followed by a separate default read-only validation with **37/37** checksum entries verified. The exact allowlist, shareable-content scan, and both current source-pin maps passed (10 primary pins and 2 bootstrap pins).


## Fresh verification of local hardening candidate .7

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.7`; this section records verification specifically for candidate `.7` only.

- **Tests and static analysis:** all **193 tests** passed with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. New tests prove the downloader rejects a mismatched declared Content-Length before reading and stops an oversized stream without leaving a partial file; exercise complete benchmark publication from a structurally valid synthetic HDF5 input; and compare all four household-bootstrap contrasts against independently precomputed 10,000-draw golden intervals at fixed seed `271828`.
- **Real WPuQ reproduction:** the local official file remained **459,112,136 bytes**, SHA-256 `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`. The five-fold runner used seed `42` and cutoff `2019-10-20T00:00:00Z`; its aggregate summary matched the bundled reference byte-for-byte (835 bytes; SHA-256 `f1b709ee5fb29557bf8147553c3d702d5698fe84506cbbe3e0461687401cb00c`).
- **Household-cluster bootstrap:** 50,000 resamples, seed `20261203`; all four aggregate contrasts passed reference validation and the output matched the bundled CSV byte-for-byte (1,748 bytes; SHA-256 `d431d3cdfad81f8737d6d6b2b33742a3fc38f921b04d6b7bdeef5f0f220f4bce`). The intervals remain conditional on the already-fitted five-fold models and fixed fold assignment.
- **Independent-dataset evidence boundary:** the README now summarizes the completed REFIT, IDEAL, and ENERTALK frozen-model evaluations using aggregate home/row counts and family-wise comparison outcomes only. The table links the dataset sources and states each protocol's main limitation. No raw observations, model checkpoints, per-home scores, timestamp keys, fold rosters, predictions, or run manifests were copied into the package; those evaluations remain summary-only and cannot be reproduced from this bundle.
- **Privacy and cleanup:** benchmark and bootstrap row-level outputs were created in a private `0700` directory outside the package, used for exact aggregate comparisons, then deleted. The source dataset remained outside the package. No public repository, model hub, deployment, or `.6` archive was changed.
- **Package integrity:** manifest preflight/build and metadata refresh passed with **35 content files**; a separate default read-only validation passed with all **37/37** checksum entries, the exact allowlist/content scan, and both current source-pin maps (10 primary pins and 2 bootstrap pins). Candidate `.7` remains local-only, unapproved, and unpublished.


## Fresh verification of local hardening candidate .8

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.8`; this section records verification specifically for candidate `.8` only.

- **Tests and static analysis:** the full suite passed all **195 tests** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. The focused artifact-boundary test file passed **29 tests**.
- **Downloader transfer regressions:** a successful response with an exact declared `Content-Length` is accepted only after payload digest checks and publishes the verified synthetic file; a truncated body is rejected and its partial file is removed. These tests use synthetic bytes, not WPuQ data.
- **Package integrity:** manifest preflight/build and explicit metadata refresh passed with **35 content files**; a separate default read-only validation verified all **37/37** checksum entries, the allowlist/content scan, and both current source-pin maps (10 primary pins and 2 bootstrap pins).
- **Real-data evidence boundary:** the benchmark and 50,000-resample bootstrap were not rerun for `.8`. Their aggregate byte-for-byte matches recorded for `.7` apply to the unchanged benchmark/bootstrap implementation; this is not a new `.8` real-data run. Candidate `.8` only adds downloader boundary tests and updates its versioned records; no real-data or row-level outputs were added.
- **Clean ZIP extraction:** after finalizing this verification record and refreshing package metadata, the `.8` ZIP was created and extracted with `unzip` into a clean directory. The extracted package passed the read-only validator with **37/37** checksum entries, all **195 tests**, and Ruff; all **38 files** were present (35 content files plus 3 generated metadata/checksum files).
- Candidate `.8` remains local-only, unapproved, and unpublished; no public repository, model hub, or deployment was changed.


## Fresh verification of local hardening candidate .9

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.9`; this section records verification specifically for candidate `.9` only.

- **Tests and static analysis:** the full suite passed all **200 tests** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. The focused artifact-boundary file passed **34 test cases**.
- **Additional downloader regressions:** three malformed `Content-Length` variants are rejected before any body read and leave no partial file; a simulated stream read error propagates while closing the response and cleaning the partial file; and a competing destination created immediately before the hard-link publish remains unchanged while the temporary download is removed.
- **Package integrity:** manifest preflight/build and explicit metadata refresh passed with **35 content files**; separate default read-only validation verified **37/37** checksum entries, the exact allowlist/content scan, and both current source-pin maps (10 primary pins and 2 bootstrap pins).
- **Clean ZIP extraction:** after finalizing this verification record and refreshing metadata, the `.9` ZIP was extracted with `unzip` into a clean directory. The extracted package passed read-only validation with **37/37** checksums, all **200 tests**, and Ruff; all **38 files** were present (35 content files plus 3 generated metadata/checksum files), and shebang CLI modes were preserved.
- **Scope and disposition:** these are test-only additions. Downloader, benchmark, bootstrap, scoring behavior, aggregate references, and real-data outputs are unchanged from `.8`; the WPuQ benchmark/bootstrap were not rerun for `.9`. No raw or row-level outputs were added. Candidate `.9` remains local-only, unapproved, and unpublished; no public repository, model hub, or deployment was changed.


## Fresh verification of local hardening candidate .10

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.10`; this section records verification specifically for candidate `.10` only.

- **Tests and static analysis:** the full suite passed all **209 tests** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. The focused runner and package-validator tests passed **85 tests**.
- **Manifest privacy:** the runner now records a fixed public source label and output basenames instead of input/output paths. Git metadata is reduced to an explicit allowlist (availability, commit/tree IDs, and dirty status); working-tree path lists are not emitted. Synthetic integration and unit regressions check temporary-root and fake-untracked-path non-disclosure, basename-only outputs, and rejection of a non-mapping Git provenance value.
- **Selected evidence registry:** a strict aggregate-only schema records four selected evidence streams (IDEAL, UCI, repeated 20×5 WPuQ, and the StoreNet source audit). The UCI run manifest is known to exist outside this package but records a dirty working tree; it is not a clean-commit reproduction. The registry does not bundle local paths, raw data, full run manifests, household-level results, fold rosters, or prediction rows. Its validator rejects local absolute, UNC, home-relative, and common relative paths in any nested string value. StoreNet remains unscored.
- **Real-data boundary:** no fresh WPuQ benchmark or bootstrap was run for `.10`. This candidate hardens manifest privacy and adds selected provenance metadata and regression tests; it does not add new WPuQ performance evidence. No raw or row-level outputs were added. Candidate `.10` remains local-only, unapproved, and unpublished; no public repository, model hub, or deployment was changed.
- **Package integrity:** manifest preflight/build passed with **36 content files**. Explicit metadata refresh and separate read-only validation both passed with **38/38** checksum entries, the exact allowlist/content scan, and the 10 primary plus 2 bootstrap source-pin maps.
- **Clean ZIP extraction:** after finalizing this verification record and refreshing metadata, the `.10` ZIP was extracted into a clean directory. The extracted package passed read-only validation with **38/38** checksums, all **209 tests**, and Ruff; all **39 files** were present (36 content files plus 3 generated metadata/checksum files), and executable CLI modes were preserved.


## Fresh verification of local hardening candidate .11

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.11`; this section records verification specifically for candidate `.11` only.

- **Tests and lint:** all **216 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; the focused validator plus structure suites passed **116 tests**; `ruff check --no-cache .` passed. Regression coverage includes nested and privacy-hiding duplicate keys, fenced Markdown JSON, duplicate manifest/protocol keys, and a dataset manifest that conflicts on the expected household count.
- **Independent adversarial audit:** a read-only review found that the standalone HDF5 structure CLI still used last-key-wins parsing for the WPuQ dataset manifest. The check now uses shared `src/strict_json.py`, as do the package validator and manifest builder; the conflicting household-count fixture is rejected. The only direct `json.loads` remaining in package Python code is inside this shared decoder. This closes a structural-integrity ambiguity; it adds no performance evidence.
- **Package integrity:** manifest preflight/build passed with **37 content files**; explicit metadata refresh and separate read-only validation both passed with **39/39** checksum entries, the exact allowlist/content scan, and **20** primary-plus-bootstrap source-hash entries verified. The new shared decoder is included in the exact allowlist and primary source-pin set.
- **Pin audit:** builder preflight exposed a malformed 61-character primary-candidate SHA-256 entry for `src/wpuq_dataset.py`; it was corrected to the file’s actual 64-character digest, and every primary and bootstrap candidate source pin now matches its file.
- **Clean ZIP extraction:** the final `.11` archive was extracted into an empty directory; read-only validation passed with **39/39** checksums, all **216 tests** passed, Ruff passed, and all **40 files** (37 content files plus three generated metadata/checksum files) matched the candidate by SHA-256 and file mode. Executable CLI modes were preserved.
- No fresh benchmark or bootstrap was run. No raw observations, per-household scores, fold rosters, or prediction-level rows were added. The candidate remains local-only, unapproved, and unpublished.


## Fresh verification of local hardening candidate .12

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.12`; this section records verification specifically for candidate `.12` only.

- **Tests and static analysis:** all **272 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; the focused comparator suite passed **26 tests**; `ruff check --no-cache .` passed. Comparator regressions cover protocol, baseline, evaluation, split and cutoff mismatches; CSV SHA-256 integrity; exact timestamp bounds and masks; PV/fold consistency; private-path non-disclosure; and deterministic household-cluster bootstrap behavior.
- **Fresh WPuQ hour-encoding sensitivity:** the hardened comparator rechecked the private official-WPuQ runs and verified **68 household-channel groups** and **451,650 exact test timestamps**. Its aggregate CSV has SHA-256 `cfb35b1643b54bb8b118b4704d688d0705c7b8e70a5a072bafdbc07bf89474a5`; `validation.json` has SHA-256 `f4d08828f3edc4c6c30742f4b64343db54542feb2e69ba1362b1e1c0cbd7a5bf`. Both are byte-identical to the earlier private comparator reference. No row-level artifacts are included in the package.
- **Interpretation:** household MAE was **141.724154 W** for `hour_only` and **141.556434 W** for `quarter_hour` (hour-minus-quarter difference **+0.167719 W**, simultaneous Bonferroni 95% CI **[+0.021559, +0.347096]**; quarter-hour preferred by **21/34** homes). Heat-pump MAE was **670.786815 W** and **673.770921 W**, respectively (difference **−2.984106 W**, CI **[−5.045353, −1.300838]**; quarter-hour preferred by **8/34** homes). Effects are small and oppose each other by channel; `hour_only` remains the primary/default. Intervals condition on five fitted models and fixed folds, and exclude refit and fold-selection uncertainty.
- **REFIT integrity audit only:** the local source archive SHA-256 (`f294fe673532220dc527b5e7d7a25e99568bd24acf9fb5be0a0def14af64b2cf`), frozen-model manifest (`e28cbd680f8e4b6998727fc209712ef49271e2d8ffc3391fdc8bc87ff7fbf423`), evaluator (`e0f2618c8cc6532db96ccddb886a1bd173c16d98d3185a744953a7e83a2e59bf`), and binning/preprocessing script (`3dcfd55dc9845247f2ca2c26d9ebefda8abaa4fe31205a65f3c2a9293d453782`) match their recorded values; all six frozen-model artifact sizes and SHA-256 values match the frozen manifest. This is an integrity check, not a new REFIT evaluation: the earlier passing gate remains prior-run evidence. The archive digest is only confirmed against the mirror-published digest; the institutional portal supplies no official checksum, so official byte identity is not established. The dataset README’s stated 2013–2014 period conflicts with extracted timestamps in 2014–2015, and Berlin calendar features were used; these caveats remain.
- **IDEAL and other boundaries:** IDEAL was not rerun. Its current source-access manifest hash (`92de39fbef5ab61f20e5229aaefa9384249f6a5f6b012a0651e177a134df0ea4`) still differs from the pre-score lock hash (`46756fceb6fdc6ee1ca19f752e57b5b04b288498a27183a8e5220a80968d5757`), and the original archive/locked manifest needed to resolve this discrepancy is unavailable. StoreNet remains unscored; no new evidence is claimed for UCI or repeated-seed WPuQ. No fresh primary WPuQ benchmark or primary bootstrap was run for `.12`.
- **Package integrity and clean ZIP extraction:** the manifest contains **39 content files**; a separate default read-only validator verified **41/41** checksum entries, the strict allowlist/content scans, and all **21** source pins (19 primary plus two bootstrap). The final ZIP was extracted into a clean directory; the extracted package passed read-only validation, all **272 tests**, and Ruff. All **42 files** (39 content files and three generated metadata/checksum files) matched the candidate by SHA-256 and file mode; executable shebang CLIs retained mode `755`.


## Fresh verification of local hardening candidate .13

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.13`; this section records verification specifically for candidate `.13` only.
- **Tests and static analysis:** all **280 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed across the candidate.
- **Timestamp integrity:** `validate_wpuq_panel()` now rejects timestamps without an explicit UTC offset and normalizes offset-aware inputs to UTC before checking the 15-minute grid and duplicate keys. Regression tests cover naive rejection, `+01:00` normalization, and the existing grid/missing-data behavior. This changes input validation, not forecasting or scoring.
- **Claim boundaries and provenance:** the six-claim JSON ledger pins exact statuses, permitted wording, limitations, and evidence references. The validator resolves each reference to a canonical allowlisted package file or exactly one selected-registry record; adversarial tests reject missing files and missing registry rows, in addition to wording drift, omissions, extra/private payload keys, and candidate-version drift. The linked REFIT note preserves the unresolved institutional-record/README/extracted-date discrepancy and distinguishes a mirror digest from an official checksum.
- **Scientific scope:** the fixed five-fold primary WPuQ benchmark was rerun on the official local dataset after the timestamp change; structure validation passed, and the six-row aggregate matched the packaged reference byte-for-byte. Run-level files were held in a private temporary directory outside the package and removed. This is a compatibility check, not a new performance claim; the bootstrap and independent-dataset evaluation were not rerun, so `.12` remains the latest bootstrap evidence. No raw data, per-home scores, fold rosters, or prediction-level rows were added; the candidate remains local-only and unpublished.

- **Package integrity and modes:** the rebuilt manifest contains **41 content files**; separate read-only validation passed with **43/43** checksum entries and both candidate source-pin maps. The package tree contains 44 regular files; all five shebang Python scripts are mode `0755`, and all other files are non-executable. The preserved `.12` archive still has SHA-256 `7631b39919ab49dbe69192a8e3330dc724aedf93891febf1386b21eae4e52c19`.
- **Independent review and remaining limits:** a read-only audit found no actionable defect in timestamp handling, reference resolution, source pins, or privacy boundaries, and no further source-only change with material value was identified within this candidate's scope. REFIT's date/checksum discrepancy remains unresolved, the IDEAL source-manifest discrepancy remains recorded, StoreNet remains unscored, and no new bootstrap or independent-dataset evaluation was performed; further evidence improvement requires new evaluation data or authoritative provenance.

## Fresh verification of local hardening candidate .14

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.14`; this section records candidate `.14` only.
- **Source reconciliation:** REFIT remains unresolved: the institutional record, official raw README, and local Part2 date range disagree. The 698,108,465-byte local archive has SHA-256 `f294fe673532220dc527b5e7d7a25e99568bd24acf9fb5be0a0def14af64b2cf`, matching a secondary mirror but not an institutional checksum. The IDEAL note pins the DataShare metadata snapshot reviewed in the 2026-12-09 reassessment, including coverage dates and the `household_sensors.zip` bitstream ID; its size and repository MD5 are not a locally verified full-archive digest. It distinguishes the 32 pre-score-locked member files whose sizes and SHA-256 values match from the still-unproven identity of the full archive and complete manifest.
- **Claim boundaries:** the ledger adds an IDEAL source-identity boundary and pins permitted wording and limitations for both REFIT and IDEAL. The package validator requires the reconciliation note and resolves the ledger's evidence references; regression tests exercise rejection of missing evidence and full-archive overclaims.
- **Scientific scope:** no REFIT or IDEAL scoring was run, no new independent-dataset evidence is claimed, and the WPuQ aggregate, bootstrap outputs, validation record, run manifest, and reference outputs are byte-identical to candidate `.13`. The bootstrap protocol retains `.12` in `local_candidate.version` as the label for its unchanged bootstrap source-pin baseline; this is distinct from package version `.14` and does not indicate a new bootstrap run. No raw data or row-level outputs were added. The candidate remains local-only and unpublished.
- **Tests and static analysis:** all **283 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **Package metadata:** the manifest contains **42 content files** and the read-only validator passed with **44/44** checksum entries, no failures, the strict allowlist, and the primary candidate source pins.
- **Clean archive extraction:** the final candidate ZIP was unpacked into an empty directory; read-only validation passed with 44/44 checksums, Ruff passed, all 283 tests passed, and all 45 extracted files matched the candidate tree byte-for-byte by SHA-256 and file mode.


## Fresh verification of local hardening candidate .15

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.15`; this section records candidate `.15` only.

- **Independent-source gate decision:** The ten-source screening report is pinned at SHA-256 `f8094408cbb7ba1aa97ed3a93daca294beae1bb1309fb2a20491634f33748e48`. The machine ledger records nine pre-score gates per source; the standalone validator passes and reports zero eligible datasets and `scoring_allowed=false`. No source is approved for scoring.
- **Scientific boundary and baseline preservation:** No benchmark, model fit, independent-dataset score, calibration, or bootstrap was run for `.15`. The aggregate WPuQ metric, all bootstrap outputs/reference, and bootstrap protocol are byte-identical to `.14` across seven protected files. The primary protocol differs only in candidate version and source-code pins. The immutable `.14` archive still hashes to `df112b0d9ba31672298046e815ac32777378d1010fa544cf1c2654557e669e23`. No raw observations, predictions, per-household metrics, or new model artifacts are included.
- **Tests and static analysis:** all **302 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **Package integrity:** the manifest contains **46 content files**. Refresh and separate read-only validation passed with **48/48** checksum entries, **22** source-hash entries, strict allowlist, content scan, and the independent-dataset gate scan; no validation failures were recorded.
- **Clean ZIP extraction:** the `.15` archive was extracted into a fresh directory. The extracted package passed read-only package validation (48/48 checksums), the independent-dataset gate validator (10 screened; zero eligible; scoring blocked), all **302 tests**, and Ruff. All **49 regular files** matched the candidate tree by SHA-256 and file mode; the seven protected benchmark/bootstrap files also remained byte-identical to the clean `.14` extraction.


## Fresh verification of local hardening candidate .16

**Date:** 2026-12-09  
**Record scope:** Earlier sections are historical evidence and do not certify `.16`; this section records the local `.16` traceability candidate only.

- **External-source gate decision:** The exact supplied external review is preserved and hash-pinned. Its addendum covers ECD-UY, HEAPO, and OPSD; the standalone validator confirms thirteen cumulative screens, zero eligible sources, and `scoring_allowed=false`. ECD-UY and HEAPO retain unresolved pre-score requirements; OPSD retains known cadence, target, and gap-fill mismatches. The original ten-source `.15` ledger remains historical and unchanged.
- **Scientific boundary and baseline preservation:** No source dataset was downloaded, no external scoring or model run was performed, and no benchmark, bootstrap, or performance metric was changed for `.16`. The WPuQ aggregate summary, all bootstrap outputs and references, and the bootstrap protocol are byte-identical to the `.15` archive across seven protected files. The `.15` archive's independently recomputed SHA-256 is `65610aeb6f232336c6c60c7b709c68ae75ad67ac23b5a4e019563b7909e49431`. No raw data, predictions, or new performance metrics are bundled.
- **Tests and static analysis:** all **323 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed. The historical ten-source gate validator and the new three-source addendum validator both passed; each reports zero eligible datasets and scoring blocked.
- **Package integrity:** the manifest contains **50 content files**. Metadata refresh and separate read-only validation passed with **52/52** checksum entries, **23** source-hash entries, both independent-source gate scans, the strict allowlist, and the content scan; no failures were recorded.
- **Clean ZIP extraction:** the `.16` archive was extracted into an empty directory. The extracted package passed read-only validation (52/52 checksums), both source-gate validators (13 cumulative screens; zero eligible), all **323 tests**, and Ruff. All **53 regular files** matched the candidate tree by SHA-256 and file mode.


## Fresh verification of local hardening candidate .17

**Date:** 2026-12-12  
**Record scope:** Earlier sections remain historical; this section records candidate `.17` only.

- **Timestamp reader:** Numeric Unix timestamps now distinguish seconds, milliseconds, microseconds, and nanoseconds. A four-unit regression confirms that equivalent instants decode identically, including the microsecond range that was previously misread as nanoseconds.
- **Run-source integrity:** The runner hashes its declared runtime source set before loading the dataset, records those initial hashes in the run manifest, and rechecks the set immediately before staged output publication. A synthetic mutation regression confirms that a changed source aborts publication and leaves no final output directory. The code set now includes the HDF5 structure validator and local artifact-policy helper.
- **Fresh WPuQ reproduction:** The official locally available WPuQ file passed the fixed five-fold, seed-42, `2019-10-20T00:00:00Z` run with 34 scored homes per channel. The aggregate summary was byte-identical to the bundled reference. The 50,000-resample household-cluster bootstrap (seed `20261203`) passed reference validation; its aggregate contrast CSV was byte-identical, with maximum internal reference difference **4.9992454620×10⁻¹¹ W**.
- **Tests and static analysis:** all **328 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **Independent-source boundary:** both pre-score gate validators passed with thirteen sources screened, zero eligible, and scoring blocked. No independent-dataset scoring, new model, or independent performance metric was produced.
- **Protected artifacts and privacy:** all seven protected benchmark/bootstrap artifacts remain byte-identical to their pre-edit hashes. The source data stayed outside the package; household-level outputs were generated in a private temporary directory outside the package, used for exact aggregate comparison, and removed. No row-level artifacts were added.
- **Package integrity:** manifest preflight/build passed with **50 content files**. Explicit metadata refresh and a separate default read-only validation both passed with **52/52 checksum entries**; the exact package allowlist, aggregate/privacy scans, claim ledger, and current source-pin checks passed.
- **Clean ZIP extraction:** the `.17` archive was extracted into an empty directory. The extracted package passed read-only validation (**52/52 checksums**), all **328 tests**, Ruff, and both independent-source gate validators (13 screened, zero eligible, scoring blocked). All **53 regular files** matched the candidate by SHA-256 and file mode.


## Fresh verification of local hardening candidate .18

**Date:** 2026-12-12  
**Record scope:** This section records candidate `.18` only; prior candidate sections remain historical.

- **Status wording and change boundary:** `.18` removes current release-state claims from package status fields and reframes review-state tables as supplied context. It changes no benchmark runner, scoring method, scientific result, dataset, or privacy boundary. The validator's version/scope expectations and matching regression fixture were updated solely to enforce the revised package metadata.
- **Real WPuQ reproduction:** The official local input SHA-256 was `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`; HDF5 structure validation passed for 37 homes (33 `NO_PV`, 4 `WITH_PV`), 37 household and 37 heat-pump tables, and four excluded `MISC` tables. The fixed five-fold, seed-42, `2019-10-20T00:00:00Z`, `hour_only` run scored 34 homes per channel; its aggregate summary was byte-identical to the packaged reference.
- **Household-cluster bootstrap:** The 50,000-resample run with seed `20261203` passed reference validation (four contrasts; maximum internal difference `4.99924546204511e-11 W`), and the aggregate contrast CSV was byte-identical to the packaged result. All household-level outputs were held in a private temporary directory outside the package and removed after comparison.
- **Tests and static analysis:** All **328 tests passed** with `PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q`; `ruff check --no-cache .` passed.
- **Independent-source gates:** The ten-source screening validator and three-source review addendum passed; thirteen cumulative sources remain screened, zero are eligible, and `scoring_allowed=false`. No independent-dataset scoring or new performance metric was produced.
- **Protected artifacts and package integrity:** The seven protected benchmark/bootstrap files match the `.17` archive byte-for-byte. Manifest build passed with **50 content files**; metadata refresh and a separate read-only validation each passed with **52/52 checksum entries** and no failures.

- **Clean ZIP extraction:** The `.18` archive was extracted into a new empty directory. The extracted copy passed read-only validation (**52/52 checksums**), all **328 tests**, Ruff, and both source-gate validators (13 cumulative sources, zero eligible, scoring blocked). All **53 regular files** matched the candidate tree by SHA-256 and file mode.
