# Temporal split (P1.3)

Issue [#6](https://github.com/yashbedekar07/fraudlens/issues/6). The split is defined in [`configs/splits.yaml`](../configs/splits.yaml) and applied by [`src/fraudlens/data/split.py`](../src/fraudlens/data/split.py):

```
make split          # Windows: .\make.ps1 split
```

This reads `data/processed/paysim.parquet` and writes `data/processed/{train,calibration,test,later}.parquet`. Those files are git-ignored and are never committed. All data is synthetic (PaySim): every number below describes the simulator, not real people.

## Periods

`step` is one simulated hour (1-743, about 31 days). Rows are assigned by `step` only, keep their original order and are never shuffled or sampled.

| period | steps | rows | fraud | fraud_rate | fraud rate in TRANSFER + CASH_OUT | used for |
|---|---|---|---|---|---|---|
| train | 1-400 | 5,787,030 | 4,477 | 0.077% | 0.18% | fitting models |
| calibration | 401-500 | 274,777 | 1,084 | 0.395% | 0.93% | thresholds and score calibration |
| test | 501-600 | 197,240 | 1,052 | 0.533% | 1.30% | final evaluation only |
| later | 601-743 | 103,573 | 1,600 | 1.545% | 3.67% | monitoring / drift snapshots |
| **total** | 1-743 | 6,362,620 | 8,213 | 0.129% | 0.30% | |

Computed with `split.py` on the full PaySim file (6,362,620 rows, steps 1-743). The rows add up to the full dataset and the counts match the EDA report ([eda.md §3](eda.md#3-fraud-over-time)).

**Fraud target.** The calibration and test periods each need at least 300 frauds (`min_period_fraud` in the config). Both clear it with margin: 1,084 and 1,052. `make split` exits with an error if a later config or dataset falls below the target.

## Why these boundaries

1. **They are the proposal's periods (§6.3), checked against the data.** The proposal marked them as an assumption to fix after the EDA. The EDA shows they work, so P1.3 keeps them instead of tuning boundaries to the data.
2. **Enough frauds where they are needed.** Calibration and test each hold more than 1,000 frauds, over three times the 300 target. That is enough to estimate precision and recall at review-capacity thresholds with useful confidence intervals.
3. **Train is as large and as early as possible.** Steps 1-400 hold 91% of rows and 55% of frauds. Everything the model learns comes strictly before anything it is calibrated or tested on.
4. **Moving the boundaries does not remove the shift; it only moves frauds between periods.** Checked on the full data:

   | train ends | calibration | test | train frauds | calibration frauds | test frauds |
   |---|---|---|---|---|---|
   | **400 (chosen)** | **401-500** | **501-600** | **4,477** | **1,084** | **1,052** |
   | 350 | 351-450 | 451-550 | 3,901 | 1,156 | 1,008 |
   | 450 | 451-550 | 551-650 | 5,057 | 1,008 | 1,126 |
   | 500 | 501-600 | 601-700 | 5,561 | 1,052 | 1,110 |

   Every option clears 300 frauds per period. Later boundaries add train frauds but give a test period with fewer rows and an even higher fraud rate. Earlier ones shrink train. None removes the prevalence shift, so the simplest, pre-registered option wins.
5. **Equal 100-step (about 4-day) calibration and test windows.** Equal windows keep the two periods comparable. Both contain every hour of the day several times over, so the hour-of-day effect (EDA §3) is represented in each.
6. **`later` keeps the rest (601-743) out of model selection.** It is never used to choose a model or threshold. It is reported separately as a monitoring snapshot of what happens when the fraud rate keeps rising.

## Prevalence shift and how it is handled

The fraud rate rises over time: 0.077% in train, 0.395% in calibration (about 5x), 0.533% in test (about 7x) and 1.545% in later (about 20x). The EDA explains why: in PaySim, legitimate volume falls sharply after about step 400 while fraud volume stays roughly flat per day. The shift is a property of the simulator, not a mistake in the split, so it is handled as follows:

- **Thresholds are chosen on calibration only.** Score calibration (for example Platt or isotonic) and every operating threshold (fixed precision, fixed review capacity) are fitted on the calibration period, never on train. Train's 0.077% prevalence would give badly placed thresholds for the later periods.
- **Test is used only for final evaluation.** Test is run once per candidate that has already been chosen. Its results are never used to pick features, hyperparameters or thresholds. If something is changed after seeing test, the change and the reason go in `PROGRESS.md`.
- **Results are reported per period.** Every metric table shows train, calibration, test and later separately, with each period's prevalence next to it. Precision and PR-AUC depend on prevalence, so they are also given as recall at fixed review capacity and as PR-AUC weighted to one common fraud rate (P2.6). Numbers from periods with different prevalence are never pooled into one headline figure.
- **Later is a drift check, not a second test set.** A drop from test to later is reported as monitoring evidence, not used to retune the model.

## What the code guarantees

`split.py` raises `SplitConfigError` with a clear message, and writes nothing, if:

- the periods overlap, leave a gap, are out of time order, have `start > end`, non-integer bounds, or duplicate or empty names;
- `min_period_fraud` names a period that does not exist, or has a negative value;
- any row's `step` is missing or falls outside the configured range. PaySim's last step is 743, so a row at step 744 or step 0 fails instead of being dropped silently.

The same config always gives the same split, because there is no randomness. The tests in `tests/test_split.py` check these rules on the synthetic fixture only. CI never sees the real data.
