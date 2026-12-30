# Model selection (Phase 2)

How every choice was made **before** the test period was scored. Only train (steps 1-400) and calibration (401-500) were read: `scripts/select_models.py` loads no row after step 500. All data is synthetic (PaySim).

PR-AUC here is average precision. It depends on how common fraud is, so numbers from train (0.077% fraud) and calibration (0.395%) cannot be compared with each other.

## 1. Rule baseline (P2.1, corrected on 2026-12-30)

### Why the first version was wrong

The planned balance rule was `amount >= 0.99 * oldbalanceOrg`. In PaySim most amounts are larger than the origin balance, so it fired on almost everything. TRANSFER and CASH_OUT rows in **train**:

| rule | legitimate (of 2,525,059) | fraud (of 4,477) |
|---|---|---|
| old: `amount >= 0.99 * balance` | 2,279,377 (90.27%) | 4,418 (98.7%) |
| - of these, balance is 0 | 1,205,405 (47.74%) | 29 (0.6%) |
| - of these, balance above 0 and amount more than 1% above it | 1,070,326 (42.39%) | 4 (0.1%) |
| **new: balance above 0 and amount within 99% to 101% of it** | **3,646 (0.14%)** | **4,385 (97.9%)** |

The new rule says what was meant: the transaction moves about the whole balance. The change was made before any test or later row was scored.

### Score and threshold

- **Score:** number of rules fired (0, 1 or 2) plus `amount / (amount + T)`. Two rules always rank above one; inside a group the larger amount comes first. Equal scores: larger amount, then the earlier row.
- **T** is the candidate with the best PR-AUC on train (15 candidates, 100 to 100 million), tuned separately for each version.

| PR-AUC on train, by T | 100 | 10,000 | 100,000 | 1 million | 2 million | 7.5 million | 20 million | 100 million |
|---|---|---|---|---|---|---|---|---|
| old rule | 0.009 | 0.009 | 0.009 | 0.010 | 0.010 | **0.011** | 0.009 | 0.009 |
| corrected rule | **0.827** | 0.809 | 0.706 | 0.328 | 0.238 | 0.235 | 0.531 | 0.823 |
| amount only (no balance rule) | **0.0107** | 0.0107 | 0.0105 | 0.0083 | 0.0064 | 0.0018 | 0.0008 | 0.0008 |

**What this means:** the best T is the lowest candidate, and going lower changes nothing. So the amount threshold does not help as a filter. The best rule queue is simply "transactions that move the whole balance first, then all others, larger amounts first". In between, large legitimate amounts get the same number of rules as real whole-balance cases and push them down. We keep T = 100, because it gives the baseline its strongest ranking and makes the comparison with the models fair.

### Before and after

| version | T | period | precision of flagged rows | recall | PR-AUC |
|---|---|---|---|---|---|
| old rule | 7,500,000 | train | 0.20% | 99.96% | 0.011 |
| old rule | 7,500,000 | calibration | 1.04% | 100.0% | 0.130 |
| **corrected rule** | 100 | train | 0.18% | 99.91% | **0.827** |
| **corrected rule** | 100 | calibration | 0.93% | 99.8% | **0.960** |
| **amount only** | 100 | train | 0.18% | 99.87% | 0.011 |
| **amount only** | 100 | calibration | 0.93% | 99.8% | 0.137 |
| *balance rule alone, no amount rule* | - | train | 54.6% | 97.9% | - |
| *balance rule alone, no amount rule* | - | calibration | 86.3% | 97.3% | - |

With T = 100 nearly every TRANSFER and CASH_OUT is flagged, so the precision of *all* flagged rows is as low as before. What improved is the order. The review queue only takes the first *k* rows per day, so the order is what counts, and there the balance rule comes first.

- **`amount only`** uses type and amount, never the origin balance. It is the fair baseline for the models trained `without_drain`.
- **Second reference rule:** PaySim's own `isFlaggedFraud` flags 2 calibration rows, both fraud, out of 1,084. It is only reported, never used as a feature.

## 2. Logistic regression (P2.2)

Pipeline: `type` is one-hot encoded; balances, the amount-to-balance ratio and the history counts and amounts go through log(1 + x); then every number is standardised on the train rows. The explanation of a row is coefficient * standardised value per feature, in log-odds. Contributions plus the intercept equal the raw score (tested).

Class weights compared with none, fitted on train and scored on calibration:

| feature set | class weight | PR-AUC | Brier score before calibration |
|---|---|---|---|
| with_drain | none | 0.9982 | 0.00010 |
| with_drain | **balanced** | **0.9986** | 0.00029 |
| without_drain | none | 0.3370 | 0.00362 |
| without_drain | **balanced** | **0.3567** | 0.08296 |

**Choice: balanced.** It ranks slightly better with both feature sets, and the review queue only needs the order. Balanced weights make the raw probabilities far too high (see the Brier score); that is repaired by the calibration step, not by the weights.
