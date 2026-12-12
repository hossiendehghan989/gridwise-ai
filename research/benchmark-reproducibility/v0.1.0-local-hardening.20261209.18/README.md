# GridWise Benchmark Reproducibility Package

**Version:** 0.1.0-local-hardening.20261209.18  
**Status:** hardening package derived from merged v0.1.0; approval and publication status are external to this archive.

This package turns the WPuQ 2019 household-held-out benchmark into a runnable, hash-checked reproduction path. It deliberately does **not** bundle raw household electricity records, per-household scores, prediction rows, or fold rosters. The downloader stores WPuQ data beside (not inside) this package, verifies it before use, and the benchmark and bootstrap runners reject household-level inputs or output directories inside the package root.

## What can be reproduced from this package

| Evidence | Package status | What that means |
|---|---|---|
| WPuQ 2019 five-fold household-held-out benchmark | Runnable end to end | The source code, fixed protocol, dataset manifest, downloader, expected aggregate CSV, tests, and dependency pins are included. Download the source data separately. |
| Four household-clustered WPuQ contrasts | Runnable after the benchmark | The bootstrap script takes the core run’s local per-household metrics and fold-summary files, validates the paired design, writes aggregate results only, and checks the figures against the included aggregate reference. |
| 20×5 WPuQ two-seed sensitivity | Summary evidence only | The result is documented in the accompanying evidence summary, but its full run inputs and per-home outputs are not bundled. It reuses the same homes and partitions and only two fit seeds. |
| WPuQ hour-encoding sensitivity | Optional, aggregate-only analysis | The bundled comparator checks paired `hour_only` and `quarter_hour` runs; it verifies identical folds, per-home test metadata, and exact timestamp masks, then reports household-clustered uncertainty. The primary/default remains `hour_only`. |
| WPuQ→IDEAL frozen-model transfer; REFIT and ENERTALK | Summary evidence only (aggregate summaries; see below) | These completed prediction-only evaluations are summarized below. Frozen checkpoints, raw inputs, per-home outcomes, row-level predictions, and run manifests are not bundled. |
| UCI one-building benchmark | Summary evidence only | A captured run manifest exists outside this package, but records a dirty working tree; this package does not claim a clean-commit reproduction for it. |
| StoreNet | Not scored | Scoring remains paused until timestamp/time-zone, daylight-saving, interval-boundary, and target-value semantics are authoritatively resolved. No StoreNet predictions or performance claims are included. |

Do not merge results across these protocols. An existing public evaluation-evidence summary is available from the [GridWise Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai); it is separate from this versioned package and is a summary, not a substitute for this runnable WPuQ path.

The [selected external-evidence provenance registry](reports/external-evidence-registry.json) records hashes and aggregate design counts for IDEAL, UCI, the repeated 20×5 WPuQ sensitivity, and the StoreNet source-only audit. The [claim-boundary ledger](reports/claim-boundary-ledger.json) pins the reviewed wording and limits; its validator resolves each reference to an allowlisted package artifact or an exact registry record. The [REFIT source reconciliation note](reports/refit-source-reconciliation.md) and [IDEAL source reconciliation note](reports/ideal-source-reconciliation.md) document the unresolved REFIT date/checksum evidence and the boundary between IDEAL's official archive metadata and verified selected members. These are traceability aids, not a reproduction bundle: they do not include raw inputs, detailed manifests, row-level outputs, or per-household results.

## Independent-dataset screening gates (no scoring approved)

Candidate `.18` carries forward the historical [.15 screening report](reports/independent-dataset-screening-2026-12-09.md), [ten-source gate ledger](reports/independent-dataset-pre-score-gates.json), and the `.16` [external-source audit](reports/external-candidate-review-2026-12-09.md) with its [three-source addendum](reports/external-candidate-review-gates-2026-12-09.json). The cumulative screen covers thirteen sources; zero are eligible and independent-dataset scoring remains blocked. This candidate adds two software-integrity fixes without changing the benchmark estimand: numeric Unix timestamps are decoded across seconds, milliseconds, microseconds, and nanoseconds, and the runner pins its declared runtime source hashes before loading data and rechecks them before staged outputs are published. A detected source change aborts publication. Regression tests exercise both cases. No raw external data, new models, predictions, independent metrics, or bootstrap artifacts are added; the seven protected benchmark/bootstrap artifacts remain unchanged.

## Independent-dataset transfer summaries (not reproducible from this package)

