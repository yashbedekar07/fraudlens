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

Class weights compared with none, fitted on train and scored on calibration. The table uses the final feature sets from section 4; with the sets used before that decision, balanced was better as well.

| feature set | class weight | PR-AUC | Brier score before calibration |
|---|---|---|---|
| with_drain | none | 0.9982 | 0.00010 |
| with_drain | **balanced** | **0.9990** | 0.00036 |
| without_drain | none | 0.3371 | 0.00362 |
| without_drain | **balanced** | **0.3580** | 0.07901 |

**Choice: balanced.** It ranks slightly better with both feature sets, and the review queue only needs the order. Balanced weights make the raw probabilities far too high (see the Brier score); that is repaired by the calibration step, not by the weights.

## 3. LightGBM (P2.3)

CPU only, fixed seed 42, deterministic mode. Explanations are LightGBM's own TreeSHAP values (`pred_contrib`); contributions plus the base value equal the raw score (tested).

**Search:** 8 settings (15 or 63 leaves, at least 100 or 1,000 rows per leaf, L2 penalty 0 or 10, learning rate 0.05), each read after 100, 200 and 300 rounds. Time-ordered folds inside train: fit on steps 1-250, 1-300, 1-350 and validate on the 50 steps that follow. The measure is the mean PR-AUC over the three folds and both feature sets. The search used all three history features.

| leaves | min rows per leaf | L2 | mean PR-AUC, 100 rounds | 200 rounds | 300 rounds |
|---|---|---|---|---|---|
| 15 | 100 | 0 | 0.457 | 0.315 | 0.258 |
| 15 | 100 | 10 | 0.746 | 0.751 | 0.751 |
| 15 | 1,000 | 0 | 0.718 | 0.731 | 0.736 |
| 15 | 1,000 | 10 | 0.746 | 0.751 | 0.751 |
| 63 | 100 | 0 | 0.660 | 0.224 | 0.360 |
| 63 | 100 | 10 | 0.752 | 0.753 | 0.752 |
| 63 | 1,000 | 0 | 0.741 | 0.746 | 0.745 |
| **63** | **1,000** | **10** | 0.752 | **0.755** | 0.754 |

**Choice: 63 leaves, 1,000 rows per leaf, L2 = 10, 200 rounds.** The best settings are close to each other. What matters is the L2 penalty or large leaves: with only 0.08% fraud, small leaves without a penalty make the scores jump and the model falls apart.

## 4. Destination history (P2.3)

The 24-step history covers 59% of TRANSFER and CASH_OUT rows in train, but only 31% in calibration and 5% in test ([features.md](features.md#coverage)). So a model could learn something in train that is gone later. Four options, fitted on train, PR-AUC on calibration:

| history features | LightGBM without_drain | logistic without_drain | LightGBM with_drain | logistic with_drain |
|---|---|---|---|---|
| 24 steps | 0.616 | 0.345 | 0.9999 | 0.9992 |
| **seen before** | **0.642** | **0.358** | 0.9999 | 0.9990 |
| both | 0.572 | 0.357 | 0.9999 | 0.9986 |
| none | 0.618 | 0.346 | 0.9999 | 0.9992 |

**Stress test:** the same calibration rows, but with all 24-step history set to zero, as is nearly the case in test:

| history features | LightGBM without_drain | change | logistic without_drain | change |
|---|---|---|---|---|
| 24 steps | 0.613 | -0.004 | 0.338 | -0.008 |
| **seen before** | **0.642** | 0 | **0.358** | 0 |
| both | 0.553 | -0.018 | 0.353 | -0.004 |
| none | 0.618 | 0 | 0.346 | 0 |

**Choice: "seen before" only, for all models.**

- It is the best option for both models without the drain features, and it stays best in both halves of the calibration period for LightGBM.
- It cannot fade: its coverage is 82-85% in every period.
- The 24-step features are no better than having no history at all, and they get worse when recent history disappears.
- With the drain features the choice makes no real difference (all above 0.998).

## 5. Calibration (P2.5)

Raw scores are turned into a **simulated risk estimate**. Platt fits a line in log-odds, isotonic a rising step function. Both were fitted on steps 401-450 and compared on steps 451-500 with the Brier score (lower is better):

| model | feature set | not calibrated | Platt | isotonic | chosen |
|---|---|---|---|---|---|
| logistic regression | with_drain | 0.000482 | 0.000038 | **0.000023** | isotonic |
| logistic regression | without_drain | 0.098909 | 0.008695 | **0.008434** | isotonic |
| LightGBM | with_drain | 0.0000001 | **0.0000001** | 0.0000004 | Platt |
| LightGBM | without_drain | 0.006032 | **0.005694** | 0.005697 | Platt |

- The chosen method is fitted again on the whole calibration period (401-500) for the final models.
- Logistic regression gains most, because balanced class weights push its raw probabilities far too high.
- For LightGBM the two methods are practically equal, and with the drain features the raw model was already as good.
- `RiskCalibrator.fit` needs the step of every row and stops with an error if one lies outside the calibration period (tested for train, test and later steps).
- Isotonic gives many rows the same value, so the queue is always ordered by the raw score.

## 6. Frozen before the test period

All choices above are in [`configs/final_models.yaml`](../configs/final_models.yaml). That file was committed before any test or later row was scored, together with the evaluation settings:

- **Capacities:** 100, 500 and 2,000 reviews per day (24 steps), scaled for incomplete days.
- **Intervals:** 1,000 draws of 4-step blocks. Test covers only about 4 days, too few to resample whole days.
- **Costs:** [`configs/costs.yaml`](../configs/costs.yaml). Every value is our own assumption.
- **Target:** LightGBM `with_drain` against the corrected rule baseline decides the proposal's target. LightGBM `without_drain` against the amount-only rule is the same question without the drain signal.
