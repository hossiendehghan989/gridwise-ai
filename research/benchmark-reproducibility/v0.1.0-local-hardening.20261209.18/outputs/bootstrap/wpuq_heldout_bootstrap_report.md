# WPuQ 2019 household-held-out bootstrap

Positive values (baseline MAE minus pooled-model MAE) favor the pooled model. Scores are macro-averaged equally across 34 paired homes.

| Channel | Baseline | Mean difference (W) | Bonferroni simultaneous 95% CI (W) | Descriptive relative reduction (no CI) | Wins / ties / losses |
|---|---|---:|---:|---:|---:|
| household | persistence | 1.53 | [-3.85, 5.96] | 1.07% | 19 / 0 / 15 |
| household | previous_24h | 110.08 | [90.39, 130.47] | 43.72% | 34 / 0 / 0 |
| heat_pump | persistence | 127.75 | [57.98, 210.65] | 16.00% | 28 / 0 / 6 |
| heat_pump | previous_24h | 130.23 | [90.46, 172.78] | 16.26% | 32 / 0 / 2 |

The family consists of four two-sided contrasts: two baselines (`persistence`, `previous_24h`) by two channels (`household`, `heat_pump`). Bonferroni adjustment targets 5% familywise error with central 98.75% bootstrap percentile intervals (0.625th and 99.375th percentiles). Percentile-bootstrap coverage remains approximate.

The bootstrap quantifies household-sampling uncertainty conditional on five already-fitted fold models and the fixed fold assignment. It does not include model-refit, fold-selection, site, or year uncertainty. This is not a zero-history cold-start test or independent-dataset validation.

Only aggregate rows are written. Source score files remain local to the reproduction run; this package does not include per-home scores, fold rosters, prediction rows, or raw sensor readings.