Three separate evaluations applied six frozen WPuQ-trained models to external datasets without fitting, tuning, calibration, or adaptation on the destination data. All used rolling one-step predictions with each home's observed history; none is a cold-start test. The table reports how many model-versus-baseline contrasts had Bonferroni family-wise 95% intervals wholly favoring the model. These are distinct protocols and must not be pooled.

| Dataset and source | Homes / identical scored rows | Versus persistence | Versus previous 24 h | Main caveat |
|---|---:|---|---|---|
| [REFIT](https://doi.org/10.15129/31da3ece-f902-4e95-a093-e0a9536983c4) | 20 / 204,896 | 0 of 6 intervals excluded zero | 6 of 6 favored the frozen model | UK data used Berlin calendar features; irregular readings were binned. The [official record](https://pureportal.strath.ac.uk/en/datasets/refit-electrical-load-measurements/) lists Oct 2013–Jun 2015, while its raw README says 2013–2014; extracted Part2 timestamps span 2014-06-27 to 2015-07-10, so coverage remains unreconciled. The archive hash matches a mirror digest; the institutional portal publishes no checksum. See the [source reconciliation note](reports/refit-source-reconciliation.md). |
| [IDEAL](https://doi.org/10.7488/ds/2836) | 32 / 254,132 | 6 of 6 favored the frozen model | 6 of 6 favored the frozen model | The official DataShare API records the 15,863,138,394-byte archive and MD5 `11e484d8eca21697c163721cf625c53e`, but the full archive was not locally hash-verified. All 32 pre-score-locked member files match their recorded sizes and SHA-256 values; this does not establish full archive or manifest identity. The 32 labelled channels are one regional sample, not a UK-population estimate. See the [IDEAL source reconciliation note](reports/ideal-source-reconciliation.md). |
| [ENERTALK](https://doi.org/10.6084/m9.figshare.c.4502780.v1) | 22 / 116,387 | 4 of 6 favored the frozen model; 2 intervals included zero | 6 of 6 favored the frozen model | The Korean observations are from 2016–2017, before the 2019 training cutoff; this is not prospective validation. See also the [dataset paper](https://doi.org/10.1038/s41597-019-0212-5). |

All three summaries are conditional evidence from one dataset per evaluation, not broad population or deployment guarantees. Full run manifests, frozen model files, raw data, per-home scores, fold rosters, timestamps, and prediction-level artifacts remain outside this package. Treat these results as context only: they cannot be reproduced from the files in this bundle, and differences in target construction, missingness, time zone, geography, and sampling limit direct comparisons.

## Dataset and attribution

The benchmark uses the official 2019 15-minute WPuQ HDF5 release (dataset v2.0), DOI [10.5281/zenodo.5642902](https://doi.org/10.5281/zenodo.5642902), under **CC BY 4.0**. The source paper is [Schlemminger et al., *Scientific Data* (2022)](https://doi.org/10.1038/s41597-022-01156-1); the authors’ processing repository is [ISFH/WPuQ](https://github.com/ISFH/WPuQ).

The input is not included in this package. The downloader obtains `2019_data_15min.hdf5` from Zenodo and refuses to save a file unless its published size (459,112,136 bytes), MD5 (`f8971419fa5138c9e69be58a79e2e5a8`), and SHA-256 (`6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`) all match. Give appropriate attribution if redistributing any dataset-derived material; do not redistribute the raw file as part of this package.

## Reproduce the primary benchmark

This is a runnable source bundle, not an installable wheel; run its scripts from this directory. It declares Python `>=3.12,<3.13` in `pyproject.toml`, and the validator enforces that tested runtime line. The file-policy operations require Linux with `O_DIRECTORY`, `O_NOFOLLOW`, directory-descriptor support, `renameat2(RENAME_NOREPLACE)`, and a mounted procfs exposing `/proc/self/fd`; the HDF5 reader reopens the pinned snapshot there with a read-only descriptor. Unsupported platforms or missing procfs support fail closed rather than falling back to weaker path handling. The captured run used Python 3.12.3, NumPy 2.4.6, pandas 3.0.6, scikit-learn 1.9.1, and h5py 3.16.0. A virtual environment is recommended:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
export PYTHONDONTWRITEBYTECODE=1
umask 077
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
CORE_OUT="../gridwise-local-results/core-${RUN_ID}"
BOOTSTRAP_OUT="../gridwise-local-results/bootstrap-${RUN_ID}"
python -m pip install -r requirements.lock
python -m pip install -r requirements-wpuq.txt
python -B download_wpuq.py
python -B scripts/validate_wpuq_structure.py \
  --input ../gridwise-local-data/wpuq/2019_data_15min.hdf5
python -B scripts/wpuq_household_heldout.py \
  --input ../gridwise-local-data/wpuq/2019_data_15min.hdf5 \
  --output-dir "$CORE_OUT" \
  --test-fraction 0.2 \
  --folds 5 \
  --seed 42 \
  --cutoff-utc 2019-10-20T00:00:00Z \
  --hour-encoding hour_only
```

Each invocation needs a fresh output path that does not already exist; the benchmark refuses to overwrite a prior run and publishes the completed private staging directory atomically. The output directory is created with owner-only `0700` permissions. Keep it outside the package, private, and local. The benchmark copies the input into an anonymous snapshot capped at the published file size, checks source metadata before and after copying, records the snapshot's SHA-256 and size, and verifies the official size, MD5, and SHA-256 before parsing. HDF5 structure checks and panel loading use that same detached snapshot. The HDF5 guard rejects soft/external links, virtual or externally stored datasets, excessive hierarchy depth/object counts, and datasets over the documented decoded-size budgets. The direct path-based loader uses the same guard; the structure-only CLI does not replace the benchmark's official digest check. The `--test-fraction` argument is retained for compatibility but must be exactly `0.2`: this protocol uses a fixed UTC cutoff, not a fraction-based split. The run writes a summary CSV plus per-household metrics, fold summaries, data-quality records, and a detailed manifest. Those detailed files can contain household IDs and run-level information.

Compare the fresh aggregate summary with the included reference:

```bash
diff -u outputs/wpuq_2019_household_heldout_summary.csv \
  "$CORE_OUT/wpuq_2019_household_heldout_summary.csv"
```

The committed comparison reference is aggregate only; it contains no individual household rows.

## Reproduce the four adjusted intervals

Use the *local* outputs from the run above. The household-level metrics and fold-summary inputs, as well as the bootstrap output directory, must be outside the package root. Each CSV/reference snapshot is capped at 1 MiB before copying or parsing; a bounded CSV pre-scan enforces the expected schema and row count, at most 64 columns, and at most 4,096 characters per field before pandas is called. The bootstrap output directory must also be new and not already exist; the script stages it privately with `0700` permissions and publishes it atomically without overwriting prior results. Each detached snapshot records its byte size and SHA-256; parsing uses a read-only stream proxy to the same snapshot, so later pathname replacement or writes to the original inode cannot change the bytes consumed. These CLI commands use `-B` and `PYTHONDONTWRITEBYTECODE=1` so imports do not leave `__pycache__` in the package.

```bash
python -B scripts/reproduce_household_bootstrap.py \
  --metrics "$CORE_OUT/wpuq_2019_household_heldout_metrics.csv" \
  --folds "$CORE_OUT/wpuq_2019_household_heldout_folds.csv" \
  --reference reference/wpuq_heldout_bootstrap_reference.csv \
  --output-dir "$BOOTSTRAP_OUT" \
  --bootstrap-resamples 50000 \
  --seed 20261203
```

This review bundle also includes the verified aggregate result at `outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv`; household-level input records are not included. The script verifies 34 paired homes per channel, shared test-row masks across methods, fixed scored fold counts of 8/8/7/6/5, one fold per household, and the same household-to-fold assignment for both channels. It validates the complete aggregate reference schema and every recorded estimate, interval, count, and setting, using `2e-9 W` for watt-scale values, `2e-9` percentage points for the descriptive relative-improvement field, and `1e-12` for metadata and counts. It uses paired whole-household resampling within the five fixed folds. The four contrasts are pooled model versus `persistence` and `previous_24h`, each for household and heat-pump load. Bonferroni-adjusted central 98.75% percentile intervals target 5% familywise error; bootstrap-percentile coverage remains approximate. These intervals are conditional on the five already-fitted fold models and fixed fold assignment—they do not include model-refit, fold-selection, site, or year uncertainty.

Positive differences (baseline MAE minus pooled-model MAE) favor the pooled model. The household-versus-persistence interval includes zero; it does not support a directional advantage in this analysis. Relative reductions are descriptive point estimates only, without confidence intervals.

## Optional hour-encoding sensitivity

The primary protocol remains `hour_only`: Berlin local calendar features use the integer hour, as in the original bundled aggregate reference. The optional `quarter_hour` sensitivity changes only that feature to local hour plus minute divided by 60; it does not replace or redefine the primary result. Both runs use the same official input, cutoff, five folds, seed, models, and scored timestamps. The paired check verified identical fold and quality tables, per-household test metadata, and exact timestamp masks across **68 household-channel groups and 451,650 test timestamps**.

The 50,000-resample bootstrap resamples whole households within their fixed held-out folds. The simultaneous intervals use Bonferroni correction across the two channels. Positive differences below mean higher MAE for `hour_only` (so they favor `quarter_hour`); negative differences favor `hour_only`.

| Channel | Homes | `hour_only` MAE (W) | `quarter_hour` MAE (W) | Difference: hour − quarter (W) | Simultaneous 95% FWER interval (W) | Quarter-hour wins / 34 |
|---|---:|---:|---:|---:|---:|---:|
| Household | 34 | 141.724 | 141.556 | +0.168 | [+0.022, +0.347] | 21 |
| Heat pump | 34 | 670.787 | 673.771 | −2.984 | [−5.045, −1.301] | 8 |

The differences are small in practical scale and point in opposite directions across channels. Keep `hour_only` as the primary/default setting; treat `quarter_hour` as an explicitly optional sensitivity, not as a new winner or a basis for a broad performance claim. These intervals quantify household-sampling uncertainty conditional on the five fitted fold models and fixed fold assignment; they exclude model-refit and fold-selection uncertainty.

To reproduce this comparison, first create the ordinary private `CORE_OUT` run above, then create a second private run and compare them. Keep every output directory outside the package and private; the comparator writes only an aggregate CSV, aggregate validation metadata, and a path-free run manifest.

```bash
SENSITIVITY_OUT="../gridwise-local-results/quarter-hour-${RUN_ID}"
SENSITIVITY_COMPARE_OUT="../gridwise-local-results/hour-encoding-compare-${RUN_ID}"
python -B scripts/wpuq_household_heldout.py \
  --input ../gridwise-local-data/wpuq/2019_data_15min.hdf5 \
  --output-dir "$SENSITIVITY_OUT" \
  --test-fraction 0.2 --folds 5 --seed 42 \
  --cutoff-utc 2019-10-20T00:00:00Z --hour-encoding quarter_hour
python -B scripts/compare_wpuq_hour_encodings.py \
  --hour-only-dir "$CORE_OUT" \
  --quarter-hour-dir "$SENSITIVITY_OUT" \
  --input ../gridwise-local-data/wpuq/2019_data_15min.hdf5 \
  --output-dir "$SENSITIVITY_COMPARE_OUT" \
  --bootstrap-resamples 50000 --seed 20261209
```

## Protocol in brief

- Official 2019 WPuQ 15-minute data; 37 household panels in the selected file, two channels (household and heat pump), with 34 homes scoreable in each channel.
- Target is author-defined `P_TOT`, average active power in watts. The code preserves missing values and does not interpolate or upsample additional data.
- Five deterministic household-group folds, seed 42. The code selects ordinary `KFold` because PV-stratified five-fold splitting is unavailable at the observed class counts.
- Shared, predeclared UTC cutoff: `2019-10-20T00:00:00Z`. Each model fit uses only pre-cutoff rows from homes outside its held-out fold. Tests assert no train/test household overlap. Panel timestamps must include an explicit UTC offset; timezone-naive values are rejected rather than silently localized as UTC.
- Features: `lag_1_w`, `lag_4_w`, `lag_96_w`, `rolling_4_w`, `hour_sin`, `hour_cos`, `weekday_sin`, `weekday_cos`, and `month`; calendar features use `Europe/Berlin`.
- Model: `HistGradientBoostingRegressor` (`max_iter=100`, `learning_rate=0.08`, `max_leaf_nodes=15`, `l2_regularization=1.0`, `early_stopping=False`, `random_state=42`).
- Baselines: persistence (`lag_1_w`) and previous 24 hours (`lag_96_w`, 96 rows on a 15-minute UTC grid).
- Forecasting is rolling one-step ahead: observed history from each held-out home—including earlier observations in its test block—is used for lag features. This is **not** zero-history cold start or multi-step forecasting.
- MAE and RMSE are calculated per home then macro-averaged with equal home weights.

Full machine-readable settings and source hashes are in [`protocols/wpuq_2019_household_heldout.json`](protocols/wpuq_2019_household_heldout.json) and [`protocols/wpuq_heldout_cluster_bootstrap.json`](protocols/wpuq_heldout_cluster_bootstrap.json).

## Tests and package integrity

```bash
PYTHONDONTWRITEBYTECODE=1 python -m pytest -p no:cacheprovider -q
ruff check --no-cache .
python -B scripts/validate_independent_dataset_gates.py
python scripts/build_package_manifest.py
python scripts/validate_package.py --refresh-metadata
python scripts/validate_package.py
```

When verifying an extracted ZIP, run these commands from the extracted package root—the directory containing `pyproject.toml`—not from its parent extraction directory. Ruff uses the declared Python 3.12 target from that project file; running it from the parent can select fallback settings and produce misleading import-order findings.

The tests use small synthetic **software-test fixtures** only; they do not include real WPuQ household measurements or constitute benchmark evidence. The manifest builder and validator share the exact file allowlist, content checks, source-hash gates, and independent-dataset pre-score gate audit. Default validation is read-only; only `--refresh-metadata` explicitly rewrites `package-validation.json` and `SHA256SUMS` after preflight. The validator checks approved aggregate CSV schemas and row counts, finite non-negative MAE/RMSE, household-count consistency, bootstrap interval ordering, and README/protocol version-and-status consistency; uses one strict decoder for every package JSON read, including privacy scans, metadata validation, manifest generation, and dataset-structure checks; it scans aggregate text for household-like IDs and row-level records, enforces the Python range, verifies both candidate source-code pins, and requires `SHA256SUMS` to cover every regular package file except itself exactly once. The manifest builder takes its version and status from the primary protocol. These hashes are internal consistency checks: because source pins and the code/protocol they describe share one trust boundary, coordinated edits to both can make them agree. Compare an independently trusted archive digest or signature before relying on a release.

The local hardening candidate also rejects missing/unknown WPuQ categories, malformed household keys, and channel tables before benchmarking; rejects infinite power values while preserving missing observations; enforces the protocol's 34 scored homes per channel; keeps raw data and sensitive outputs outside the package root; rejects symlink inputs and hardlink aliases into the package (while permitting unrelated local hardlinks outside it); permits the bundled bootstrap reference only at its exact allowlisted path and otherwise accepts only a private external single-link regular file; and rejects both symlinks and hardlinks during package inventory. HDF5 inputs reject soft/external links, virtual/external storage, repeated group or dataset hard-link targets (including group-link cycles), and link names above 1 KiB each or 16 MiB in total. The remaining limits are a 1 GiB file, 100,000 named links, 64 hierarchy levels, 128 MiB per decoded dataset, and 2 GiB total decoded datasets. Attribute budgets are 128 per object and 50,000 total, with 1 KiB names, 1 MiB per attribute, and 64 MiB total descriptor bytes; variable-length attributes are rejected except for scalar byte strings named `measure_device`, `measure_range`, or `unit` on groups. These allowlisted values stay opaque—their payloads are never dereferenced, and only fixed-size HDF5 descriptors count toward the attribute budgets. Bootstrap CSV inputs are each limited to 1 MiB and are shape-checked before pandas parsing. Validation and manifest hashing operate on private snapshots copied through directory descriptors with no-follow opens; source metadata is checked around copies, and the validator compares the package tree again after validation to detect concurrent replacement or content changes. Package snapshots are capped at 256 entries, 16 directory levels, 16 MiB per file, and 64 MiB total. Private output is staged before atomic no-overwrite publication. The runner rejects every `test_fraction` except `0.2` and validates the complete bootstrap reference schema and values before resampling. These are integrity and release-boundary safeguards, not new scientific evidence. The package has no archive-extraction command; unpack archives only into a new, empty directory using a trusted extractor.

The guarded HDF5 stream API accepts only marked detached snapshots from `snapshot_regular_input`, not arbitrary `BytesIO` or mutable file streams. Each snapshot carries a pinned SHA-256 and byte size through a read-only proxy; when an expected digest is supplied, it must match before HDF5 parsing. The HDF5 guard rejects groups and datasets reachable through more than one in-file hard link, which also rejects cycles. Link names are limited to 1 KiB each and 16 MiB total.

The actual-run checks and their scope are recorded in [`reports/verification-record.md`](reports/verification-record.md) and [`reports/verification-record.fa.md`](reports/verification-record.fa.md).

## Publication boundary

This package derives from v0.1.0, which was squash-merged via PR #8 into `main` at `research/benchmark-reproducibility/v0.1.0/`. It adds executable input, path, package-content, HDF5-link/resource, checksum guards, and an optional aggregate-only hour-encoding comparator; the scoring formula and bundled primary benchmark/bootstrap outputs remain unchanged. The separately documented sensitivity has small, opposing channel effects and does not replace the `hour_only` primary protocol. Captured-run source hashes remain recorded separately from hashes of guarded release-candidate code. Current approval, commit, push, and deployment status is deliberately not encoded in this archive.
