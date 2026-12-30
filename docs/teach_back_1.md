# Teach-back 1: ten questions with answers

For the teach-back before v0.2. Every member should be able to answer every question in their own words, also for parts they did not build. Two questions per area.

**How to use it:** one person asks, another explains without reading, and shows the place in the code or on the screen. Write the date, who explained what, and what was unclear into [PROGRESS.md](../PROGRESS.md). The answers here are short on purpose; the links have the details.

## Data

### 1. Why is the data split by time and not at random?

In real use a model learns from the past and scores the future. A random split would put transactions from the same hour into both training and test, so the test would look better than real life. We train on steps 1 to 400, calibrate on 401 to 500, test on 501 to 600 and keep 601 to 743 to look at drift. One step is one hour.

*Show:* `configs/splits.yaml`, [split.md](split.md)

### 2. What is leakage, and how do we stop it?

Leakage means that a model sees something that is not known at the moment of scoring, for example the balance **after** the transaction. Such a model looks excellent and is useless. Every column has a label in the feature registry: known before, known only after, a reference rule, or the answer itself. The builder refuses everything that is not known before, and tests check that no feature uses the same or a later step. In our experiment, adding the later balances raised the PR-AUC of LightGBM from 0.610 to 0.818. That gain is not real.

*Show:* `configs/feature_registry.yaml`, `tests/test_leakage.py`, [features.md](features.md)

## Models

### 3. Why does everything exist twice, with and without the balance signal?

In PaySim almost every fraud takes exactly the whole balance of the account (97.6%). A model that sees this finds nearly all fraud, but it has mostly learned a habit of the simulator. Real fraud is not this tidy. So we also train without that signal, and compare each model only with a rule that may use the same information. The app uses LightGBM without the balance signal.

*Show:* [evaluation_report.md](evaluation_report.md), the tab "Compare models"

### 4. Did LightGBM beat the simple rule?

It depends, and we say so. Our target was a lower expected cost than the rule at 100, 500 and 2,000 reviews per day. **With** the balance signal the target is **not met**: at 100 per day the rule costs less (290 against 371 million), because it checks the largest amounts first. **Without** the balance signal LightGBM costs less than its rule at all three capacities, although at 100 per day the difference is not clear. All costs are based on our own assumptions.

*Show:* [evaluation_report.md](evaluation_report.md), `configs/costs.yaml`

### 5. What is the difference between the raw score and the simulated risk estimate?

The raw score only gives an order; the queue uses it. The estimate is the score after calibration, so that among cases with 10% about one in ten should be fraud **in this simulated data**. It is only displayed, because calibration can give many cases the same value and would lose the order. Raw scores of two models cannot be compared, so the screen shows the queue rank for each model. Neither number says that a person did something wrong.

*Show:* `src/fraudlens/models/calibration.py`, the tab "Compare models"

## Backend

### 6. What happens when a file is imported?

Every row is checked first. If one row is bad, nothing is saved, and the report names every bad row with a reason. Then account IDs are replaced by a keyed hash, and the label and the later balances are dropped. The features are built, six models score every transaction, and the scores and explanations are saved with the model version. At the end the best-ranked transactions of each day become cases. It is one database transaction: all or nothing.

*Show:* `src/fraudlens/ingest/validation.py`, `src/fraudlens/scoring/pipeline.py`

### 7. How do we know that nobody changed a decision later, and what if two people decide at once?

Database triggers refuse to change or delete rows in the decisions and the audit log. A correction is a new row that points to the old one, and both stay visible. For two people at once, every case has a version number. A change must name the version the person saw. If the case has changed since, the second person gets a clear message and their note back, and nothing is lost.

*Show:* `src/fraudlens/db/migrations/versions/0001_first_schema.py`, `src/fraudlens/services/decisions.py`

## Screens

### 8. Is hiding a button enough to protect a function?

No. Buttons are only hidden to keep the screen simple. Every service function reads the user from the database again and checks the role before it does anything. A test calls every function as every role. Screen code contains no SQL and no role checks, and a test fails if someone adds them.

*Show:* `service` in `src/fraudlens/services/access.py`, `tests/test_services.py`, `tests/test_ui_safety.py`

## Assistant

### 9. How do we keep the assistant from accusing someone or inventing things?

It only gets the saved evidence of the open case, without accounts, names or notes. Its four tools can only look things up in that evidence, so it cannot change anything. Every answer is checked: no accusation, no advice on what to decide, no number or feature that is not in the evidence. A blocked answer is replaced by a fixed summary. "Is this person a fraudster?" is declined politely without asking the model. The limit: the check looks at words and numbers, not at meaning, so an answer can still be wrong.

*Show:* `src/fraudlens/llm/guard.py`, `tests/test_guard.py`

### 10. What happens without an AI model, and what have we not tested?

By default no AI model is used (`LLM_PROVIDER=none`). The assistant then shows a fixed summary made from the same evidence, and everything else works the same. That is also how the online demo runs. We have **not** tested a real language model yet: speed, tool use and the share of blocked answers are unknown until the benchmark (#17) has run on our laptops.

*Show:* `template` in `src/fraudlens/llm/assistant.py`, [zero_cost_budget.md](zero_cost_budget.md)

## Record

| Question | Explained by | Date | Unclear, to repeat |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |
| 9 | | | |
| 10 | | | |
