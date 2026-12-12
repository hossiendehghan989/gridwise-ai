# GridWise evidence and reproducibility boundaries

**Review-package status:** This report records evidence boundaries; current repository, pull-request, and deployment status is not encoded here.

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
| PR #8 | Squash-merged into `main` at `research/benchmark-reproducibility/v0.1.0/`; this hardening package is separate |

The statuses above describe the supplied review context, not live repository or deployment state. This report does not itself authorize or record publication of the package.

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
- **Frozen WPuQ→REFIT transfer (prior-run summary):** six frozen models were evaluated prediction-only on 20 homes and 204,896 common rows. No persistence contrast had a Bonferroni family-wise interval wholly favoring the model (0/6); all six previous-24-hour contrasts did. The irregular asynchronous Aggregate readings were binned by sample-weighted arithmetic mean, and Berlin calendar features were used. The [official Strathclyde record](https://pureportal.strath.ac.uk/en/datasets/refit-electrical-load-measurements/) lists temporal coverage Oct 2013–Jun 2015, while its raw-release README says 2013–2014; extracted Part2 timestamps span 2014-06-27 to 2015-07-10, so the date records are not fully reconciled. The archive digest matches a mirror-published value, not an official institutional checksum; the portal publishes no checksum. This is not a fresh evaluation in candidate `.14`.
- **Frozen WPuQ→IDEAL transfer:** six frozen models were evaluated prediction-only on 32 labelled IDEAL mains channels in homes in and around Edinburgh, using 254,132 common rows. XGBoost temporal mean MAE was 168.19 W, versus 202.86 W for persistence and 294.21 W for previous-24h. The official DataShare API reports the archive size and repository MD5, but the complete 15.9 GB archive was not locally hash-verified. A pre-score lock and matching size/SHA-256 values support the identity of the 32 selected member files only; full archive or manifest equality is unproven. This is one-way transfer to one target dataset; it does not validate the separate two-seed WPuQ refit sensitivity, establish broad population generalization, or prove deployment readiness. One home contributed only 20 scored rows, which materially affects the persistence comparison. See the [IDEAL source reconciliation note](ideal-source-reconciliation.md). No IDEAL scoring was rerun in candidate `.14`.
- **Frozen WPuQ→ENERTALK transfer (prior-run summary):** six frozen models were evaluated prediction-only on 22 homes and 116,387 common rows. Four of six persistence contrasts favored the model while two intervals included zero; all six previous-24-hour contrasts favored the model. The Korean observations are from 2016–2017, before the 2019 training cutoff, so this is not prospective validation. This is not a fresh evaluation in candidate `.14`.
- **UCI Appliances Energy Prediction:** the one-building metrics snapshot remains a descriptive reference. A separately captured run manifest exists outside this package, but records a dirty working tree, so no clean-commit reproduction claim is made.
- **StoreNet:** unscored. No model evaluation, predictions, metrics, or performance claims were made; scoring is paused pending authoritative clarification of timestamp clock/time zone, daylight-saving representation, interval convention, and power-value/aggregation semantics.

These analyses must not be pooled into one estimate: their datasets, target construction, fitting versus prediction-only protocols, and uncertainty scopes differ. REFIT, IDEAL, ENERTALK, UCI, and repeated-seed WPuQ remain historical aggregate-only summaries; the `.14` checks do not freshly evaluate them.

The package's [selected external-evidence provenance registry](external-evidence-registry.json) adds hashes and aggregate design counts for these evidence streams. The [claim-boundary ledger](claim-boundary-ledger.json) pins the exact candidate `.14` wording and limits, and its validator resolves every reference to an allowlisted artifact or exact registry record. The [REFIT source reconciliation note](refit-source-reconciliation.md) captures the official date and checksum discrepancy; the [IDEAL source reconciliation note](ideal-source-reconciliation.md) distinguishes official archive metadata from member-level checks. These aids intentionally omit raw inputs, full manifests, per-home results, fold rosters, and prediction rows; they improve traceability but do not make the historical IDEAL, UCI, or repeated 20×5 analyses independently reproducible. StoreNet remains unscored.

## Source records

- WPuQ dataset: [Zenodo record, DOI 10.5281/zenodo.5642902](https://doi.org/10.5281/zenodo.5642902); dataset paper [DOI 10.1038/s41597-022-01156-1](https://doi.org/10.1038/s41597-022-01156-1).
- REFIT dataset: [University of Strathclyde record, DOI 10.15129/31da3ece-f902-4e95-a093-e0a9536983c4](https://doi.org/10.15129/31da3ece-f902-4e95-a093-e0a9536983c4); [official dataset landing page](https://pureportal.strath.ac.uk/en/datasets/refit-electrical-load-measurements/) and [raw-release README](https://pureportal.strath.ac.uk/files/62090176/RAW_READ_ME_081116.txt); ENERTALK collection [Figshare DOI 10.6084/m9.figshare.c.4502780.v1](https://doi.org/10.6084/m9.figshare.c.4502780.v1).
- IDEAL dataset: [University of Edinburgh DataShare record](https://datashare.ed.ac.uk/handle/10283/3647); dataset paper [DOI 10.1038/s41597-021-00921-y](https://doi.org/10.1038/s41597-021-00921-y).
- StoreNet collection: [Figshare collection, DOI 10.6084/m9.figshare.c.6829134.v1](https://doi.org/10.6084/m9.figshare.c.6829134.v1); dataset paper [DOI 10.1038/s41597-024-03454-2](https://doi.org/10.1038/s41597-024-03454-2).
- Public project and current evidence surface: [GitHub repository](https://github.com/hossiendehghan989/gridwise-ai) · [Hugging Face Space](https://huggingface.co/spaces/hossien1381/gridwise-ai).

## Next reproducibility gaps

This package closes one bounded gap: a reader can fetch the pinned public WPuQ source, rerun the clean-commit household-held-out benchmark, and reproduce its four conditional household-bootstrap contrasts. It does **not** provide a complete reproduction route for every public chart or historical analysis. Before making a broader full-reproducibility claim, decide which analyses are in scope, publish approved code and non-sensitive manifests, provide the exact run settings and aggregate outputs, and resolve which source datasets/model checkpoints may lawfully and safely be redistributed. Do not include per-home score files, prediction rows, raw measurements, or detailed household rosters without separate review and explicit approval for the exact destination and version.
