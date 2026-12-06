# Experiment register

| Run | Status | Configuration hash | Result |
|---|---|---|---|
| 2026-12-06 public-feed snapshot | completed | `142d239275aa1b73` | 10 of 10 universe symbols scored; 18,689 stock-days; 182 days at score >=99; case IF21 precision 0.0%, recall 0.0%, F1 0.000; rule 3-of-4 precision 15.8%, recall 23.1%, F1 0.187. |

Universe scores use the selected provider and are not exchange-certified; case prices use archived official BSE bhavcopy. Because matched-control identities/windows are missing, day-level precision treats off-window sessions in the same case stocks as negatives. Only append experiments after recording source retrieval date, universe, exclusions, reconciliation, frozen alert budget, model version, seed, and configuration hash.
