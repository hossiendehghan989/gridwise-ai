# GridWise AI

> **Forecast demand. Optimize operations. Make better energy decisions.**

<p align="center">
  <a href="https://github.com/hossiendehghan989/gridwise-ai/actions/workflows/ci.yml"><img src="https://github.com/hossiendehghan989/gridwise-ai/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/hossiendehghan989/gridwise-ai/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-0B8F8C.svg" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-071A2B.svg?logo=python&logoColor=F4B942" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/status-research%20prototype-F4B942.svg" alt="Research prototype" />
</p>

**GridWise AI** is an end-to-end energy decision-support research prototype. It combines leakage-aware demand forecasting with constrained optimization to explore how a prediction can inform an operating schedule.

The project is built for people who want to inspect the full path from **data → model → constraint → decision**. Its core benchmark uses the public UCI Appliances Energy Prediction dataset as a reproducible residential testbed—not as evidence of performance on other homes, factories, or grid assets.

> **Currently published browser demo:** [GridWise AI on Hugging Face](https://huggingface.co/spaces/hossien1381/gridwise-ai). It remains at its recorded revision until the local candidate is reviewed and approved.
> **Local paired candidate:** the existing Space candidate now displays a fixed UCI next-record study and retains the historical same-row snapshot separately. It is static, does not fit models or provide live forecasts, and has not been published.
> **Evaluation evidence:** [Results and claim boundaries](EVALUATION_EVIDENCE.md), including the separate next-record follow-up and offline WPuQ/IDEAL studies.

> **Scope note:** this repository is a serious research prototype, not a claim of production readiness. Tariffs, carbon signals, and equipment constraints are illustrative and must be replaced and validated before operational use.

## Join the build

This project is intentionally open to technical feedback. The fastest ways to participate are:

- **Choose the next signal:** comment on [Issue #1](https://github.com/hossiendehghan989/gridwise-ai/issues/1) and vote with a concrete use case for tariffs, carbon intensity, or equipment constraints.
- **Share your scenario:** open a [Showcase issue](https://github.com/hossiendehghan989/gridwise-ai/issues/new?template=showcase.yml) with your dataset shape, planning horizon, and what you would optimize.
- **Improve reproducibility:** use the [feature request form](https://github.com/hossiendehghan989/gridwise-ai/issues/new?template=feature_request.yml) or submit a focused pull request using the repository checklist.
- **Cite or reuse the research prototype:** see [`CITATION.cff`](CITATION.cff) and the [v0.1.0 release](https://github.com/hossiendehghan989/gridwise-ai/releases/tag/v0.1.0).

Good discussions are more valuable here than generic stars: include a domain, data contract, metric, or reproducible example whenever possible.

## Why it is different

Most forecasting projects stop at *“what will demand be?”* GridWise asks the next operational question:

> **Given the forecast, what action is feasible under real constraints?**

| Layer | What GridWise does |
| --- | --- |
| **Forecast** | Benchmarks baselines, Gradient Boosting, Extra Trees, and Random Forest on a chronological holdout. |
| **Trust** | Uses shifted lag features, explicit validation, multiple metrics, uncertainty experiments, and feature ablation. |
| **Optimize** | Solves a constrained linear program for flexible load, power caps, peak demand, price, and carbon signals. |
| **Deliver** | Provides a Streamlit decision dashboard, FastAPI endpoints, Docker support, tests, and GitHub Actions CI. |

## Historical UCI benchmark: same-record estimate, not next-step forecast

The historical code pairs each feature row with `Appliances` from that same timestamp. Its predictors include contemporaneous measured weather, indoor sensors and lighting as well as past-demand features. Their availability at a real forecast issuance time has not been established. The final **20% of the time-ordered dataset** is held out chronologically, but this does not turn the task into a next-record forecast. The scores below are retained as a historical same-record snapshot, not verified next-step results.

| Model | MAE (Wh) | RMSE (Wh) | R² | MAPE |
| --- | ---: | ---: | ---: | ---: |
| Naive: previous reading | 26.5 | 66.2 | 0.46 | 21.9% |
| **Gradient Boosting** | **29.2** | **62.0** | **0.53** | 26.8% |
| Naive: rolling mean | 34.1 | 75.1 | 0.31 | 28.9% |
| Extra Trees | 39.4 | 67.7 | 0.44 | 40.9% |
| Naive: same hour yesterday | 53.4 | 111.7 | -0.52 | 51.0% |
| Random Forest | 63.1 | 96.1 | -0.13 | 69.8% |

At the dataset's 10-minute cadence, “same hour yesterday” uses a 144-observation lag (24 × 6). The separate 24-observation model feature represents four hours, not one day.

The learned model and lag-only baselines use different information sets, so the table is not a like-for-like deployment-time forecast comparison.

**Scheduling scenario:** the optimizer preserves a **1,200 Wh** flexible-energy budget and reduces the combined demand peak by **100 Wh** under a **300 Wh per-period cap**.

The historical metric snapshot shows rankings that differ by metric, but does not establish operational superiority. A valid deployment comparison must share a declared issuance-time information set and target lead across candidates, then use a domain-specific cost function.

## Separate UCI next-record follow-up

A distinct fixed-configuration study predicts `Appliances[t+1]` using origin-row inputs and target history through `t`; it does not use measured covariates from the target row. On the same one-home UCI dataset's final 3,942 chronological targets, the GridWise HistGradientBoosting MAE is **41.63 Wh**, versus **26.53 Wh** for persistence. The paired contrast `persistence MAE − model MAE` is **−15.10 Wh** (one-day moving-block 95% interval **[−19.54, −11.23] Wh**); negative values favor persistence. This is one-home temporal evidence, not independent-dataset validation or proof of real-time feature availability. Timestamp timezone, interval boundaries, and sensor latency remain unresolved.

The historical same-row scores above remain unchanged. The separate [next-record study package](research/uci-next-record-v1/README.md) includes the protocol, code, fixed model results, row-level predictions, hashes, and artifact-consistency receipts.

## Separate WPuQ household study

The following results are from a distinct offline evaluation of the official 2019 WPuQ dataset; they are **not** the UCI benchmark above and are not run by the Hugging Face demo. On 34 scoreable homes, the equal-household mean MAE was 130.84 W for XGBoost, 130.91 W for LightGBM, and 143.46 W for persistence. The paired household-bootstrap improvement over persistence was 12.61 W for XGBoost (simultaneous Bonferroni 95% CI: 7.00–16.86 W) and 12.54 W for LightGBM (7.46–16.60 W). The XGBoost–LightGBM contrast was inconclusive: 0.07 W (−0.75–0.76 W).

This study used 20 repeated five-fold household-grouped partitions, two fit seeds, and full refits per fold. It is rolling one-step-ahead with observed histories from held-out homes; it is not cold-start or multi-step forecasting without new observations. Only four homes had PV, both boosted models had negative mean bias, and the result does not establish industrial or broad geographic generalization.

![Paired household-cluster bootstrap MAE gains and simultaneous confidence intervals](research/wpuq-2019-seed-sensitivity/assets/paired-mae-gains.png)

See the [study overview](research/wpuq-2019-seed-sensitivity/README.md), [detailed results](research/wpuq-2019-seed-sensitivity/outputs/v1/RESULTS.md), [protocol](research/wpuq-2019-seed-sensitivity/PROTOCOL.md), [machine-readable outputs](research/wpuq-2019-seed-sensitivity/outputs/v1/), [data/source manifest](research/wpuq-2019-seed-sensitivity/outputs/v1/manifest.json), and [recorded independent study-audit checks](research/wpuq-2019-seed-sensitivity/outputs/v1/verification.json). The published summary script reproduces the aggregate statistics from released per-home metrics, but does not refit the forecasting models.

## Architecture

```mermaid
flowchart LR
    A[UCI energy dataset] --> B[Data validation]
    B --> C[Leakage-aware features<br/>calendar · weather · lags]
    C --> D[Chronological benchmark<br/>baselines · Gradient Boosting · trees]
    D --> E[Forecast + uncertainty experiments]
    E --> F[Constrained linear program<br/>energy budget · power cap · peak]
    F --> G[Decision dashboard]
    D --> H[FastAPI service]
    H --> I[Docker / deployment boundary]
```

## Quickstart

### 1. Install

```bash
git clone https://github.com/hossiendehghan989/gridwise-ai.git
cd gridwise-ai
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
```

### 2. Download the reproducible dataset

```bash
python download_data.py
```

The data is downloaded from the [UCI Machine Learning Repository](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction) and stored locally under `data/` (ignored by Git).

### 3. Validate the implementation

```bash
pytest -q
python validate.py
```

The default pytest command and root CI job cover the application tests under `tests/` only. The [WPuQ reproducibility package](research/benchmark-reproducibility/v0.1.0/README.md) has its own pinned `requirements.lock`, an additional `requirements-wpuq.txt` dependency for dataset access, and a separate package test suite; follow its README for the isolated install, test, and validation commands. Root test results do not represent those package checks.

### 4. Launch the dashboard

```bash
streamlit run dashboard.py
```

The dashboard exposes the benchmark, out-of-sample actual-versus-forecast behavior, and an interactive flexible-load scheduling scenario.

### 5. Run the API

```bash
uvicorn api:app --reload --port 8000
```

Then open [http://localhost:8000/docs](http://localhost:8000/docs). Available endpoints:

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Service and dataset health check |
| `GET /quality` | Dataset-quality validation; protected when `GRIDWISE_API_KEY` is configured |
| `POST /forecast` | Multi-horizon forecast; protected when `GRIDWISE_API_KEY` is configured |

## Research track

The repository also contains a deeper evaluation layer:

- expanding-window walk-forward evaluation
- quantile-style prediction intervals
- feature ablation
- scheduling sensitivity analysis
- split-conformal calibration
- annualized ROI and payback experiments
- deterministic retraining based on forecast degradation or feature drift
- scenario-based robust scheduling

Run the research experiments with:

```bash
python research_experiment.py
```

Selected observations are documented in [`RESEARCH_REPORT.md`](RESEARCH_REPORT.md). The current experiments reported **80.8% empirical coverage** for a nominal 80% interval with a mean width of 87.4 Wh. Removing historical lag features increased holdout RMSE from 62.0 Wh to 143.2 Wh on this dataset. These are dataset-specific observations, not universal claims.

## Project map

```text
.
├── dashboard.py                   # Streamlit decision interface
├── api.py                         # FastAPI health, quality, and forecast endpoints
├── download_data.py               # Reproducible public-data download
├── validate.py                    # Benchmark and optimization checks
├── research_experiment.py        # UCI walk-forward and sensitivity experiments
├── research/wpuq-2019-seed-sensitivity/ # Separate WPuQ report, protocol, and audit outputs
├── research/uci-next-record-v1/    # UCI next-record protocol, code, metrics, and audit receipts
├── src/
│   ├── energy_optimizer.py        # Features, models, metrics, and scheduler
│   └── advanced.py                # Validation, intervals, explainability, robust scheduling
├── tests/                         # Unit tests for core behavior
├── .github/workflows/ci.yml       # Automated tests on push and pull request
├── Dockerfile                     # API container entry point
├── docker-compose.yml             # Local API service
├── PRODUCTION_GUIDE.md            # Deployment assumptions and safeguards
└── INTERVIEW_ANSWERS.md           # Technical design decisions and trade-offs
```

## Design decisions worth reviewing

### Leakage-aware features

Historical features are shifted before rolling statistics are calculated. This prevents the current target from entering its own predictors.

### Time-aware evaluation

The first 80% is used for training and the final 20% is reserved for evaluation. The same holdout is used across models and baselines so comparisons remain interpretable.

### Constrained optimization

For flexible load `x_t` and resulting peak `z`, the scheduler solves a linear program subject to:

```text
0 ≤ x_t ≤ maximum_power_per_period
Σ x_t = required_flexible_energy
forecast_demand_t + x_t ≤ z
```

This guarantees that the energy budget is conserved while making the peak/cost/carbon trade-off explicit.

## Roadmap

- [x] Leakage-aware feature engineering
- [x] Chronological model benchmark
- [x] Constrained scheduling baseline
- [x] Streamlit dashboard
- [x] FastAPI service and Docker entry point
- [x] Uncertainty, explainability, and robust-scheduling experiments
- [ ] Replace illustrative price and carbon vectors with live feeds
- [ ] Add probabilistic forecasting with production calibration monitoring
- [ ] Add equipment-level constraints and mixed-integer scheduling
- [ ] Add persisted experiment tracking and model registry
- [ ] Add drift monitoring and scheduled retraining workflow

Contributions that improve reproducibility, evaluation quality, documentation, or energy-domain realism are welcome. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Honest limitations

- The dataset represents a home rather than a factory or grid asset.
- Price and carbon vectors in the dashboard are illustrative.
- The robust scheduler is scenario-based; it is not a full distributionally robust or mixed-integer industrial optimizer.
- The API safeguards improve defensibility but do not replace security review, secrets management, observability, or deployment hardening.

## License and citation

Released under the [MIT License](LICENSE). If you use the code or ideas, please cite the repository and the underlying [UCI Appliances Energy Prediction dataset](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction).

## Author

Built by [Hossein Dehghan](https://github.com/hossiendehghan989) at the intersection of **industrial engineering, applied AI, energy intelligence, and operational decision support**.
