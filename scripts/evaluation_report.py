"""Write docs/evaluation_report.md and its figures from the results of scripts/evaluate.py."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from fraudlens.eval.cost import CostScenario  # noqa: E402

LABELS = {
    "rule_baseline": "Rule baseline (whole balance, then amount)",
    "rule_amount_only": "Rule, amount only",
    "isFlaggedFraud": "PaySim's own rule (reference)",
    "logistic_with_drain": "Logistic regression, with_drain",
    "logistic_without_drain": "Logistic regression, without_drain",
    "lightgbm_with_drain": "LightGBM, with_drain",
    "lightgbm_without_drain": "LightGBM, without_drain",
}
COLORS = {
    "rule_baseline": "#111827",
    "rule_amount_only": "#9ca3af",
    "logistic_with_drain": "#1d4ed8",
    "logistic_without_drain": "#7dadf5",
    "lightgbm_with_drain": "#c2410c",
    "lightgbm_without_drain": "#f0a35e",
}
MODELS = [m for m in COLORS if not m.startswith("rule_")]


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def with_ci(entry: dict, digits: int = 3) -> str:
    low, high = entry["ci"]
    return f"{entry['value']:.{digits}f} ({low:.{digits}f}–{high:.{digits}f})"


def millions(x: float) -> str:
    return f"{x / 1e6:,.1f}"


def share(x: float) -> str:
    return f"{x:.1%}"


# ----------------------------------------------------------------------------- figures
def _save(fig, folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(folder / name, dpi=110, bbox_inches="tight", metadata={"Software": None})
    plt.close(fig)


def _clean(ax, title: str, x: str, y: str) -> None:
    ax.set_title(title, fontsize=11)
    ax.set_xlabel(x)
    ax.set_ylabel(y)
    ax.grid(alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)


def _legend(fig, ax) -> None:
    """Below the plot, so it never covers a line."""
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0), ncols=3, frameon=False, fontsize=8)


def draw_figures(results: dict, costs: dict[str, CostScenario], folder: Path) -> None:
    from evaluate import CURVE_CAPACITIES

    test = results["periods"]["test"]["methods"]
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for name, color in COLORS.items():
        curve = results["pr_curves"][name]
        ax.plot(curve["recall"], curve["precision"], color=color, lw=2, label=LABELS[name])
    _clean(ax, "Precision and recall on the test period (simulated data)", "Recall", "Precision")
    _legend(fig, ax)
    _save(fig, folder, "pr_curves_test.png")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), sharey=True)
    for ax, when in zip(axes, ("before", "after"), strict=True):
        ax.plot([1e-4, 1], [1e-4, 1], color="#9ca3af", ls="--", lw=1, label="perfect")
        for name in MODELS:
            r = test[name][f"reliability_{when}"]
            # Zero cannot be drawn on a log scale, so it is shown at the lower edge.
            x, y = ([max(v, 1e-4) for v in r[k]] for k in ("estimate", "fraud_share"))
            ax.plot(x, y, "o-", ms=4, color=COLORS[name], label=LABELS[name])
        ax.set_xscale("log")
        ax.set_yscale("log")
        _clean(ax, f"{when.capitalize()} calibration", "Mean estimate in the group", "Share that is fraud")
    axes[1].set_xlabel("Mean simulated risk estimate in the group")
    _legend(fig, axes[0])
    _save(fig, folder, "reliability_test.png")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), sharey=True)
    for ax, scenario in zip(axes, costs.values(), strict=True):
        for name, color in COLORS.items():
            values = [v / 1e6 for v in test[name]["cost_curve"][scenario.name]]
            best = values.index(min(values))
            ax.plot(CURVE_CAPACITIES, values, color=color, lw=2, label=LABELS[name])
            ax.plot(CURVE_CAPACITIES[best], values[best], "o", ms=7, color=color)
        ax.set_xscale("log")
        title = f"{scenario.name.capitalize()} review cost ({scenario.review:g} per alert)"
        _clean(ax, title, "Reviews per day (dot = lowest cost)", "Expected cost (millions)")
    _legend(fig, axes[0])
    _save(fig, folder, "cost_curves_test.png")


# ----------------------------------------------------------------------------- report
def write_report(results: dict, config: dict, costs: dict[str, CostScenario], path: Path, figures: Path) -> None:
    draw_figures(results, costs, figures)
    fig = figures.relative_to(path.parent).as_posix()
    test, later = (results["periods"][p]["methods"] for p in ("test", "later"))
    capacities = [str(c) for c in config["evaluation"]["capacities_per_day"]]
    boot = config["evaluation"]["bootstrap"]
    balance = results["class_balance"]
    fraud_amount = test["rule_baseline"]["capacity"][capacities[0]]["fraud_amount"]
    parts = [
        "# Evaluation report (v0.1)",
        "Generated by `make evaluate`; do not edit by hand. All data is synthetic (PaySim): the numbers describe a "
        "simulator, not real people. Scores are **simulated risk estimates**, not allegations. The settings were "
        "chosen on train and calibration only and frozen in [`configs/final_models.yaml`](../configs/final_models."
        "yaml) before the test period was scored; the choices are explained in [model_selection.md]"
        "(model_selection.md).",
        "## Summary",
        summary(results, capacities, list(costs)),
        "## Class balance",
        table(
            ["period", "steps", "rows", "fraud", "fraud rate"],
            [
                [p, b["steps"], f"{b['rows']:,}", f"{b['fraud']:,}", f"{b['fraud_rate']:.3%}"]
                for p, b in balance.items()
            ],
        ),
        "Precision and PR-AUC rise when fraud is more common, so values from different periods must not be compared "
        'directly. The column "PR-AUC at calibration fraud rate" below removes that effect by weighting.',
        "## Ranking quality on test",
        ranking_table(test),
        f"In brackets: 95% bootstrap interval. ROC-AUC is a secondary number: with {balance['test']['fraud_rate']:.2%} "
        "fraud it looks good even for weak models.",
        f"![Precision-recall curves on test]({fig}/pr_curves_test.png)",
        "## How the review queue is ordered",
        queue_text(results, capacities),
        "## Results at three review capacities (test)",
        f"Each day (24 steps) the *k* highest-ranked transactions are reviewed. Test starts 4 hours before the end of "
        f'a day, so that day gets 4/24 of the capacity. "Best possible" is the recall of a perfect ranking. Amounts '
        f"are in millions of PaySim units; the test period contains {millions(fraud_amount)} million of fraud.",
        *[capacity_table(test, c) for c in capacities],
        "## Expected cost",
        cost_text(costs),
        *[cost_table(test, capacities, s) for s in costs],
        f"![Expected cost by capacity]({fig}/cost_curves_test.png)",
        "## Target: does LightGBM beat the rules?",
        target_text(results),
        "## Calibration",
        calibration_text(results, config),
        f"![Reliability before and after calibration]({fig}/reliability_test.png)",
        "## Leakage experiment",
        leakage_text(results),
        "## Later period (drift check)",
        "Steps 601-743 were never used for any choice. This is not a second test set; it shows what happens when the "
        f"fraud rate keeps rising ({balance['later']['fraud_rate']:.2%}).",
        later_table(results),
        *[capacity_table(later, c) for c in capacities[1:2]],
        "## Limitations",
        limitations(boot),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n\n".join(parts) + "\n", encoding="utf-8", newline="\n")


SIDES = {
    "with_drain": ("rule_baseline", "logistic_with_drain", "lightgbm_with_drain"),
    "without_drain": ("rule_amount_only", "logistic_without_drain", "lightgbm_without_drain"),
}


def side_by_side(methods: dict, capacities: list[str], scenarios: list[str]) -> str:
    """Both feature sets next to each other, each with the rule that uses the same information."""
    names = [name for side in SIDES.values() for name in side]
    rows = [["PR-AUC", *(f"{methods[n]['pr_auc']['value']:.3f}" for n in names)]]
    for label, key in (("recall", "recall"), ("precision", "precision")):
        for c in capacities:
            rows.append([f"{label}, {int(c):,}/day", *(share(methods[n]["capacity"][c][key]) for n in names)])
    for c in capacities:
        cells = (methods[n]["capacity"][c] for n in names)
        rows.append(
            [f"fraud amount caught, {int(c):,}/day", *(share(r["caught_amount"] / r["fraud_amount"]) for r in cells)]
        )
    for scenario in scenarios:
        for c in capacities:
            cells = (methods[n]["capacity"][c]["cost"][scenario]["value"] for n in names)
            rows.append(
                [f"cost in millions, {scenario} review cost, {int(c):,}/day", *(f"{v / 1e6:,.1f}" for v in cells)]
            )
    header = ["test period"]
    header += ["**with_drain:** rule (whole balance, then amount)", "logistic regression", "LightGBM"]
    header += ["**without_drain:** rule (amount only)", "logistic regression", "LightGBM"]
    return table(header, rows)


def summary(results: dict, capacities: list[str], scenarios: list[str]) -> str:
    test = results["periods"]["test"]["methods"]
    best = ", ".join(
        f"{share(test['rule_baseline']['capacity'][c]['best_recall'])} at {int(c):,}/day" for c in capacities
    )
    return (
        "Left: methods that may look at the origin balance. Right: methods that may not. Each side has the rule that "
        "uses the same information, so compare **inside** a side.\n\n"
        + side_by_side(test, capacities, scenarios)
        + f"\n\nBest possible recall: {best}.\n\n"
        + target_verdict(results)
    )


def queue_text(results: dict, capacities: list[str]) -> str:
    rows = []
    for name in MODELS:
        q = results["queue_check"][name]
        cells = [
            f"{share(q[c]['recall_raw'])} / {share(q[c]['recall_estimate'])} ({q[c]['alerts_that_differ']:,})"
            for c in capacities
        ]
        rows.append([LABELS[name], f"{q['distinct_raw']:,}", f"{q['distinct_estimate']:,}", *cells])
    flags = results["rule_flags"]
    flagged = " and ".join(f"{flags[n]['flagged']:,}" for n in ("rule_baseline", "rule_amount_only"))
    header = ["model", "different raw scores", "different calibrated values"]
    header += [f"recall at {int(c):,}/day: raw / calibrated (alerts that differ)" for c in capacities]
    return (
        "**Every queue in this report is ordered by the raw score.** The calibrated value is only the displayed "
        "simulated risk estimate. Calibration can give many rows the same value; the table shows what would happen "
        "if the queue used it instead (information only).\n\n"
        + table(header, rows)
        + "\n\n**Rules and models get the same number of reviews per day.** With T = "
        f"{results['rule_threshold']:g} the two rules flag {flagged} of {flags['rule_baseline']['rows']:,} test rows, "
        "nearly every TRANSFER and CASH_OUT. That total is not used for any comparison: like the models, a rule only "
        "gets its first *k* rows of each day.\n\n"
        "**Tie-breaks.** All methods: higher score first, then the larger amount, then the earlier row. The rule "
        "baseline's score puts rows that move about the whole balance first and orders each group by amount; the "
        "amount-only rule orders by amount alone. So for the rules only rows with exactly the same amount are tied, "
        "and the earlier row wins."
    )


def ranking_table(methods: dict) -> str:
    rows = []
    for name in LABELS:
        m = methods[name]
        rows.append(
            [
                LABELS[name],
                with_ci(m["pr_auc"]),
                with_ci(m["recall_at_precision_50"]),
                with_ci(m["recall_at_precision_80"]),
                f"{m['pr_auc_common_prevalence']:.3f}",
                f"{m['roc_auc']:.3f}",
            ]
        )
    header = ["method", "PR-AUC", "recall at 50% precision", "recall at 80% precision"]
    return table([*header, "PR-AUC at calibration fraud rate", "ROC-AUC (secondary)"], rows)


def capacity_table(methods: dict, per_day: str) -> str:
    rows = []
    for name in LABELS:
        r = methods[name]["capacity"][per_day]
        precision, recall = ({"value": r[k], "ci": r[f"{k}_ci"]} for k in ("precision", "recall"))
        caught = f"{millions(r['caught_amount'])} ({share(r['caught_amount'] / r['fraud_amount'])})"
        rows.append([LABELS[name], f"{r['alerts']:,}", f"{r['caught']:,}", with_ci(precision), with_ci(recall), caught])
    first = methods["rule_baseline"]["capacity"][per_day]
    title = (
        f"**{int(per_day):,} reviews per day** ({first['capacity']:,} in the period; "
        f"best possible recall {share(first['best_recall'])})"
    )
    return title + "\n\n" + table(["method", "alerts", "frauds caught", "precision", "recall", "caught amount"], rows)


def cost_text(costs: dict[str, CostScenario]) -> str:
    low, high = costs["low"], costs["high"]
    return (
        "`cost = missed fraud amount * share lost + false alerts * cost per false alert + alerts * cost per review`\n\n"
        "**Every unit cost is our own assumption** ([`configs/costs.yaml`](../configs/costs.yaml)): share lost "
        f"{low.missed_fraud_share:.0%}, false alert {low.false_alert:g}, review {low.review:g} (low case) or "
        f"{high.review:g} (high case). PaySim frauds are very large (often more than a million units), so the missed "
        "amount dominates the cost and both cases give a similar order."
    )


def cost_table(methods: dict, capacities: list[str], scenario: str) -> str:
    rows = []
    for name in LABELS:
        cells = []
        for c in capacities:
            e = methods[name]["capacity"][c]["cost"][scenario]
            cells.append(f"{millions(e['value'])} ({millions(e['ci'][0])}–{millions(e['ci'][1])})")
        rows.append([LABELS[name], *cells])
    title = f"**{scenario.capitalize()} review cost**, expected cost on test in millions"
    return title + "\n\n" + table(["method", *(f"{int(c):,}/day" for c in capacities)], rows)


# Our explanation of the results. Written by hand, so read it again if a number in the report changes.
READING = (Path(__file__).parent / "evaluation_reading.md").read_text(encoding="utf-8").strip()


def _target(results: dict, model: str, baseline: str) -> tuple[bool, bool]:
    """(cheaper at every capacity and review cost, separate intervals at two or more capacities in both cases)"""
    rows = [r for r in results["periods"]["test"]["comparisons"] if (r["model"], r["baseline"]) == (model, baseline)]
    cheaper = all(r["difference"] < 0 for r in rows)
    separate = all(
        sum(r["difference"] < 0 and not r["intervals_overlap"] for r in rows if r["review_cost"] == s) >= 2
        for s in {r["review_cost"] for r in rows}
    )
    return cheaper, separate


def target_verdict(results: dict) -> str:
    pairs = (
        ("lightgbm_with_drain", "rule_baseline", "Proposal's target"),
        ("lightgbm_without_drain", "rule_amount_only", "Same question without the drain signal"),
    )
    lines = []
    for model, baseline, label in pairs:
        cheaper, separate = _target(results, model, baseline)
        lines.append(
            f"- **{label}: {'met' if cheaper else 'not met'}.** {LABELS[model]} "
            f'{"has" if cheaper else "does not have"} a lower expected cost than "{LABELS[baseline]}" at all three '
            f"capacities. The stricter part (intervals that do not overlap at two or more capacities) is "
            f"{'met' if separate else 'not met'}."
        )
    return "\n".join(lines)


def target_text(results: dict) -> str:
    rows = []
    for r in results["periods"]["test"]["comparisons"]:
        low, high = r["difference_ci"]
        rows.append(
            [
                LABELS[r["model"]],
                LABELS[r["baseline"]],
                r["review_cost"],
                f"{r['per_day']:,}",
                f"{r['cost'] / 1e6:,.2f}",
                f"{r['baseline_cost'] / 1e6:,.2f}",
                f"{r['difference'] / 1e6:,.3f} ({low / 1e6:,.2f} to {high / 1e6:,.2f})",
                ("yes" if r["difference"] < 0 else "**no**") + (", not clearly" if low < 0 < high else ""),
                "no" if r["intervals_overlap"] else "yes",
            ]
        )
    header = ["model", "compared with", "review cost", "per day", "model cost", "rule cost"]
    header += ["difference (95%)", "cheaper?", "separate intervals?"]
    return (
        target_verdict(results)
        + "\n\nCosts in millions; a negative difference means the model is cheaper. The difference uses the same "
        'bootstrap draws for both methods. "Not clearly" means its interval contains 0. The pairs were fixed in the '
        "frozen config before test was scored.\n\n"
        + READING
        + "\n\n"
        + table(header, rows)
        + "\n\nNothing was retuned after seeing these numbers."
    )


def calibration_text(results: dict, config: dict) -> str:
    test = results["periods"]["test"]["methods"]
    rate = {p: results["class_balance"][p]["fraud_rate"] for p in ("calibration", "test")}
    rows = []
    for name in MODELS:
        kind, set_name = name.split("_", 1)
        m = test[name]
        rows.append(
            [
                LABELS[name],
                config["calibration"][kind][set_name],
                f"{m['brier_before']:.5f}",
                f"{m['brier_after']:.5f} ({m['brier_after_ci'][0]:.5f}–{m['brier_after_ci'][1]:.5f})",
                f"{m['mean_estimate_before']:.3%}",
                f"{m['mean_estimate_after']:.3%}",
            ]
        )
    constant = rate["test"] * (1 - rate["test"])
    header = ["model", "method", "Brier before", "Brier after (95%)", "mean before", "mean after"]
    return (
        table(header, rows)
        + f"\n\nTest, lower Brier is better. Always answering the real test fraud rate would score {constant:.5f}. "
        f"Fraud is more common in test ({rate['test']:.2%}) than in the calibration period "
        f"({rate['calibration']:.2%}), and calibration teaches a model the fraud rate of its own period. So the "
        f'"mean after" column should be compared with {rate["test"]:.3%}: an average below it means the simulated risk '
        "estimates are **too low** for test. The `with_drain` models are hardly affected, because "
        "they separate fraud almost perfectly. The order of the queue is not affected, only the shown value. In real "
        "use the calibrator would need regular refitting on recent reviewed cases. The groups in the figure are "
        "equally wide in log-odds; a point above the dashed line means the estimate was too low. "
        "Some groups in the middle hold very few rows, above all for the `with_drain` models, so single points can lie "
        "far from the line. Shares of 0 are drawn at the lower edge."
    )


def leakage_text(results: dict) -> str:
    rows = [
        [
            LABELS[f"{r['model']}_{r['feature_set']}"],
            f"{r['clean_pr_auc']:.3f}",
            f"{r['leaky_pr_auc']:.3f}",
            f"{r['leaky_pr_auc'] - r['clean_pr_auc']:+.3f}",
        ]
        for r in results["leakage"]
    ]
    return (
        "Both models were trained again with `newbalanceOrig` and `newbalanceDest`, the balances **after** the "
        "transaction. Nobody has these values when a transaction is scored. The setup lives in "
        "[`configs/leakage_experiment.yaml`](../configs/leakage_experiment.yaml), which the normal feature registry, "
        "builder and model registry all refuse.\n\n"
        + table(["model", "PR-AUC on test, clean", "PR-AUC on test, leaky", "change"], rows)
    )


def later_table(results: dict) -> str:
    rows = []
    for name in COLORS:
        cells = [
            f"{results['periods'][p]['methods'][name]['pr_auc_common_prevalence']:.3f}" for p in results["periods"]
        ]
        later = results["periods"]["later"]["methods"][name]
        mean = f"{later['mean_estimate_after']:.2%}" if "mean_estimate_after" in later else "-"
        rows.append([LABELS[name], with_ci(later["pr_auc"]), *cells, mean])
    header = [
        "method",
        "PR-AUC on later",
        *(f"same fraud rate: {p}" for p in results["periods"]),
        "mean estimate, later",
    ]
    return table(header, rows) + (
        '\n\nThe "same fraud rate" columns are PR-AUC weighted to the calibration fraud rate, so they can be compared. '
        "The calibration column is optimistic, because choices were made on that period."
    )


def limitations(boot: dict) -> str:
    return "\n".join(
        [
            "- **Simulated data.** PaySim frauds follow a few fixed habits, above all moving the whole balance. "
            "Results with `with_drain` mostly show that habit; `without_drain` is the more honest view. Neither says "
            "how the models would do on real fraud.",
            "- **The rule baseline is strong because of how PaySim works.** Its frauds empty the whole account in one "
            "transaction. Real fraud often does not, so a rule like this, and every model that uses `drains_account`, "
            "would probably do much worse on real data.",
            "- **The amount threshold adds nothing.** The best T on train was the lowest value tried (100), so the "
            "threshold filters out almost nothing. The rule is really an order: whole balance moved first, then "
            "larger amounts first.",
            "- **Short test period.** Test covers about 4 days. The intervals resample blocks of "
            f"{boot['block_steps']} steps ({boot['draws']:,} draws), not days, because 4 days are too few. Blocks "
            "from the same days are not fully independent, so the intervals are probably too narrow.",
            "- **Alerts are chosen once.** The bootstrap does not rebuild the daily queue in each draw.",
            "- **A day is ranked as a whole.** At a fixed capacity we rank all transactions of a day together, as if "
            "the team worked on them at the end of the day.",
            "- **Assumed costs.** The unit costs are ours. The order of the methods depends mostly on the missed "
            "amount.",
            "- **Fraud becomes more common over time** in PaySim because legitimate traffic drops. In the later period "
            "the simulated risk estimates of the `without_drain` models are too low because of this.",
            "- **One training run per model**, with a fixed seed. The intervals do not include training randomness.",
        ]
    )
