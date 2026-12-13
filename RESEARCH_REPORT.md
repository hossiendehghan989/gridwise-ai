# GridWise AI: Technical Research Report

## Abstract

GridWise AI studies a two-stage decision problem in which short-horizon electricity demand forecasts are converted into a feasible flexible-load schedule. The central methodological question is not whether a machine-learning model can reduce prediction error in isolation. It is whether a forecasting-and-optimization pipeline can provide a stable, interpretable, and constraint-respecting basis for operational decisions.

This report covers the repository's UCI Appliances Energy Prediction benchmark, a residential dataset from one home. It is a reproducible development testbed, not evidence of performance in factories, grid assets, or other homes. The report evaluates models with chronological holdouts and expanding-window validation, quantifies forecast uncertainty through quantile regression, studies feature contributions through ablation, and formulates scheduling as a linear program.

> **Separate studies:** the offline WPuQ 2019 household-grouped evaluation is documented in the [WPuQ report](research/wpuq-2019-seed-sensitivity/outputs/v1/RESULTS.md) and [protocol](research/wpuq-2019-seed-sensitivity/PROTOCOL.md). A later [UCI next-record follow-up](research/uci-next-record-v1/README.md) corrects target-row alignment; its results are separate from the historical same-row figures in this report.

## 1. Research question and contribution

The project addresses the following research question:

> Under realistic temporal validation, can a compact forecasting model and a constrained scheduling formulation produce operationally useful recommendations without violating the energy budget or per-period power limit?

The contribution is an integrated, reproducible pipeline with four properties. First, the evaluation protocol respects temporal direction. Second, the model is compared with strong naive baselines rather than judged against an arbitrary benchmark. Third, the forecast is represented as an interval rather than only a point estimate. Fourth, the optimization layer exposes the trade-off between peak, cost, and carbon objectives.

This is a methodological portfolio study, not a claim of deployment readiness or causal inference.

## 2. Data-generating context

The data source is the UCI Appliances Energy Prediction dataset [1]. It contains appliance energy consumption, lighting consumption, indoor temperature and humidity, and outdoor weather measurements sampled at ten-minute intervals. The target is `Appliances`, measured in watt-hours.

The dataset is appropriate for reproducible development because it contains exogenous environmental variables and a temporal target. It is not representative of an industrial plant by default. A factory introduces additional structure, including production schedules, equipment states, maintenance events, tariff contracts, and non-stationary operating regimes. Therefore, any industrial claim must be treated as a transfer hypothesis rather than as a result established by this dataset.

## 3. Forecasting formulation

The legacy feature builder pairs the target \(y_t\) with features from the same row. Let \(x_t\) denote contemporaneous measured covariates and \(h_{<t}\) denote prior target history. The implemented task is a same-record estimate:

\[
\hat{y}_{t} = f(x_t, h_{<t}; \theta),
\]

where \(f\) is a gradient-boosting regression function and \(\theta\) is learned only from observations earlier than the evaluation period. Because the measured weather and sensor features are contemporaneous with \(y_t\), their availability at a real issuance time is unknown. The legacy benchmark is therefore retrospective same-record prediction, not a verified next-record forecast.

The feature vector includes calendar encodings, environmental measurements, one-period and 24-period lags, and a rolling mean calculated after shifting the target. The shift keeps \(y_t\) out of its own lagged features, but it does not make the contemporaneous measured covariates known in advance.

## 4. Evaluation protocol

The primary split uses the first 80% of valid chronological observations for training and the final 20% for testing. The project also implements expanding-window walk-forward evaluation. These splits preserve chronological order, but the held-out prediction still uses features from the target's same row. They evaluate temporal holdout performance under the legacy information set, not next-record forecast performance. In fold \(k\), the model is trained on observations before the fold's test interval and evaluated on that later interval:

\[
\mathcal{D}_{train}^{(k)} = \{1, \ldots, t_k\}, \qquad
\mathcal{D}_{test}^{(k)} = \{t_k+1, \ldots, t_{k+1}\}.
\]

This design tests whether performance is stable across time rather than dependent on one arbitrary cutoff. The reported metrics are mean absolute error, root mean squared error, coefficient of determination, and mean absolute percentage error. Each metric answers a different question; no metric is treated as a sufficient description of forecast quality.

## 5. Benchmark interpretation

The historical point-holdout snapshot shows that the previous-reading baseline has the best MAE, while Gradient Boosting has the best RMSE and R². The learned model uses same-row measured covariates while the naive baselines use target history, so these numbers are not a like-for-like deployment-time forecast comparison. Preserve them as historical same-record results, not verified next-step evidence.

