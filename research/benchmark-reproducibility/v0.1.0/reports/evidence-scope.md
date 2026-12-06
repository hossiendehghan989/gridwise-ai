# GridWise evidence and reproducibility boundaries

**Review-package status:** local only; no repository, PR, or Hugging Face content was changed.

## Publication state recorded for this review

| Item | Status in the supplied review context |
|---|---|
| Public benchmark chart values | Public |
| Raw research data | Not published |
| Run-level prediction files | Not published |
| Evaluation manifests | Not published |
| Evaluation run outputs | Not published |
| Evaluation evidence documentation | Public |
| GitHub PR #7 | Open; quality check passed; Node.js compatibility warning remains; no human review yet; not merged |
| Space evidence-page revision | `3dddb8969693c283e9306351b1f2207b72586974` |
| PR #6 | Open and untouched |

This package does not change or extend the public page or either pull request. These states are context, not publication approval.

## The runnable WPuQ benchmark

The five-fold held-out-home rerun used the official WPuQ 2019 15-minute release, 37 homes in the selected file and 34 scoreable homes per channel. It uses a shared fixed UTC cutoff of `2019-10-20T00:00:00Z`; model fits use only pre-cutoff rows from homes outside each held-out fold. Predictions use observed history from each held-out home in a rolling one-step protocol. This is an unseen-in-training home with recent meter history—not zero-history cold start.

| Channel | Baseline | Baseline MAE | Pooled-model MAE | Mean paired gain (baseline − model) | Bonferroni simultaneous 95% CI | Homes won / tied / lost |
|---|---|---:|---:|---:|---:|---:|
| Household | Persistence | 143.25 W | 141.72 W | 1.53 W | −3.85 to 5.96 W | 19 / 0 / 15 |
| Household | Previous 24 h | 251.81 W | 141.72 W | 110.08 W | 90.39 to 130.47 W | 34 / 0 / 0 |
| Heat pump | Persistence | 798.54 W | 670.79 W | 127.75 W | 57.98 to 210.65 W | 28 / 0 / 6 |
| Heat pump | Previous 24 h | 801.02 W | 670.79 W | 130.23 W | 90.46 to 172.78 W | 32 / 0 / 2 |

Intervals come from 50,000 paired household-bootstrap draws, stratified within the five fixed folds (8, 8, 7, 6, and 5 scored homes), seed `20261203`, with Bonferroni adjustment across four comparisons. The household-versus-persistence interval includes zero; that comparison does not support a directional advantage. All intervals are conditional on the five fitted fold models and fixed fold assignment. They do not include refit or fold-selection uncertainty. Relative reductions are descriptive point estimates only.

The included aggregate CSVs are `outputs/wpuq_2019_household_heldout_summary.csv` and `reference/wpuq_heldout_bootstrap_reference.csv`. The second is an aggregate reference; it is not the household-level input. Fresh per-home metrics and fold records are generated only in the local run directory and are not in this package.

## Other evidence remains separate

- **Repeated 20×5 WPuQ refit sensitivity:** XGBoost mean MAE 130.84 W, LightGBM 130.91 W, and persistence 143.46 W, averaged over the same 34 homes and 20 partitions with only two training seeds. Bonferroni-adjusted household-bootstrap intervals for persistence-to-XGBoost and persistence-to-LightGBM exclude zero; the XGBoost-versus-LightGBM interval includes zero. This is not an independent dataset or a complete refit-uncertainty study.
- **Frozen WPuQ→IDEAL transfer:** six frozen models were evaluated prediction-only on 32 labelled IDEAL mains channels in homes in and around Edinburgh, using 254,132 common rows. XGBoost temporal mean MAE was 168.19 W, versus 202.86 W for persistence and 294.21 W for previous-24h. This is one-way transfer to one target dataset; it does not validate the separate two-seed WPuQ refit sensitivity, establish broad population generalization, or prove deployment readiness. One home contributed only 20 scored rows, which materially affects the persistence comparison.
- **UCI Appliances Energy Prediction:** the one-building metrics snapshot remains a descriptive reference. The separately captured run manifest is unavailable in the reviewed materials, so no clean-commit reproduction claim is made.
- **StoreNet:** unscored. No model evaluation, predictions, metrics, or performance claims were made; scoring is paused pending authoritative clarification of timestamp clock/time zone, daylight-saving representation, interval convention, and power-value/aggregation semantics.

These analyses must not be pooled into one estimate: their datasets, target construction, fitting versus prediction-only protocols, and uncertainty scopes differ.

## Source records

- WPuQ dataset: [Zenodo record, DOI 10.5281/zenodo.5642902](https://doi.org/10.5281/zenodo.5642902); dataset paper [DOI 10.1038/s41597-022-01156-1](https://doi.org/10.1038/s41597-022-01156-1).
- IDEAL dataset: [University of Edinburgh DataShare record](https://datashare.ed.ac.uk/handle/10283/3647); dataset paper [DOI 10.1038/s41597-021-00921-y](https://doi.org/10.1038/s41597-021-00921-y).
- StoreNet collection: [Figshare collection, DOI 10.6084/m9.figshare.c.6829134.v1](https://doi.org/10.6084/m9.figshare.c.6829134.v1); dataset paper [DOI 10.1038/s41597-024-03454-2](https://doi.org/10.1038/s41597-024-03454-2).
- Public project and current evidence surface: [GitHub repository](https://github.com/hossiendehghan989/gridwise-ai) · [Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai).

## Next reproducibility gaps

This package closes one bounded gap: a reader can fetch the pinned public WPuQ source, rerun the clean-commit household-held-out benchmark, and reproduce its four conditional household-bootstrap contrasts. It does **not** provide a complete reproduction route for every public chart or historical analysis. Before making a broader full-reproducibility claim, decide which analyses are in scope, publish approved code and non-sensitive manifests, provide the exact run settings and aggregate outputs, and resolve which source datasets/model checkpoints may lawfully and safely be redistributed. Do not include per-home score files, prediction rows, raw measurements, or detailed household rosters without separate review and explicit approval for the exact destination and version.
