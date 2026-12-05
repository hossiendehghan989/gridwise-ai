# WPuQ 2019 study protocol

This English release note summarizes the registered local protocol. The original Persian protocol is preserved at [`source/PROTOCOL_FA.md`](source/PROTOCOL_FA.md).

## Data and cohort

- Dataset: the official WPuQ v2.0 `2019_data_15min.hdf5` file from [Zenodo record 5642902](https://doi.org/10.5281/zenodo.5642902). The analysis input SHA-256 is recorded in [`outputs/v1/manifest.json`](outputs/v1/manifest.json).
- Panel: 37 household IDs; 34 had eligible test observations. Three homes without valid scored rows could still contribute pre-cutoff observations to training when assigned outside the test fold.
- Four panel homes had PV; the PV subgroup is too small for a reliable conclusion.
- Fixed UTC test cutoff: `2019-10-20T00:00:00+00:00`.

## Splits and fitting

- The exact 100 household partitions from the preceding repeated-grouped evaluation were reused: 20 repeats × 5 folds, stratified by the household PV category with split seed 42. Each fold holds out complete household IDs; no household appears in both train and test.
- The least-populated PV class had four homes for five folds. The splitter warning was checked explicitly; each repeat had the registered test-fold PV counts `0, 1, 1, 1, 1`.
- XGBoost and LightGBM were refit from scratch in each fold with fixed hyperparameters. Seed 42 came from the hash-verified prior run; seed 20261205 was newly refit in this extension. Persistence is deterministic and was carried through for paired comparison.
- Training used complete-case rows from non-held-out households strictly before the cutoff. No imputation, learned scaler, learned preprocessing, feature selection or hyperparameter search was used.
- The fixed temporal-plus feature set was `lag_1_w`, `lag_4_w`, `lag_96_w`, `rolling_4_w`, `hour_sin`, `hour_cos`, `weekday_sin`, `weekday_cos`, `month`, `lag_672_w`, `slot_15m_sin`, `slot_15m_cos`, `day_of_year_sin`, `day_of_year_cos`, `month_sin`, and `month_cos`.
- Scoring used the same complete-case test rows and timestamp mask for all methods and seeds.

## Prediction and metrics

Predictions are rolling one-step-ahead. Observed lag history from a held-out home is available at each step, including observations earlier in that home's test block. Therefore, this is not a cold-start test and not a multi-step forecast made without new observations. The persistence baseline is the prior observed 15-minute load (`lag_1_w`).

MAE, RMSE and bias (prediction minus observed load) are reported in watts. The primary model summaries are equal-household means: average each home over the 20 partitions and two fit-seed settings, then average homes equally.

## Uncertainty and comparisons

- Household-level 95% percentile bootstrap: 50,000 paired resamples of the 34 homes, using seed 20261205, after averaging each home's scores across partitions and fit seeds.
- Three prespecified paired MAE contrasts were evaluated. Positive gain means lower MAE for the candidate than the reference. Simultaneous 95% intervals use Bonferroni adjustment across those three contrasts.
- The bootstrap intervals describe between-home variation in this finite cohort, conditional on the fixed design. They do not treat repeated partitions or seeds as independent observations.
- Split-to-split and seed-to-seed spreads are descriptive stability summaries, not hypothesis tests or independent confidence intervals.

## Scope limits

The analysis is specific to this 2019 residential WPuQ panel, target, cutoff, feature set and rolling one-step protocol. It does not establish generalization to new years, homes, industrial sites, grid assets or operational savings. With only two fit seeds and four PV homes, seed and PV subgroup findings are limited and exploratory.