At the 10-minute sampling cadence, “same hour yesterday” requires a 144-observation lag (24 × 6). A separate 24-observation feature lag is four hours, not one day.

Operational model selection cannot be inferred from this comparison because the candidates do not share a verified issuance-time information set or next-record target alignment. A future deployment study should predefine the target lead and data-publication latency, compare candidates on common issue times using only information available then, and evaluate a domain-specific cost function.

## 5.1 Separate follow-up: UCI next-record alignment

The historical same-row analysis above remains unchanged. In a separate fixed-configuration follow-up, `Appliances[t+1]` is predicted using measurements and target history through origin row `t`; no measured covariate from the target row is used. Across 3,942 chronological test targets from the same one-home UCI dataset, the GridWise HistGradientBoosting MAE is 41.63 Wh versus 26.53 Wh for persistence. The paired difference `persistence MAE − model MAE` is −15.10 Wh, with a one-day moving-block 95% interval of [−19.54, −11.23] Wh; negative values favor persistence.

This follow-up is not independent-dataset validation. Its time-series interval is for one home, not household-clustered uncertainty, and timestamp timezone, interval boundaries, and real sensor latency remain unresolved. See the [study protocol, code, outputs, and artifact receipts](research/uci-next-record-v1/README.md) and the full [evaluation evidence](EVALUATION_EVIDENCE.md).

## 6. Uncertainty quantification

The research extension fits lower, median, and upper quantile Gradient Boosting models. For a nominal 80% interval, the lower and upper models target the 0.10 and 0.90 conditional quantiles:

\[
\hat{q}_{0.10}(x_t) \leq y_{t} \leq \hat{q}_{0.90}(x_t).
\]

The interval is evaluated with empirical coverage and mean width. Coverage measures the fraction of observations contained by the interval. Width measures sharpness, with narrower intervals preferred only when coverage remains adequate. These two quantities must be interpreted together because an interval can achieve high coverage by being uninformatively wide.

The implementation is a useful baseline for uncertainty estimation, not a calibrated probabilistic forecast. A production study should add conformal calibration, conditional coverage diagnostics, and separate evaluation across seasons and operating regimes.

## 7. Feature ablation

The ablation experiment compares the full feature set with versions that remove historical lags, remove weather variables, or retain only calendar variables. The purpose is not to claim causality. Removing a feature group changes the information set and may also change the model's approximation problem. The result is therefore interpreted as predictive contribution under the selected model class.

A strong finding would be stable degradation when a meaningful information group is removed. An unstable result would suggest redundancy, non-stationarity, or insufficient sample size. The experiment is stored as a CSV artifact so that the conclusion can be inspected rather than inferred from code alone.

## 8. Scheduling model

Let \(u_t\) be flexible load assigned to period \(t\), \(d_t\) be predicted inflexible demand, and \(z\) be the resulting peak. The linear program is:

\[
\min_{u,z} \quad z + \lambda_p \sum_t p_t u_t + \lambda_c \sum_t c_t u_t
\]

subject to:

\[
0 \leq u_t \leq \bar{u}_t,
\]

\[
\sum_t u_t = E_{flex},
\]

\[
d_t + u_t \leq z \quad \forall t.
\]

Here, \(p_t\) is an electricity-price signal, \(c_t\) is a carbon-intensity signal, \(E_{flex}\) is the required flexible-energy budget, and \(\lambda_p\) and \(\lambda_c\) control the trade-off. The formulation is deliberately linear so that feasibility and optimality are transparent.

The dashboard currently uses illustrative price and carbon vectors. They are not market observations. Replacing them with a real tariff, grid-emissions signal, or industrial operating cost is a necessary step before drawing economic conclusions.

## 9. Sensitivity analysis

A single optimized schedule can hide objective sensitivity. The research runner evaluates multiple price and carbon weights. The resulting table shows whether peak reduction is robust or whether it is purchased by shifting load into expensive or carbon-intensive periods.

The current experiment produced a stable 100 Wh peak reduction across the tested weight settings. The amount of shifted energy varied from approximately 542 Wh to 571 Wh, which shows that the objective weights changed the allocation pattern more than the final peak in this small scenario.

## 10. Observed experimental findings

The four expanding-window folds produced RMSE values of 76.8 Wh, 67.6 Wh, 56.8 Wh, and 66.3 Wh. The improvement from the first to the third fold suggests that the model benefits from additional history, although the final fold demonstrates that performance is not monotonic and may vary with the operating regime.

