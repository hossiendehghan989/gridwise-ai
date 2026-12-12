# REFIT source metadata reconciliation

The University of Strathclyde’s [official dataset record](https://pureportal.strath.ac.uk/en/datasets/refit-electrical-load-measurements/) identifies the publisher as the University of Strathclyde and lists temporal coverage as **October 2013 to June 2015**. It links the official raw archive and release README and describes the dataset as 20 UK households with active-power readings sampled at roughly eight-second intervals.

The official [raw-release README](https://pureportal.strath.ac.uk/files/62090176/RAW_READ_ME_081116.txt) instead says the data cover **2013–2014**. It also states that the raw release accounts for UK daylight-saving time, names the Unix timestamp field “UCT,” describes asynchronous polling every 6–8 seconds, and distinguishes Part2 missing readings as NaN rather than zero. The peer-reviewed [dataset paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC5315495/) describes a two-year, 20-home longitudinal study.

The local Part2 extraction audited for the historical transfer analysis spans **2014-06-27 21:57:49 UTC through 2015-07-10 11:56:34 UTC**. This range does not by itself reconcile the README’s 2013–2014 statement with the institutional record’s October 2013–June 2015 coverage; the final observed date also extends beyond the listed end month. The mismatch remains open and should be reported, not silently resolved by selecting one source.

The 698,108,465-byte local archive has SHA-256 `f294fe673532220dc527b5e7d7a25e99568bd24acf9fb5be0a0def14af64b2cf`, matching the digest published by the provenance-linked GitHub mirror. The institutional portal’s record and linked files do not publish an archive checksum. Matching the mirror digest and the portal’s rounded 666 MB display is not proof that the local bytes are identical to the institution-hosted archive.

Candidate `.13` did not rerun REFIT or add any REFIT measurements, predictions, per-household metrics, model artifacts, or run manifests. The existing REFIT result remains a historical aggregate-only summary with the source and timing limitations above.
