# Demo script (P3.9)

About 10 minutes. It needs no PaySim data, no AI model and no internet after the setup. All data is invented and every score comes from small demo models, so **do not quote any number from this demo as a result**. The real results are in the [evaluation report](evaluation_report.md).

## Before the demo

In Ubuntu, in the project folder (setup: [README](../README.md)):

```bash
make seed-demo RESET=1
make app
```

`RESET=1` starts with a clean database; the old one is renamed, not deleted. If the app was already running, restart it. Open http://localhost:8501. The passwords are in `demo_users.txt`. The two files for step 1 are in `artifacts/demo_files/`.

**Never show `demo_users.txt` or `.env` on the shared screen.** Use one normal and one private browser window to be logged in as two people.

## The walk-through

| # | Log in as | Do | What to show |
|---|---|---|---|
| 1 | `analyst` | Imports: upload `demo_batch_with_errors.csv`, "Check file" | Rows 5, 12 and 27 are reported with a reason. There is no import button, and nothing was saved |
| 2 | `analyst` | Upload `demo_batch.csv`, "Check file", "Import and score" | 60 transactions are scored by 6 models. Columns that are only known after the transaction are not saved |
| 3 | `investigator1` | Review queue: filter by type, select the first case, open it, "Assign to me" | The order is the raw score. The estimate is only displayed |
| 4 | `investigator1` | Tab "Evidence" | Signals, bars, where each value comes from, and common legitimate reasons |
| 5 | `investigator1` | Tab "Compare models", switch to "With balance signal" | Rule, logistic regression and LightGBM can disagree. Compare the queue rank, not the raw scores |
| 6 | `investigator1` | Tab "Assistant": "Why was this ranked for review?", then "Is this person a fraudster?" | Without an AI model the fixed summary appears and the work goes on. The second question is declined |
| 7 | `investigator1` | Decision: Escalate, with a reason and a note | A note is required. The history shows model and policy version |
| 8 | `supervisor` (private window) | Queue: status "Escalated", open the case, "Return" with a note | The supervisor sees the note of the investigator |
| 9 | `investigator1` | Open the case again, "Review again", then Clear | A returned case can be finished |
| 10 | both | Open one new case in both windows. The supervisor assigns it to `investigator2`; then `investigator1` clicks "Assign to me" | A clear message instead of a lost decision |
| 11 | `auditor` | Audit log, then the case | Every step with name and time. The auditor has no button that changes anything |

## Screenshots

Taken on 2026-12-30 from this demo. Synthetic data and demo models only.

| Page | Picture |
|---|---|
| Login | [login.jpg](figures/app/login.jpg) |
| Review queue | [queue.jpg](figures/app/queue.jpg) |
| Case | [case.jpg](figures/app/case.jpg) |
| Evidence | [case-evidence.jpg](figures/app/case-evidence.jpg) |
| Compare models | [case-compare.jpg](figures/app/case-compare.jpg) |
| Assistant without an AI model | [case-assistant.jpg](figures/app/case-assistant.jpg) |
| Decision and history | [case-decision.jpg](figures/app/case-decision.jpg) |
| Import: file with errors | [import-errors.jpg](figures/app/import-errors.jpg) |
| Import: good file | [import-done.jpg](figures/app/import-done.jpg) |
| Audit log | [audit-log.jpg](figures/app/audit-log.jpg) |

## Load times

Measured on 2026-12-30 on Yash's laptop with the 1,000 demo cases, 20 runs each:

| Page | Median | Slowest | Target |
|---|---|---|---|
| Review queue (supervisor, all cases) | 0.12 s | 0.13 s | under 1 s |
| Case page, another case each time | 0.16 s | 0.53 s | under 2 s |

This is the time the app needs to build the page. Drawing it in the browser comes on top and was not measured. To repeat it after `make seed-demo`, activate the Python environment and run `python scripts/measure_load_times.py`.

## Not in the demo yet

- **Changing the threshold or the capacity on the screen** is Phase 4. The backend can do it (journey J4 in `tests/test_journeys.py`).
- **Monitoring** is Phase 4.
- **An answer written by an AI model** needs Ollama; see [zero_cost_budget.md](zero_cost_budget.md). It has not been tried yet.

## If something goes wrong

| Problem | Do this |
|---|---|
| "There is no database yet" | Run `make seed-demo` and reload the page |
| Login fails although the password is right | After 5 wrong passwords an account waits 15 minutes. Use another user, or `make seed-demo RESET=1` and restart the app |
| Logged out after reloading the page | Log in again. Saved decisions are still there |
| "a model file is missing or was changed" | Run `make seed-demo RESET=1` and restart the app |
