# IDEAL source metadata reconciliation

The University of Edinburgh DataShare record identifies IDEAL as the official dataset. The source-metadata snapshot reviewed in the provenance reassessment dated **2026-12-09** reports coverage from **2016-08-10 to 2018-06-30** and identifies the `household_sensors.zip` bitstream by persistent ID `32316855-78ab-4279-8543-2992b12d322f`. The official [bitstream metadata](https://datashare.ed.ac.uk/server/api/core/bitstreams/32316855-78ab-4279-8543-2992b12d322f) reports a size of **15,863,138,394 bytes** and repository MD5 `11e484d8eca21697c163721cf625c53e`; the API item reports a last-modified date of **2021-11-29**. These are source-side metadata values, not a locally recomputed archive digest.

The full 15.9 GB archive was not available locally for an independent MD5 calculation. Therefore the official metadata establishes what DataShare currently records for the bitstream, but does not prove that any locally used bytes are identical to the complete official archive.

For the historical transfer evaluation, a pre-score lock records the 32 selected IDEAL members individually by size, SHA-256, and ZIP CRC. The provenance reassessment reports that all 32 local files match their locked sizes and SHA-256 values. This supports the identity of the selected member payloads used in that historical evaluation. It does **not** establish byte-for-byte equality of the complete archive or equality of the old and current full manifests; the archived manifest and complete source archive needed to prove those stronger claims are unavailable. The current and pre-score-lock manifest digests differ, and that discrepancy remains documented rather than being silently resolved.

Candidate `.14` did not rerun or rescore IDEAL. The earlier result remains a historical, aggregate-only, prediction-only transfer summary for the locked 32 channels; rerunning those same inputs would be a reproduction check, not a new independent evaluation. Do not describe the official repository MD5 as independently verified against a local full archive, or the selected-member check as proof of whole-archive identity.

## Sources

- [University of Edinburgh DataShare IDEAL record](https://datashare.ed.ac.uk/handle/10283/3647)
- [DataShare API: item metadata](https://datashare.ed.ac.uk/server/api/pid/find?id=10283%2F3647)
- [DataShare API: `household_sensors.zip` bitstream metadata](https://datashare.ed.ac.uk/server/api/core/bitstreams/32316855-78ab-4279-8543-2992b12d322f)
- [IDEAL dataset paper, Pullinger et al. (2021)](https://pmc.ncbi.nlm.nih.gov/articles/PMC8163809/)
