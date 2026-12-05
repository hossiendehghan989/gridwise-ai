# WPuQ 2019 household-grouped refit study

This is a separate offline research result. It is **not** the benchmark or application running in the public [GridWise Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai). That Space is a static browser demo using a fixed UCI Appliances Energy Prediction snapshot from one home in Belgium; it does not train XGBoost or LightGBM and does not run this WPuQ experiment.

## Main result

Across 34 scoreable WPuQ homes, the pooled temporal models had lower equal-household mean absolute error (MAE) than the persistence baseline. The observed XGBoost–LightGBM difference was negligible and uncertain.

| Method | Equal-household mean MAE (W) | 95% household-bootstrap CI | Mean RMSE (W) | Mean bias (W) |
|---|---:|---:|---:|---:|
| XGBoost | 130.84 | 116.34–145.98 | 306.87 | -50.80 |
| LightGBM | 130.91 | 116.40–145.97 | 307.90 | -54.43 |
| Persistence | 143.46 | 127.74–159.79 | 333.80 | -0.05 |

The model MAE intervals describe variation across the 34 observed homes after averaging each home's score over the registered partitions and both fit seeds. Paired, multiplicity-adjusted contrasts are the more direct model comparisons:

| Reference → candidate | Mean MAE gain (W; positive favors candidate) | Simultaneous 95% Bonferroni CI |
|---|---:|---:|
| Persistence → XGBoost | 12.61 | 7.00–16.86 |
| Persistence → LightGBM | 12.54 | 7.46–16.60 |
| LightGBM → XGBoost | 0.07 | -0.75–0.76 |

![Paired household-cluster bootstrap MAE gains with simultaneous confidence intervals](assets/paired-mae-gains.png)

## What was evaluated

The study reused 20 repeated, five-fold household-grouped partitions (100 partitions total) and refit both tree models in every fold. The two fit seeds were 42 and 20261205. All methods used the same complete-case test timestamps. The 2019 WPuQ file contains a 37-home analysis panel; 34 homes had eligible test observations, and only four panel homes had PV.

Evaluation was rolling one-step-ahead: observed history from a held-out home—including earlier observations in its test period—could supply lag features. This is not a cold-start test and not multi-step forecasting without fresh observations. Hyperparameters were fixed; no test-fold tuning was performed.

## How to interpret it

- Both boosted models had negative average bias (underprediction on average); persistence was close to unbiased. The experiment did not calibrate that model bias.
- The two-seed comparison is a limited sensitivity check, not a sample from a defined population of random seeds. The 20 repeated partitions reuse the same finite homes and are not independent cohorts.
- The household-bootstrap intervals quantify variation among the 34 observed homes, conditional on this dataset, cutoff, partition design and finite refits. They do not establish generalization to other years, countries, homes, factories or grid assets.
- Four PV homes are too few for a reliable PV subgroup conclusion.
- Separate IDEAL, ENERTALK and REFIT analyses use their own protocols and should not be pooled with this result. StoreNet is not scored because timestamp, timezone and daylight-saving semantics were unresolved.

## Audit and reproduction

The detailed [results](outputs/v1/RESULTS.md), [registered protocol](PROTOCOL.md), [machine-readable outputs](outputs/v1/), [portable manifest](outputs/v1/manifest.json), [recorded independent study-audit checks](outputs/v1/verification.json), and [file checksums](outputs/v1/SHA256SUMS) are included. Original Persian source notes are preserved in [`source/`](source/). The outputs include the 4,080 household × partition × seed × method score rows and the exact fold assignments.

To reproduce the published aggregate metrics and household-bootstrap intervals from the released per-home summary (this **does not** refit the models):

```bash
python -m pip install -r research/wpuq-2019-seed-sensitivity/outputs/v1/requirements-reproduce.txt
python research/wpuq-2019-seed-sensitivity/outputs/v1/reproduce_summary.py
```

The 2019, 15-minute HDF5 source is the official [WPuQ v2.0 record on Zenodo](https://doi.org/10.5281/zenodo.5642902), licensed CC BY 4.0. The study used `2019_data_15min.hdf5` (459,112,136 bytes; SHA-256 `6d3a9f5ab6b829b2fe2692d9fc26c6c03b6480d9f5bbae4bc7eec30069f61271`). The raw file is not redistributed here. The data paper is [Schlemminger et al., *Scientific Data* (2022)](https://doi.org/10.1038/s41597-022-01156-1).

The manifest records the raw-data, prior-phase input, protocol and execution-source hashes and software versions. The documentation bundle enables an independent audit and rerun of the reported summary/statistics; it does **not** contain the full model-fitting source tree or all prior-phase input artifacts required for a fresh end-to-end refit. Do not describe the summary script as reproducing the model training.