The ablation result is especially informative. Removing historical lags increased RMSE from 62.0 Wh to 143.2 Wh, while retaining only calendar variables produced 82.7 Wh RMSE. Surprisingly, removing weather variables reduced RMSE to 61.0 Wh on this holdout. This should not be interpreted as evidence that weather is irrelevant in general. It suggests that the available weather features may be redundant, noisy, or misaligned with the target at the selected resolution. The result justifies testing feature availability, lag alignment, and regime-specific behavior before expanding the feature set.

The nominal 80% quantile interval achieved 80.8% empirical coverage with a mean width of 87.4 Wh. This is close to the nominal target on the current holdout, but it is not sufficient evidence of calibrated conditional coverage. Segment-level coverage and conformal calibration remain necessary.

For a serious operational study, sensitivity should be extended to uncertainty in demand, power caps, flexible-energy requirements, tariff structures, and equipment availability. Scenario-based or robust optimization would then be more appropriate than a deterministic point forecast.

## 11. Reproducibility

Run the complete experiment with:

```bash
python download_data.py
pytest -q
python research_experiment.py
```

The experiment writes the following artifacts:

- `artifacts/walk_forward.csv`
- `artifacts/feature_ablation.csv`
- `artifacts/prediction_intervals.csv`
- `artifacts/scheduling_sensitivity.csv`

The repository excludes the downloaded dataset and generated artifacts from version control by default. This keeps the repository lightweight while preserving a deterministic route to regeneration.

## 12. Threats to validity

**External validity.** Household data cannot establish performance in factories or energy markets. Transfer requires new data and revalidation.

**Temporal validity.** A chronological split reduces leakage but does not guarantee stability under structural change. Walk-forward variation should be inspected before deployment.

**Metric validity.** Aggregate error metrics do not measure peak risk, economic loss, comfort, equipment wear, or constraint violations. A production scorecard must include those outcomes.

**Uncertainty validity.** Quantile regression is not automatically calibrated. Coverage must be evaluated by time segment and operating regime.

**Optimization validity.** The schedule is only as meaningful as its demand forecast, flexible-load assumption, and price/carbon signals. A mathematically optimal schedule can still be operationally irrelevant if the model omits a real constraint.

## 13. Future research

The next scientifically meaningful extensions are conformal prediction for finite-sample coverage, probabilistic multi-step forecasting, hierarchical models for multiple buildings, mixed-integer equipment constraints, robust optimization under forecast uncertainty, and online monitoring for concept drift. These extensions should be evaluated with pre-registered metrics and scenario definitions rather than added only to increase model complexity.

## References

[1]: https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction "UCI Appliances Energy Prediction dataset"

## 14. Robust decision extension

The deterministic scheduler assumes a single demand vector. The production-oriented extension instead accepts a matrix of demand scenarios and selects one shared flexible-load schedule. Scenario-specific peak variables are constrained by a common worst-case auxiliary variable. This reflects a two-stage decision structure: the schedule is selected before the realized demand scenario is known.

The robust formulation is not automatically optimal under every uncertainty model. Its meaning depends on how scenarios are generated. If the scenarios are arbitrary or uncalibrated, the robust schedule may be unnecessarily conservative. A stronger study would generate scenarios from calibrated predictive distributions and evaluate out-of-sample service levels, expected cost, worst-case cost, and constraint violation probability.

## 15. Multi-horizon forecasting and API boundary

The service exposes a horizon parameter between one and 168 periods and requires an issue-time cutoff in the forecasting function. The current extension uses a transparent level-reversion heuristic based only on target observations at or before that cutoff. It emits descriptive heuristic spread bands, not calibrated prediction intervals and not coverage guarantees. A timestamp cutoff does not establish sensor publication latency or data freshness. This is a clean service boundary for later evaluation, not a validated multi-step model.

A defensible production replacement would compare direct and recursive strategies, evaluate horizon-specific error, calibrate intervals independently by horizon, and version the model together with the feature schema.

## 16. Data and model governance

The API includes a lightweight data-quality report. It checks required fields, missing cells, duplicate timestamps, negative targets, and monotonic time. These checks prevent several silent failures, but they do not establish sensor validity. Production governance requires sensor-level bounds, freshness thresholds, schema versioning, lineage, immutable raw data, model artifacts with provenance, and a quarantine path for invalid batches.

The service also exposes permutation importance as a diagnostic. This is an intentionally modest explainability method. It measures predictive dependence under the holdout distribution and must not be described as a causal explanation. For high-stakes operational decisions, explanations should be accompanied by counterfactual tests, stability analysis, and domain review.

## 17. Reproducible service test

The `api_smoke.py` script validates the health, quality, and forecast endpoints. The test confirms that the API returns structured output and the requested horizon. It does not constitute a security assessment. Before public deployment, authentication, rate limiting, structured logging, request tracing, dependency pinning, and vulnerability scanning are required.
