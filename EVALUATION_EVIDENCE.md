# GridWise AI: Evaluation Evidence and Claim Boundaries

> **Evidence summary for the local review candidate.** This page reports completed analyses; it does not execute a model fit. The UCI next-record code, run manifest, per-row predictions, outputs, and artifact receipts are included under `research/uci-next-record-v1/`. The source CSV itself is not included.

## Release status

This document belongs to a local review candidate. Its paired Hugging Face Space candidate uses the schema-3 next-record bundle and retains the old same-row JSON separately; the currently published Space remains unchanged until approval. The demo is static and does not train models or run the separate WPuQ and IDEAL evaluations below.

## Evidence at a glance

| Evidence | What is available | Appropriate interpretation |
|---|---|---|
| UCI Appliances Energy Prediction | Two explicitly separated records: the preserved historical same-row metric snapshot, plus a fixed next-record run with a local manifest, row-level predictions, ten fixed configurations, and a one-day moving-block paired interval. | The new study aligns `y[t+1]` to features through origin row `t`, but is still one-home temporal evidence on the same UCI dataset. Timestamp semantics and real sensor latency are unresolved; this is not independent-dataset validation. Legacy same-row scores remain retrospective estimates. |
| WPuQ 2019 within-home | Summary metrics from a completed chronological evaluation; per-home outputs and run-level files are not included in this public summary. | Completed evaluation on known homes. It is **not** an unseen-home or cold-start test. |
| WPuQ 2019 household-held-out | A clean-source five-fold rerun and a separate paired, fold-stratified household bootstrap with Bonferroni-adjusted intervals for four primary contrasts; run-level files are not included here. | The intervals are conditional on the five already-fit fold models and fixed fold assignment. This is one German dataset/year, with observed history available for held-out homes; it is not a zero-history cold-start or independent-dataset validation. |
| Separate IDEAL transfer evidence | Six WPuQ-frozen models were evaluated prediction-only on 32 explicitly labelled IDEAL mains channels in homes around Edinburgh, using 254,132 common home–timestamp rows; see the section below for metrics and limits. The dataset is described by the [University of Edinburgh](https://datashare.ed.ac.uk/handle/10283/3647). | All six beat both baselines under Bonferroni-adjusted paired household-bootstrap intervals. This is one-way Germany-to-UK transfer to one target dataset, not broad population or deployment proof, and not validation of the separate two-seed WPuQ refit sensitivity. |
| StoreNet (Ireland) | **Unscored — evaluation paused before model scoring; no predictions, metrics, or performance claims.** | Timestamp clock/timezone, DST, interval boundary, and target power-value/aggregation semantics remain unresolved. See the [public StoreNet data paper](https://doi.org/10.1038/s41597-024-03454-2); no local pause-review files are included here. |

## UCI: next-record one-home temporal holdout

The [UCI Appliances Energy Prediction dataset](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction) contains 19,735 ten-minute readings from one Belgian home. After causal lag construction, the study has 19,710 effective origins: 15,768 training rows and a final chronological test of 3,942 next-record targets (`Appliances[t+1]`). Measured weather, sensors, lights, and target history come from origin row `t`; target-calendar features refer to the scheduled next record. No measured covariate from row `t+1` is used. The target is Wh per ten-minute dataset record; naive source timestamps make timezone and interval-boundary meaning unresolved.

| Fixed configuration | MAE (Wh) | RMSE (Wh) | Bias (Wh) | R² |
|---|---:|---:|---:|---:|
| GridWise HistGradientBoosting | 41.63 | 67.74 | +22.46 | 0.439 |
| Persistence (`y[t]`) | 26.53 | 66.23 | −0.04 | 0.464 |
| Full-feature Ridge | 26.23 | 60.96 | −2.38 | 0.546 |
| Calendar-only Ridge | 47.66 | 84.81 | +2.57 | 0.121 |
| Random Forest | 63.78 | 96.85 | +49.89 | −0.146 |
| Extra Trees | 38.47 | 67.23 | +19.78 | 0.448 |
| XGBoost | 26.23 | 60.05 | +0.73 | 0.560 |
| LightGBM | 23.84 | 60.77 | −5.36 | 0.549 |
| Previous-day baseline | 53.38 | 111.69 | −0.91 | −0.524 |
| Rolling-mean baseline | 34.12 | 75.13 | +0.04 | 0.311 |

The primary predeclared comparison is fixed GridWise HistGradientBoosting versus persistence: `persistence MAE − model MAE = −15.10 Wh`, with a **one-day moving-block 95% interval [−19.54, −11.23] Wh** from 20,000 resamples of 144-record blocks. Negative values favor persistence. The interval captures temporal resampling variation for one home only; it is neither household-clustered uncertainty nor a prediction interval. Ten configurations are descriptive diagnostics, not a winner-selection procedure.

The test uses the same one-home dataset already used by the project, so it is not independent-dataset validation. Real sensor publication latency and forecast-vintage availability are unverified. The local CSV fingerprint is `2820bf712ad0275cb18b85a05250926100d8e65ebb9f4d2d016ca91ea152a25d` for 11,979,363 bytes; it establishes local byte identity only, not an institutionally published UCI checksum. The [study package](research/uci-next-record-v1/README.md) contains code, protocol, manifest, metrics, prediction rows, and artifact-consistency receipts.

## UCI: preserved historical same-row regression snapshot

The [UCI Appliances Energy Prediction dataset](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction) contains 19,735 ten-minute readings from one residential building in Belgium. After 24 warm-up rows are dropped for lag features, 19,711 rows remain: 15,768 for training and 3,943 later observations for one shared chronological holdout. The target is Wh per ten-minute interval. The public project [README](https://github.com/hossiendehghan989/gridwise-ai/blob/main/README.md) and [research report](https://github.com/hossiendehghan989/gridwise-ai/blob/main/RESEARCH_REPORT.md) describe the benchmark. Run-specific data manifests and QA files are not included here.

**Interpretation.** The legacy feature builder pairs each target with features from the same timestamp, including contemporaneous measured weather and indoor sensors whose availability at an operational issue time is unknown. The chronological split holds out later timestamps, but does not make this a next-record forecast. The historical metrics below are retained unchanged as same-record evidence; they are not a verified forecast result.

| Method | MAE (Wh) | RMSE (Wh) | R² | MAPE |
|---|---:|---:|---:|---:|
| Naive: previous reading | 26.5 | 66.2 | 0.465 | 21.9% |
| Gradient Boosting | 29.2 | **62.0** | **0.530** | 26.8% |
| Naive: rolling mean | 34.1 | 75.1 | 0.311 | 28.9% |
| Extra Trees | 39.4 | 67.7 | 0.441 | 40.9% |
| Naive: same time previous day | 53.4 | 111.7 | -0.524 | 51.0% |
| Random Forest | 63.1 | 96.1 | -0.126 | 69.8% |

All six methods use the same chronological target holdout, but their information sets differ: learned models use same-row measured covariates while baselines use target history. This is not a controlled deployment-time forecast comparison. The “same time previous day” baseline uses 144 rows at ten-minute cadence; the separate `appliances_lag_24_periods` model feature is only 24 rows, or four hours. These details are described in the public [research report](https://github.com/hossiendehghan989/gridwise-ai/blob/main/RESEARCH_REPORT.md).

**Legacy provenance boundary.** The historical same-row snapshot was generated at `2026-12-03T02:51:45Z` and does not record its Git commit or tree; this summary therefore does not claim clean-commit release reproduction for those old metrics. Its provenance limits are separate from the new next-record study's run manifest and artifact receipts.

## WPuQ 2019: within-home temporal evaluation

The separate [WPuQ v2.0 dataset](https://zenodo.org/records/5642902) and its [Scientific Data paper](https://doi.org/10.1038/s41597-022-01156-1) provide residential German measurements. The selected official 2019 file contains 37 homes at 15-minute cadence. The target is average active power in watts (W), not Wh per interval; household and heat-pump channels are evaluated separately. For household load, the pipeline uses the authors’ `P_TOT` series, including their estimated PV correction for PV homes. See the dataset record, paper, and [authors’ processing repository](https://github.com/ISFH/WPuQ) for public source context; local run-specific QA files are not included here.

The model is trained on the first time block and tested after the shared cutoff `2019-10-20T00:00:00Z` on the **same homes**. Scores are calculated per home and then macro-averaged, with equal weight per home. Thirty-four of 37 homes are scored per channel; `SFH6`, `SFH17`, and `SFH25` have no valid targets in the test period.

| Channel | Persistence MAE | Pooled model MAE | Relative MAE reduction | Homes where model MAE is lower |
|---|---:|---:|---:|---:|
| Household load | 143.3 W | 140.6 W | 1.9% | 22/34 |
| Heat-pump load | 798.5 W | 658.1 W | 17.6% | 32/34 |

These descriptive results come from one temporal split in one dataset year and do not establish performance on a new home. The available report says no multi-season split was performed. The within-home benchmark itself still has no household-clustered uncertainty interval; the separate household-held-out bootstrap below does not supply uncertainty for this within-home result or establish generalization beyond this dataset/year.

The local run manifest recorded a dirty source worktree, so this result is not presented as a clean-commit release result. Per-home files, hashes, manifests, and other run-level review materials are not included in this public summary.

## WPuQ 2019: household-held-out summary

The household-held-out rerun used a clean source commit and the unchanged analysis script, with locked defaults of five folds, seed 42, test fraction 0.2, and the shared cutoff `2019-10-20T00:00:00Z`. It covered all 37 homes and selected `KFold (PV stratification unavailable at requested fold count)` rather than PV-stratified folds. In each fold, scored homes were held out from model fitting; training used other homes and pre-cutoff rows. The run-level code, manifests, hashes, and fold outputs remain local review materials and are not published here.

| Channel | Persistence MAE | Pooled model MAE | Relative MAE reduction | Homes where model MAE is lower |
|---|---:|---:|---:|---:|
| Household load | 143.3 W | 141.7 W | 1.1% | 19/34 |
| Heat-pump load | 798.5 W | 670.8 W | 16.0% | 28/34 |

The rerun reproduces the separately prepared static summary to eight decimal places within the comparison tolerance used in the local review; that agreement does not retroactively establish provenance for the older static asset. The prediction protocol uses rolling one-step predictions and observed meter history from each held-out home, including earlier observations in its test block. This is **not** a zero-history cold-start test. It covers one German dataset and year and does not demonstrate broad generalization, general superiority for household load, or industrial readiness.

The local rerun completed successfully and generated per-home metrics, fold summaries, split rosters, quality output, and provenance records. Those files and test logs are retained as local review materials and are not included in this public evidence page. The earlier static summary remains distinct from this separately rerun result.

### Household-clustered uncertainty for the held-out-home contrasts

An independent local reproduction used 50,000 paired household-bootstrap draws (seed `20261203`), stratified within the five fixed held-out folds (8, 8, 7, 6, and 5 scored homes). It compares the pooled lag/calendar model with persistence and `previous_24h` (96 15-minute rows = 24 hours), separately for household and heat-pump load. The same household scores are paired within each contrast; homes—not time rows—are resampled. Positive differences (baseline MAE minus pooled-model MAE) favor the pooled model. Each MAE is macro-averaged with equal weight per home.

| Channel | Baseline | Mean MAE difference (W) | Bonferroni simultaneous 95% familywise CI (W) | Relative reduction (descriptive only; no CI) | Pooled wins / ties / losses |
|---|---|---:|---:|---:|---:|
| household | persistence | 1.53 | [−3.85, 5.96] | 1.07% | 19 / 0 / 15 |
| household | previous_24h | 110.08 | [90.39, 130.47] | 43.72% | 34 / 0 / 0 |
| heat_pump | persistence | 127.75 | [57.98, 210.65] | 16.00% | 28 / 0 / 6 |
| heat_pump | previous_24h | 130.23 | [90.46, 172.78] | 16.26% | 32 / 0 / 2 |

The family contains exactly these four two-sided paired MAE contrasts: two baselines (`persistence`, `previous_24h`) × two channels (`household`, `heat_pump`). The analysis applies a conservative Bonferroni adjustment targeting 5% familywise error: a central 98.75% percentile interval for each contrast (0.625th and 99.375th bootstrap percentiles). Because these are bootstrap percentile intervals, actual coverage remains approximate. The household-versus-persistence interval includes zero; it does not support a directional advantage in this analysis. The other three intervals exclude zero under this fixed resampling design, but this is not evidence of broad or robust superiority.

All intervals quantify household-sampling uncertainty **conditional on the five already-fit fold models and the fixed fold assignment**. They do not include model-refit, fold-selection, or dataset/site/year uncertainty. The relative percentages above are descriptive point estimates only; relative-improvement intervals are intentionally omitted. This is not independent-dataset validation, a cold-start test, or production-readiness evidence.

The bootstrap report, machine-readable outputs, validation records, reproduction code, per-household scores, and fold assignments are local review materials and are not included with this public summary.

## Repeated 20×5 WPuQ household-grouped refit sensitivity (two training seeds)

A separate completed analysis retained the same 20 repeated five-fold household partitions (100 fixed fold assignments) and the same 34 homes with eligible post-cutoff scores. It reused hash-verified seed-42 scores from the prior run and added fresh model refits at training seed `20261205`; the household panel, partitions, cutoff (`2019-10-20T00:00:00Z`), and test protocol were not new. It compares pooled XGBoost and LightGBM with deterministic persistence. The protocol uses rolling one-step predictions with observed held-out-home history, including earlier observations in the test period; it is not cold start or multi-step forecasting.

| Model | Equal-household mean MAE across 20 partitions and 2 seeds (W) |
|---|---:|
| XGBoost pooled temporal | 130.84 |
| LightGBM pooled temporal | 130.91 |
| Persistence | 143.46 |

Seed-specific descriptive means were close: XGBoost 130.82 W at seed 42 and 130.87 W at seed 20261205; LightGBM 130.96 W and 130.87 W, respectively. The paired contrasts below average each household over the 20 partitions and both seeds, then use a 50,000-resample household bootstrap (seed `20261205`). Positive gain favors the candidate model.

| Reference → model | Mean MAE gain (W) | Bonferroni simultaneous 95% CI (W) | Homes won / lost / tied |
|---|---:|---:|---:|
| Persistence → XGBoost | 12.61 | [7.00, 16.86] | 31 / 3 / 0 |
| Persistence → LightGBM | 12.54 | [7.46, 16.60] | 32 / 2 / 0 |
| LightGBM → XGBoost | 0.07 | [−0.75, 0.76] | 16 / 18 / 0 |

The three paired contrasts form the adjustment family; their Bonferroni intervals are the report's simultaneous intervals. The XGBoost–LightGBM interval includes zero and does not establish a meaningful difference between those libraries. Seed and split variation are descriptive: only two training seeds are available, and the same 34 homes and same 20 partitions are reused. These repeats do not create independent homes or years and do not estimate the full distribution of possible refits, fresh independent households, or external generalization. Four homes had PV; no PV-subgroup conclusion is supported.

This is **not** the fixed-five-fold, fold-stratified bootstrap above: that is a separate held-out analysis of a different model/protocol and is conditional on five already-fit fold models. Nor is this the separate frozen-model IDEAL transfer study described below. The IDEAL evaluation uses a different frozen-model transfer protocol; it is not pooled with, or validation of, these two-seed WPuQ refit results.

The repository’s already-public [WPuQ study overview](https://github.com/hossiendehghan989/gridwise-ai/blob/main/research/wpuq-2019-seed-sensitivity/README.md) documents the related two-seed refit analysis. Its local run manifests, audit records, and per-home prediction rows are not part of this publication.

## Separate frozen-model WPuQ→IDEAL transfer evaluation

This is a completed, separate prediction-only transfer study, not another WPuQ refit-sensitivity run. Six models trained and frozen using WPuQ data (38 households in Lower Saxony, Germany) were evaluated on 32 explicitly labelled IDEAL mains channels from homes collected in and around Edinburgh, Scotland, UK. Each home’s observed history was available for lag features in a rolling one-step-ahead protocol. Every model and both baselines used the same 254,132 locked home–timestamp rows. No fitting, tuning, recalibration, or adaptation was performed on IDEAL.

| Method | Equal-household mean MAE (W) | Equal-household mean bias, prediction − actual (W) |
|---|---:|---:|
| XGBoost temporal | 168.19 (95% household-bootstrap CI 124.72–228.69) | −69.93 |
| Persistence | 202.86 | +1.21 |
| Previous-24h | 294.21 | +5.72 |

All six frozen models had lower equal-household mean MAE than both baselines. The paired effect is baseline per-home MAE minus candidate per-home MAE, so positive values favor the candidate. The XGBoost temporal point estimate was the lowest of the six candidates, but the locked analysis did not make a direct model-versus-model comparison and does not establish it as a statistically selected winner.

| XGBoost temporal comparison | Mean paired gain (W) | Bonferroni family-wise 95% CI across 12 model–baseline contrasts (W) | Homes with lower candidate MAE |
|---|---:|---:|---:|
| vs Persistence | 34.67 | 12.09–83.85 | 29/32 |
| vs Previous-24h | 126.02 | 87.85–173.53 | 32/32 |

The intervals use paired whole-household bootstrap resampling (50,000 draws, seed 42); the family contains all 12 prespecified contrasts (six models × two baselines). It resamples homes, not 15-minute rows. The XGBoost temporal mean prediction-minus-actual bias is −69.93 W, indicating average underforecasting in this sample; lower MAE is not evidence of calibration or operational safety.

Coverage is uneven: common score rows ranged from 20 to 40,223 per home. Home 171 contributed only 20 rows and had unusually large per-home gains; this inflates the full-sample Persistence gain. In the post-hoc, exploratory leave-home-171-out sensitivity, the XGBoost temporal gain falls from 34.67 W to 21.89 W versus Persistence and from 126.02 W to 116.89 W versus Previous-24h. Those leave-one-out results do not replace the locked primary analysis. The reported intervals do not include model-refit, split, population, or deployment uncertainty.

The claim is bounded to one-way Germany-to-UK transfer from WPuQ to this single IDEAL target dataset. It is not evidence of broad multi-country or multi-population generalization, a UK-population estimate, cold-start forecasting, or deployment readiness. It is independent transfer evidence for the frozen models, but it does not validate or increase the number of seeds in the separate two-seed WPuQ refit sensitivity above.

**IDEAL dataset sources:** [University of Edinburgh DataShare record](https://datashare.ed.ac.uk/handle/10283/3647) · [Scientific Data paper](https://doi.org/10.1038/s41597-021-00921-y). The local evaluation report, manifests, per-household metrics, row keys, and predictions are not included here.

## StoreNet (Ireland): unscored; evaluation paused before scoring

**StoreNet remains unscored. No model evaluation, feature construction, 15-minute aggregation, predictions, baseline scoring, bootstrap, metrics, or performance claims are included.** Public timestamp strings do not establish the clock/timezone, daylight-saving encoding, or the timestamp convention and interval boundary (whether each stamp is an instant or marks the start/end of a minute). The best-supported reading is that the published `H1_W`–`H20_W` files are processed-release data, and the processing script documents per-minute `min` resampling rather than a mean; however, the evidence does not establish whether that changed values or what each target value represents. Suitable target aggregation semantics therefore remain unresolved. Scoring stays paused pending authoritative clarification.

The public source context is the [StoreNet dataset collection](https://doi.org/10.6084/m9.figshare.c.6829134.v1) and its [Scientific Data paper](https://doi.org/10.1038/s41597-024-03454-2). Local timing and processing review files are not included. No StoreNet scores or claims are made in this page.


## Exploratory WPuQ data and threshold audit

A local audit scan covered 2,592,960 `P_TOT` values in the 74 residential household/heat-pump tables selected by the loader: 2,427,070 finite values, 165,890 NaNs, and zero positive or negative infinities. This scan does not include other HDF5 groups such as MISC or PV-inverter tables. The source paper notes that some gaps up to one day were interpolated before publication; those source interpolations cannot be distinguished from direct measurements in the released file. The local audit record is not included in this public summary.

The threshold analysis re-filters existing per-home scores; it does not retrain the model or change predictions. Thresholds of 100, 500, and 1,000 valid test rows all retain the same 34 scored homes, because the least-covered scored home has 1,989 valid rows. The 2,000- and 3,000-row thresholds were added after viewing earlier results and are explicitly exploratory; they retain 33 and 32 homes. The reported household-load improvement falls from 1.89% to 1.44% at 3,000 rows, while the heat-pump result falls from 17.59% to 16.95%. This is a selection sensitivity check, not an independent validation or a retraining robustness experiment.

Technical note for downstream tooling: some local review records use bare `NaN` values in exclusion records, which permissive Python JSON accepts but strict JSON parsers reject. Those records are not included in this public summary.

## What these results do not establish

- **Independent transfer boundary:** The separate frozen WPuQ-to-IDEAL study is one-way transfer to one target dataset (32 homes in and around Edinburgh, UK). It is not multi-country or population-wide proof, a cold-start test, a UK-population estimate, or deployment validation, and it does not validate the two-seed WPuQ refit sensitivity. StoreNet remains unscored because timestamp and target-value semantics are unresolved.
- **Cold start:** The within-home WPuQ model sees the same homes during fitting and testing. The held-out-home summary assumes recent observed meter history from each held-out home.
- **Industrial or production readiness:** The reports explicitly frame GridWise as a research prototype; there is no factory, commercial-building, grid-asset, or deployment validation here.
- **Real savings or avoided emissions:** The scheduler’s price/carbon inputs are illustrative. The report’s example reduces a *modeled* combined demand peak by 100 Wh under a fixed 1,200 Wh flexible-energy budget and 300 Wh-per-period cap; it is not an observed bill saving, measured emissions reduction, or guarantee.
- **Uncertainty guarantees:** The UCI report gives single-holdout interval diagnostics (80.83% empirical coverage for a nominal 80% quantile interval; 88.46% for a 90% split-conformal target). The latter fell short of target, and neither result establishes future or conditional coverage.
- **Statistical superiority:** The WPuQ within-home results have no household-clustered bootstrap interval. The five-fold household-held-out rerun has four paired household-bootstrap intervals with a Bonferroni adjustment, conditional on its fitted fold models and fixed fold assignment. The separate 20×5 refit sensitivity has three adjusted paired intervals but only two fit seeds and the same homes/partitions; none of these analyses establishes the distribution of all possible refits or broad generalization.

These boundaries are consistent with the public project [README](https://github.com/hossiendehghan989/gridwise-ai/blob/main/README.md) and [research report](https://github.com/hossiendehghan989/gridwise-ai/blob/main/RESEARCH_REPORT.md).

## Reproduction limits

This page is an evidence summary, not a reproducibility package. The exact run manifests, per-home prediction files, bootstrap outputs, IDEAL evaluation materials, and local QA records used in review are not included here. The separate captured UCI run manifest was unavailable in the reviewed materials. The public dataset and project links below provide source context, but this page alone does not let a reader independently rerun every reported analysis.

## Primary sources

- [UCI Appliances Energy Prediction dataset](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction) · [DOI 10.24432/C5VC8G](https://doi.org/10.24432/C5VC8G)
- [WPuQ v2.0 on Zenodo](https://zenodo.org/records/5642902) · [dataset paper](https://doi.org/10.1038/s41597-022-01156-1) · [authors’ processing repository](https://github.com/ISFH/WPuQ)
- [IDEAL dataset record at Edinburgh DataShare](https://datashare.ed.ac.uk/handle/10283/3647) · [dataset paper](https://doi.org/10.1038/s41597-021-00921-y)
- [StoreNet dataset collection](https://doi.org/10.6084/m9.figshare.c.6829134.v1) · [dataset paper](https://doi.org/10.1038/s41597-024-03454-2)
- [Live Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai) · [GitHub source repository](https://github.com/hossiendehghan989/gridwise-ai)
