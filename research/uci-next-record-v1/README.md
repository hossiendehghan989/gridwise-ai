# Mission 03 — UCI next-record study (v1)

This is a new, local-only research path created to resolve the UCI row-alignment mismatch without changing the GridWise application, the historical UCI report/metrics, or any remote project. The prediction target is the **next recorded `Appliances` value**: `y[t+1]` from measurements and target history observed through row `t`, plus calendar fields for the scheduled target timestamp. The measured weather and `lights` inputs all come from row `t`; no measured covariate from row `t+1` is used. The target remains Wh per 10-minute dataset record.

The 24-row model lag is retained as a feature measured from origin `t` (`y[t-24]`), distinct from the 144-row previous-day baseline (`y[target_row-144]`). The latest known target `y[t]` is also a causal lag-1 input for predicting `y[t+1]`. The result is a next-record research experiment, not a fully authenticated operational forecast: the official UCI record does not specify the naive timestamp timezone, interval boundary, or sensor availability latency. This file must be read with `../DATA_SEMANTICS_AUDIT.md`.

## Reproduction

Use the captured Python 3.12.3 environment with NumPy 2.4.6, pandas 3.0.6, scikit-learn 1.9.1, XGBoost 3.4.1 and LightGBM 4.7.0, or an environment with compatible versions. Obtain the official CSV from the [UCI dataset page](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction); the runner refuses any file whose byte size or SHA-256 differs from the pinned local manifest.

From this directory, run:

```bash
python -m pytest -q tests
python run_experiment.py \
  --input /path/to/energydata_complete.csv \
  --output outputs/v1
```

The output path must not already exist. Outputs contain aggregate metrics, a row-level one-home prediction file, sensitivity summaries, interval predictions, scheduling simulation records, and a hash manifest. They remain local and are not a public-release bundle.

## Evidence boundaries

- The final 20% is a chronological test interval from the same one-home 2016 dataset already used by GridWise. It is retrospective, not a fresh project-level holdout.
- Model-family comparisons are fixed-config, not hyperparameter-selected on the final test. Seed, training-window, feature-ablation, train-row availability and tail-clipping results are sensitivities; none is used to select a winner.
- One-day moving-block intervals are time-series uncertainty for a single home; they cannot establish household-generalization uncertainty. Seven-day block intervals are included only as a coarse stress sensitivity with very few effective blocks.
- The source contains no missing values in required target/covariate fields, so real missingness behavior cannot be inferred. Row-thinning is a training-sample-size sensitivity, not a substitute for a missing-meter experiment.
- Chronological conformal expansion is evaluated empirically. Serial dependence breaks the usual exchangeability premise, so neither marginal nor conditional future coverage is guaranteed.
- Scheduling uses a controlled flexible-load scenario and artificial price/carbon index vectors. All methods receive identical vectors and constraints. Results are simulated outcomes on the UCI `Appliances` channel, not whole-home bill savings or measured emissions reductions.


## Candidate review addendum

This study is now included in the existing GridWise review candidate. The historical same-row metrics and Mission 04 audit snapshot remain unchanged. The primary GridWise HistGradientBoosting configuration scored MAE **41.63 Wh** on 3,942 next-record test targets; persistence scored **26.53 Wh**. The paired difference `persistence MAE − model MAE` is **−15.10 Wh**, with a one-day moving-block 95% interval of **[−19.54, −11.23] Wh**. Negative values favor persistence. The interval is temporal uncertainty for this one home, not household-clustered uncertainty or a prediction interval.

The captured summary and manifest use the property name `official_csv_sha256`. Interpret that value only as the SHA-256 of the local CSV bytes used by this run: it matches the local project copy (11,979,363 bytes), but the UCI record does not provide an independently verified checksum here. This digest does not establish institutional provenance.

The copied outputs in `outputs/v1/` were checked against their recorded sizes and hashes, and all 3,942 prediction rows were checked against `Appliances[t+1]` and the ten-minute origin/target grid. The resulting local receipt is `audit-receipts/artifact-consistency-audit-local-20261213.json`. This is an artifact-consistency check, not independent-dataset validation. For a fresh run, use a new output path such as `outputs/v2`.
