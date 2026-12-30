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
