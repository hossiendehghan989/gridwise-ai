# WPuQ 2019: repeated household-grouped refit sensitivity

This report covers an offline WPuQ study. It is separate from the public Hugging Face Space, which remains a static UCI demo for one Belgian home and does not run these models.

## Headline findings

Across 34 scoreable homes from a 37-home panel, XGBoost and LightGBM had nearly identical equal-household MAE. Both had lower MAE than persistence on average, but this study does not establish that one boosting library is better than the other.

| Method | Mean MAE (W) [95% household CI] | Mean RMSE (W) [95% household CI] | Mean bias (W) [95% household CI] |
|---|---:|---:|---:|
| XGBoost | 130.84 [116.34, 145.98] | 306.87 [275.96, 339.60] | -50.80 [-60.62, -41.68] |
| LightGBM | 130.91 [116.40, 145.97] | 307.90 [277.08, 340.45] | -54.43 [-63.95, -45.56] |
| Persistence | 143.46 [127.74, 159.79] | 333.80 [302.04, 367.47] | -0.05 [-0.10, -0.01] |

The boosted models underpredicted on average in this evaluation; persistence was close to unbiased. These results are conditional on the selected data, split design, fixed model settings and observed one-step history.

## Paired MAE comparisons

Gain is reference MAE minus candidate MAE, so positive values favor the candidate. The simultaneous intervals adjust for the three prespecified comparisons using Bonferroni correction.

| Reference → candidate | Mean gain (W) | Ordinary 95% CI (W) | Simultaneous Bonferroni 95% CI (W) | Homes: win/loss/tie |
|---|---:|---:|---:|---:|
| Persistence → XGBoost | 12.61 | 8.22–16.20 | 7.00–16.86 | 31/3/0 |
| Persistence → LightGBM | 12.54 | 8.56–15.93 | 7.46–16.60 | 32/2/0 |
| LightGBM → XGBoost | 0.07 | -0.58–0.64 | -0.75–0.76 | 16/18/0 |

The average difference between XGBoost and LightGBM is tiny and its simultaneous interval includes zero. The study supports neither library as a clear winner.

## Fit-seed sensitivity

The existing seed-42 results were matched to the prior hash-verified run; a full new fit was performed with seed 20261205 in every one of the 100 folds. Values below are equal-household means within each seed.

| Fit seed | Method | MAE (W) | RMSE (W) | Bias (W) |
|---:|---|---:|---:|---:|
| 42 | XGBoost | 130.82 | 306.78 | -50.71 |
| 42 | LightGBM | 130.96 | 307.96 | -54.50 |
| 42 | Persistence | 143.46 | 333.80 | -0.05 |
| 20261205 | XGBoost | 130.87 | 306.96 | -50.89 |
| 20261205 | LightGBM | 130.87 | 307.85 | -54.37 |
| 20261205 | Persistence | 143.46 | 333.80 | -0.05 |

Split-to-split results were directionally stable against persistence for both models (positive gain in 20/20 splits per seed). XGBoost versus LightGBM changed direction across splits: 12/20 positive for seed 42 and 11/20 for seed 20261205. These counts and spreads are descriptive; split/seed pairs are not treated as independent samples.

| Contrast | Seed | Mean gain over 20 splits (W) | SD across splits (W) | 5th–95th percentile (W) | Positive splits |
|---|---:|---:|---:|---:|---:|
| LightGBM → XGBoost | 42 | 0.14 | 0.28 | -0.20–0.50 | 12/20 |
| Persistence → LightGBM | 42 | 12.50 | 0.42 | 11.94–13.08 | 20/20 |
| Persistence → XGBoost | 42 | 12.64 | 0.24 | 12.22–12.96 | 20/20 |
| LightGBM → XGBoost | 20261205 | 0.00 | 0.26 | -0.33–0.34 | 11/20 |
| Persistence → LightGBM | 20261205 | 12.59 | 0.42 | 11.95–13.13 | 20/20 |
| Persistence → XGBoost | 20261205 | 12.59 | 0.22 | 12.24–12.91 | 20/20 |

Across the 40 descriptive split/seed pairs, XGBoost ranked first 23 times and LightGBM 17 times. These are not independent trials or a significance test.

## Protocol in brief

The prior 20 × 5 repeated household-grouped partition design was held fixed. For each fold, complete households were held out; models were fully refit using eligible rows strictly before the fixed `2019-10-20T00:00:00+00:00` UTC cutoff. Metrics used a shared complete-case timestamp mask. The analysis used the 37-household panel; 34 homes had valid test observations. Four homes had PV.

The protocol is rolling one-step-ahead. The observed lag history of a held-out home—including earlier measurements during its test block—remains available. The results do not evaluate cold-start deployment or forecasts that must run multiple steps without new observations. Hyperparameters were fixed and not tuned on test folds.

## What the intervals mean

For each home, scores were first averaged across 20 partitions and both fit-seed settings. The 95% intervals then use 50,000 paired household-cluster bootstrap resamples of the 34 homes. The three MAE contrasts also have simultaneous Bonferroni-adjusted intervals. These intervals describe variation among the observed homes conditional on the finite split/seed design; they do not represent uncertainty across years, countries, sites or all possible model seeds.

## Limits and related analyses

Only four homes had PV, so this report makes no reliable PV-subgroup claim. The two model seeds are a limited sensitivity check. Repeating partitions does not create new homes or independent years. Neither these results nor the separate protocol-specific IDEAL, ENERTALK or REFIT evaluations establish industrial performance, global generalization, realized savings or operational readiness. StoreNet is not scored because its timestamp/timezone/daylight-saving semantics were unresolved.

## Data and audit trail

The input is the official [WPuQ v2.0 dataset on Zenodo](https://doi.org/10.5281/zenodo.5642902), file `2019_data_15min.hdf5`, licensed CC BY 4.0. The recorded file size is 459,112,136 bytes and its SHA-256 is `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`. The dataset paper is [Schlemminger et al., *Scientific Data* 9, 56 (2022)](https://doi.org/10.1038/s41597-022-01156-1). The raw dataset is not included in this repository.

The original Persian source report is [`source/RESULTS_FA.md`](../../source/RESULTS_FA.md). Key machine-readable files include [`summary_metrics.csv`](summary_metrics.csv), [`household_cluster_bootstrap.csv`](household_cluster_bootstrap.csv), [`paired_mae_contrasts.csv`](paired_mae_contrasts.csv), [`per_home_all_seed_summary.csv`](per_home_all_seed_summary.csv), [`per_home_per_repeat_per_seed.csv`](per_home_per_repeat_per_seed.csv), [`fold_assignments.csv`](fold_assignments.csv), and [`manifest.json`](manifest.json). The manifest records input, prior-artifact, protocol, source-code and output fingerprints, and software versions.

The included [`reproduce_summary.py`](reproduce_summary.py) independently recomputes the released equal-household summaries and bootstrap intervals from the per-home aggregate table. It reproduces the reporting/statistical layer, **not** the model refits. A full fresh model rerun would also require the original fitting source tree and all prior-phase inputs; those are not bundled here.
