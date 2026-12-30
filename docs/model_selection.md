# Model selection (Phase 2)

How every choice was made **before** the test period was scored. Only train (steps 1-400) and calibration (401-500) were read: `scripts/select_models.py` loads no row after step 500. All data is synthetic (PaySim).

PR-AUC here is average precision. It depends on how common fraud is, so numbers from train (0.077% fraud) and calibration (0.395%) cannot be compared with each other.

## 1. Rule baseline (P2.1)

A TRANSFER or CASH_OUT is flagged if `amount > T` or `amount >= 0.99 * oldbalanceOrg`.

- **Score:** number of rules fired (0, 1 or 2) plus `amount / (amount + T)`. Two rules always rank above one; inside a group the larger amount comes first. Equal scores: larger amount, then the earlier row.
- **T = 7,500,000**, the value with the best PR-AUC on train out of 16 candidates (50,000 to 50 million):

| T | 200,000 | 1 million | 3 million | 5 million | **7.5 million** | 10 million and above |
|---|---|---|---|---|---|---|
| PR-AUC on train | 0.00945 | 0.00965 | 0.01010 | 0.01038 | **0.01054** | 0.00943 |

- **On calibration:** PR-AUC 0.130. All 1,084 frauds are flagged, but so are 102,766 legitimate rows, so the order inside the flagged rows matters more than the flag.
- **Why the balance rule is weak:** in train it fires for 98.7% of frauds and also for 90.3% of legitimate TRANSFER and CASH_OUT rows, because PaySim often has an amount larger than the origin balance (or a balance of 0). The feature `drains_account` is stricter (the amount *equals* the balance) and is much more precise.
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
