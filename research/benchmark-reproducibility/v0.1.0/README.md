# GridWise Benchmark Reproducibility Package

**Version:** 0.1.0-review  
**Status:** local review copy only — not approved, committed, uploaded, merged, or published.

This package turns the WPuQ 2019 household-held-out benchmark into a runnable, hash-checked reproduction path. It deliberately does **not** bundle raw household electricity records, per-household scores, prediction rows, or fold rosters. The WPuQ data file is fetched from its official Zenodo record and verified before use. Run-generated household-level outputs stay in the researcher’s local output directory.

## What can be reproduced from this package

| Evidence | Package status | What that means |
|---|---|---|
| WPuQ 2019 five-fold household-held-out benchmark | Runnable end to end | The source code, fixed protocol, dataset manifest, downloader, expected aggregate CSV, tests, and dependency pins are included. Download the source data separately. |
| Four household-clustered WPuQ contrasts | Runnable after the benchmark | The bootstrap script takes the core run’s local per-household metrics and fold-summary files, validates the paired design, writes aggregate results only, and checks the figures against the included aggregate reference. |
| 20×5 WPuQ two-seed sensitivity | Summary evidence only | The result is documented in the accompanying evidence summary, but its full run inputs and per-home outputs are not bundled. It reuses the same homes and partitions and only two fit seeds. |
| WPuQ→IDEAL frozen-model transfer | Summary evidence only | The documented run is prediction-only and distinct from the WPuQ refit sensitivity. Frozen checkpoints, raw inputs, row-level predictions, and run manifests are not bundled. |
| UCI one-home benchmark | Summary evidence only | A separate captured run manifest is unavailable in the reviewed materials, so this package does not claim a clean-commit reproduction for it. |
| StoreNet | Not scored | Scoring remains paused until timestamp/time-zone, daylight-saving, interval-boundary, and target-value semantics are authoritatively resolved. No StoreNet predictions or performance claims are included. |

Do not merge results across these protocols. The current public evaluation-evidence summary is available from the [GridWise Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai); it is a summary, not a substitute for this runnable WPuQ path.

## Dataset and attribution

