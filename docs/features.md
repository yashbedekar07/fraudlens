# Features and leakage control (P1.4)

Issue [#7](https://github.com/yashbedekar07/fraudlens/issues/7). This page explains which values the models may use, which they may never see, and why. The rules are in [`configs/feature_registry.yaml`](../configs/feature_registry.yaml) and applied by [`src/fraudlens/features/builder.py`](../src/fraudlens/features/builder.py). All data is synthetic (PaySim).

## The idea in one paragraph

A model may only use what is known **at the moment a transaction is scored**. PaySim also contains values that only exist afterwards, such as the balance after the transaction. A model trained on those would look excellent and be useless in practice. This is called leakage. So every column is listed in one file, the registry, with a label saying when it is known. The builder reads that file and stops with an error if anyone asks for a value that is not known in time.

## What each field is

| availability | meaning | fields | can be a feature? |
|---|---|---|---|
| `pre_event` | known when the transaction is scored | step, type, amount, nameOrig, oldbalanceOrg, nameDest, oldbalanceDest and all derived features | yes, except step and the two IDs |
| `post_event` | exists only after the transaction | newbalanceOrig, newbalanceDest | **no, masked** |
| `reference_rule` | output of the simulator's own rule | isFlaggedFraud | **no, masked** |
| `label` | the answer we want to predict | isFraud | **no, masked** |

`step`, `nameOrig` and `nameDest` are known in time but are not model columns. Account IDs would let a model memorise accounts, and `step` would only tell it which period a row is from. They are used to calculate other features.

## The features

| feature | how it is calculated | `with_drain` | `without_drain` |
|---|---|---|---|
| `type` | transaction type | yes | yes |
| `amount` | amount | yes | yes |
| `log_amount` | ln(1 + amount) | yes | yes |
| `oldbalanceDest` | destination balance before | yes | yes |
| `hour_of_day` | step mod 24 | yes | yes |
| `dest_prior_txn_count_24h` | transactions to the same destination in the previous 24 steps | no longer (see below) | no longer |
| `dest_prior_amount_24h` | total amount to the same destination in the previous 24 steps | no longer (see below) | no longer |
| `dest_seen_before` | 1 if the destination received anything in any earlier step | yes | yes |
| `oldbalanceOrg` | origin balance before | yes | no |
| `amount_to_oldbalance_org` | amount / max(oldbalanceOrg, 1) | yes | no |
| `drains_account` | 1 if the amount is the whole origin balance (within 0.01) and above 0 | yes | no |

Every feature keeps its source text from the registry. `build_features(...)` returns the columns together with that text, and `evidence(row)` gives name, value and source for one transaction, ready for the evidence panel.

## Why there are two feature sets

In PaySim, a fraud almost always takes exactly the whole balance. `drains_account` is 1 for 8,018 of 8,213 frauds (97.6%), and for 1 of 2,762,196 legitimate TRANSFER and CASH_OUT rows. The value is known in time, so it is not leakage, but it is a habit of the simulator and real fraud is not this tidy. A model that has it mostly learns that one habit.

`without_drain` shows how good a model is without that shortcut. It leaves out the flag, the ratio and also `oldbalanceOrg`: next to `amount`, the origin balance gives the flag exactly, so keeping it would let the signal back in. Phase 2 reports results for both sets.

The flag is 97.6% here and 97.8% in [eda.md](eda.md) because 16 frauds have amount 0. The EDA counted them as "whole balance moved"; the feature does not, because nothing was moved.

## Destination history

The two history features look at the 24 steps **before** the current one: for a transaction at step 100 they use steps 76 to 99. Transactions in the same step are never used, because we cannot know which came first within an hour.

History is calculated on the full timeline and the data is split into periods afterwards. The first calibration rows (step 401) therefore still see what happened at the end of train, as in real use. Only the past is used, so this is not leakage.

### Coverage

Share of TRANSFER + CASH_OUT rows (the only types with fraud) that have any history. The count and the amount have the same coverage.

| period | rows with history | legitimate | fraud |
|---|---|---|---|
| train | 59.4% | 59.5% | 21.2% |
| calibration | 31.2% | 31.4% | 4.3% |
| test | 4.7% | 4.7% | 1.6% |
| later | 3.0% | 3.1% | 1.0% |
| **all** | **55.7%** | 55.9% | 12.6% |

More than half of the relevant rows have history. **But coverage falls sharply after step 400**, since PaySim has far fewer transactions there. In train, "no recent history" is a hint of fraud. In test, almost every row has no recent history, so a model that leans on that hint can raise false alarms. **Phase 2 checked this on the calibration period and removed both 24-step features from the feature sets**; `dest_seen_before` replaces them ([model_selection.md, section 4](model_selection.md#4-destination-history-p23)). They stay defined in the registry, so the comparison can be repeated.

For comparison, "destination seen in any earlier step" stays stable (train 84.8%, calibration 85.4%, test 84.5%, later 81.9%). It was added as the feature `dest_seen_before` in Phase 2 (P2.2) and is now the only history feature the models use. It also uses strictly earlier steps only, and `tests/test_leakage.py` covers it.

### Left out

- **Origin history:** only 0.02% of rows have an earlier transaction from the same origin in the previous 24 steps, so the feature would be almost always 0.
- **TRANSFER then CASH_OUT:** none of the 4,097 fraudulent TRANSFER destinations is later the origin of a fraudulent CASH_OUT ([eda.md §7](eda.md#7-repeat-accounts)), so it would be empty.

## What the code refuses

- A request for a masked field, an unknown field, an ID or `step` (`FeatureAvailabilityError`).
- A registry that marks a masked field as a feature, calculates a feature from a masked field, has a history window that touches the current step, or puts a drain field into `without_drain` (`RegistryError`).
- Input rows with missing, negative or infinite amounts or balances, or an unknown type.

Each calculation receives only the columns listed as its `inputs`, so it cannot read a masked column by accident.

## Run it

```bash
python -m fraudlens.features.builder    # full PaySim: feature sets and the coverage table above
```

```python
from fraudlens.features.builder import build_periods

parts = build_periods(df, "without_drain")  # df = the full timeline, not one period
parts["train"].X, parts["train"].provenance, parts["train"].evidence(0)
```

## Leakage tests (P1.5)

`tests/test_leakage.py` runs in CI on synthetic data only and checks three things:

1. **Columns.** Both feature sets contain only `pre_event` fields. A request for a masked field always fails, and changing or removing the masked columns changes no feature.
2. **Time.** A Hypothesis property test makes up small transaction tables, changes everything from step *s* onwards, and checks that the history features at step *s* stay exactly the same (300 random cases per run).
3. **Periods.** No step appears in two periods, and the periods are in time order.

To check that the tests work, a temporary copy of the code was broken on purpose on 2026-12-29. Every change was caught:

| deliberate mistake | caught by |
|---|---|
| history counts the current step | time |
| history counts later steps | time |
| masked fields are no longer refused | columns |
| `isFraud` is added to the model columns | columns |
| each period also gets the first step of the next one | periods |

There is no score calibrator yet (P2.5). When it is built, it needs its own check that it never receives test rows; until then the period test covers this.