The benchmark uses the official 2019 15-minute WPuQ HDF5 release (dataset v2.0), DOI [10.5281/zenodo.5642902](https://doi.org/10.5281/zenodo.5642902), under **CC BY 4.0**. The source paper is [Schlemminger et al., *Scientific Data* (2022)](https://doi.org/10.1038/s41597-022-01156-1); the authors’ processing repository is [ISFH/WPuQ](https://github.com/ISFH/WPuQ).

The input is not included in this package. The downloader obtains `2019_data_15min.hdf5` from Zenodo and refuses to save a file unless its published size (459,112,136 bytes), MD5 (`f8971419fa5138c9e69be58a79e2e5a8`), and SHA-256 (`6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`) all match. Give appropriate attribution if redistributing any dataset-derived material; do not redistribute the raw file as part of this package.

## Reproduce the primary benchmark

Tested with Python 3.12.3, NumPy 2.4.6, pandas 3.0.6, scikit-learn 1.9.1, and h5py 3.16.0. A virtual environment is recommended:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install -r requirements-wpuq.txt
python download_wpuq.py
python scripts/wpuq_household_heldout.py \
  --input data/wpuq/2019_data_15min.hdf5 \
  --output-dir results/core \
  --test-fraction 0.2 \
  --folds 5 \
  --seed 42 \
  --cutoff-utc 2019-10-20T00:00:00Z
```

The benchmark writes a summary CSV plus local per-household metrics, fold summaries, data-quality records, and a detailed run manifest. Those detailed files can contain household IDs and run-level information; keep them local unless separately reviewed and explicitly approved for a specific destination.

Compare the fresh aggregate summary with the included reference:

```bash
diff -u outputs/wpuq_2019_household_heldout_summary.csv \
  results/core/wpuq_2019_household_heldout_summary.csv
```

The committed comparison reference is aggregate only; it contains no individual household rows.

## Reproduce the four adjusted intervals

Use the *local* outputs from the run above. The script requires the original household-level metrics only as local input, but writes no household IDs to its aggregate output files.

```bash
python scripts/reproduce_household_bootstrap.py \
  --metrics results/core/wpuq_2019_household_heldout_metrics.csv \
  --folds results/core/wpuq_2019_household_heldout_folds.csv \
  --reference reference/wpuq_heldout_bootstrap_reference.csv \
  --output-dir results/bootstrap \
  --bootstrap-resamples 50000 \
  --seed 20261203
```

This review bundle also includes the verified aggregate result at `outputs/bootstrap/wpuq_heldout_bootstrap_contrasts.csv`; household-level input records are not included. The script verifies 34 paired homes per channel, shared test-row masks across methods, fixed scored fold counts of 8/8/7/6/5, one fold per household, and the same household-to-fold assignment for both channels. It uses paired whole-household resampling within the five fixed folds. The four contrasts are pooled model versus `persistence` and `previous_24h`, each for household and heat-pump load. Bonferroni-adjusted central 98.75% percentile intervals target 5% familywise error; bootstrap-percentile coverage remains approximate. These intervals are conditional on the five already-fitted fold models and fixed fold assignment—they do not include model-refit, fold-selection, site, or year uncertainty.

Positive differences (baseline MAE minus pooled-model MAE) favor the pooled model. The household-versus-persistence interval includes zero; it does not support a directional advantage in this analysis. Relative reductions are descriptive point estimates only, without confidence intervals.

## Protocol in brief

- Official 2019 WPuQ 15-minute data; 37 household panels in the selected file, two channels (household and heat pump), with 34 homes scoreable in each channel.
- Target is author-defined `P_TOT`, average active power in watts. The code preserves missing values and does not interpolate or upsample additional data.
- Five deterministic household-group folds, seed 42. The code selects ordinary `KFold` because PV-stratified five-fold splitting is unavailable at the observed class counts.
- Shared, predeclared UTC cutoff: `2019-10-20T00:00:00Z`. Each model fit uses only pre-cutoff rows from homes outside its held-out fold. Tests assert no train/test household overlap.
- Features: `lag_1_w`, `lag_4_w`, `lag_96_w`, `rolling_4_w`, `hour_sin`, `hour_cos`, `weekday_sin`, `weekday_cos`, and `month`; calendar features use `Europe/Berlin`.
- Model: `HistGradientBoostingRegressor` (`max_iter=100`, `learning_rate=0.08`, `max_leaf_nodes=15`, `l2_regularization=1.0`, `early_stopping=False`, `random_state=42`).
- Baselines: persistence (`lag_1_w`) and previous 24 hours (`lag_96_w`, 96 rows on a 15-minute UTC grid).
- Forecasting is rolling one-step ahead: observed history from each held-out home—including earlier observations in its test block—is used for lag features. This is **not** zero-history cold start or multi-step forecasting.
- MAE and RMSE are calculated per home then macro-averaged with equal home weights.

Full machine-readable settings and source hashes are in [`protocols/wpuq_2019_household_heldout.json`](protocols/wpuq_2019_household_heldout.json) and [`protocols/wpuq_heldout_cluster_bootstrap.json`](protocols/wpuq_heldout_cluster_bootstrap.json).

## Tests and package integrity

```bash
python -m pytest -q
python scripts/build_package_manifest.py
python scripts/validate_package.py
```

The package tests exercise splitting, leakage guards, and cutoff behavior on small synthetic **software-test fixtures** only; those fixtures are not used as benchmark evidence. `package-manifest.json` lists hashes for the substantive package files. `SHA256SUMS` covers all package files except itself.

The actual-run checks and their scope are recorded in [`reports/verification-record.md`](reports/verification-record.md) and [`reports/verification-record.fa.md`](reports/verification-record.fa.md).

## Publication boundary

This is a local review package. It does not modify the repository, PR #7, PR #6, the Hugging Face Space, or any deployment. The supplied context records the reviewed Space evidence page at revision `3dddb8969693c283e9306351b1f2207b72586974` and PR #7 as open with quality checks passed, a Node.js compatibility warning, and no human review yet. Neither state is approval to publish this package. Any future publication would require explicit approval of the exact files, destination, and version.
