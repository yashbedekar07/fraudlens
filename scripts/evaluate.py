"""Final evaluation with the frozen choices (P2.4, P2.6, P2.7): `make evaluate`.

    python scripts/evaluate.py

raw CSV -> Parquet (if missing) -> features -> models -> calibration -> test metrics -> model registry -> report.
Nothing is chosen here: every setting comes from configs/final_models.yaml, configs/splits.yaml,
configs/feature_registry.yaml and configs/costs.yaml. Writes docs/evaluation_report.md with its figures,
artifacts/evaluation/metrics.json (identical on every run) and artifacts/registry/.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from fraudlens.data.split import DEFAULT_INPUT, LABEL, Period, SplitConfig, load_config
from fraudlens.eval import bootstrap, capacity, metrics
from fraudlens.eval.cost import CostScenario, load_costs
from fraudlens.features.builder import build_features, load_registry
from fraudlens.models.calibration import RiskCalibrator
from fraudlens.models.final import DEFAULT_FINAL, KINDS, load_final, new_model
from fraudlens.models.registry import DEFAULT_ROOT, ModelBundle, load_model, new_version, save_model
from fraudlens.models.rules import RuleBaseline, reference_rule_score

REPO_ROOT = Path(__file__).resolve().parents[1]
LEAKY_CONFIG = REPO_ROOT / "configs" / "leakage_experiment.yaml"
RULE_COLUMNS = ("type", "amount", "oldbalanceOrg")
RULES = ("rule_baseline", "rule_amount_only")
COLUMNS = ["step", "type", "amount", "oldbalanceOrg", "newbalanceOrig", "nameDest", "oldbalanceDest"]
COLUMNS += ["newbalanceDest", "isFraud", "isFlaggedFraud"]
CURVE_CAPACITIES = [10, 25, 50, 100, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 5000]


@dataclass
class Clock:
    start: float = field(default_factory=time.perf_counter)
    stages: dict[str, float] = field(default_factory=dict)

    def done(self, name: str) -> None:
        now = time.perf_counter()
        self.stages[name] = round(now - self.start - sum(self.stages.values()), 1)
        print(f"[{now - self.start:6.1f}s] {name}", flush=True)


def peak_memory_gb() -> float | None:
    try:
        import resource
    except ImportError:  # Windows
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2, 2)


def load_data(path: Path) -> pd.DataFrame:
    if not path.exists():
        from convert_parquet import RAW_DIR, convert, find_csv

        print(f"{path.name} is missing; converting the raw CSV")
        convert(find_csv(RAW_DIR), path)
    return pd.read_parquet(path, columns=COLUMNS)


# ----------------------------------------------------------------------------- one model on one period
@dataclass
class Scored:
    """Scores of every method for the rows of one period."""

    period: Period
    y: np.ndarray
    amount: np.ndarray
    step: np.ndarray
    raw: dict[str, np.ndarray]
    estimate: dict[str, np.ndarray]  # after calibration
    before: dict[str, np.ndarray]  # model probability before calibration
    alertable: dict[str, np.ndarray]  # only for rules


def evaluate_method(
    s: Scored, name: str, config: dict, costs: dict[str, CostScenario], prevalence: float, draws: np.ndarray
) -> tuple[dict, dict[str, np.ndarray]]:
    """Metrics with 95% intervals, and the cost of each bootstrap draw for paired comparisons."""
    settings = config["evaluation"]
    ids = bootstrap.block_ids(s.step, s.period, settings["bootstrap"]["block_steps"])
    blocks = draws.shape[1]
    ranked = metrics.RankedLabels(s.y, s.raw[name])
    targets = settings["precision_targets"]

    point = ranked.summary(targets)
    drawn = np.array([ranked.summary(targets, counts[ids]) for counts in draws])
    names = ["pr_auc", *(f"recall_at_precision_{int(t * 100)}" for t in targets)]
    out: dict = {n: {"value": point[i], "ci": bootstrap.interval(drawn[:, i])} for i, n in enumerate(names)}
    out["roc_auc"] = metrics.roc_auc(s.y, s.raw[name])
    out["pr_auc_common_prevalence"] = ranked.pr_auc(metrics.weights_for_prevalence(s.y, prevalence))
    if name in s.estimate:
        for label, p in (("before", s.before[name]), ("after", s.estimate[name])):
            out[f"brier_{label}"] = metrics.brier(s.y, p)
            out[f"mean_estimate_{label}"] = float(p.mean())
            out[f"reliability_{label}"] = metrics.reliability_table(s.y, p).to_dict("list")
        squared = bootstrap.block_sums((s.estimate[name] - s.y) ** 2, ids, blocks)
        rows = bootstrap.block_sums(np.ones(len(s.y)), ids, blocks)
        out["brier_after_ci"] = bootstrap.interval((draws @ squared) / (draws @ rows))

    def at_capacity(per_day: int) -> np.ndarray:
        return capacity.select_alerts(s.raw[name], s.amount, s.step, s.period, per_day, s.alertable.get(name))

    fraud = s.y == 1
    out["capacity"], cost_draws = {}, {}
    for per_day in settings["capacities_per_day"]:
        alerts = at_capacity(per_day)
        r = capacity.capacity_result(s.y, s.amount, s.step, alerts, s.period, per_day)
        n_alerts, n_fraud, n_caught, amount_fraud, amount_caught = (
            draws @ bootstrap.block_sums(v, ids, blocks)
            for v in (alerts, fraud, fraud & alerts, s.amount * fraud, s.amount * (fraud & alerts))
        )
        row = r.as_dict()
        row["false_alerts"] = r.false_alerts
        row["precision_ci"] = bootstrap.interval(n_caught / np.maximum(n_alerts, 1))
        row["recall_ci"] = bootstrap.interval(n_caught / n_fraud)
        row["caught_amount_ci"] = bootstrap.interval(amount_caught)
        row["cost"] = {}
        for scenario in costs.values():
            drawn_cost = scenario.cost(amount_fraud - amount_caught, n_alerts - n_caught, n_alerts)
            cost_draws[f"{scenario.name}/{per_day}"] = drawn_cost
            row["cost"][scenario.name] = {
                "value": float(scenario.cost(r.missed_amount, r.false_alerts, r.alerts)),
                "ci": bootstrap.interval(drawn_cost),
            }
        out["capacity"][str(per_day)] = row
    curve = [capacity.capacity_result(s.y, s.amount, s.step, at_capacity(k), s.period, k) for k in CURVE_CAPACITIES]
    out["cost_curve"] = {
        scenario.name: [float(scenario.cost(r.missed_amount, r.false_alerts, r.alerts)) for r in curve]
        for scenario in costs.values()
    }
    return out, cost_draws


def queue_check(s: Scored, name: str, capacities: list[int]) -> dict:
    """How the queue would change if it were ordered by the calibrated estimate. For information only: the queue is
    always ordered by the raw score, because calibration can give many rows the same value."""
    out: dict = {"rows": len(s.y), "distinct_raw": len(np.unique(s.raw[name]))}
    out["distinct_estimate"] = len(np.unique(s.estimate[name]))
    for per_day in capacities:
        by_raw, by_estimate = (
            capacity.select_alerts(score[name], s.amount, s.step, s.period, per_day) for score in (s.raw, s.estimate)
        )
        out[str(per_day)] = {
            "recall_raw": float(by_raw[s.y == 1].mean()),
            "recall_estimate": float(by_estimate[s.y == 1].mean()),
            "alerts_that_differ": int((by_raw & ~by_estimate).sum()),
        }
    return out


def compare_cost(a: str, b: str, results: dict, draws: dict) -> list[dict]:
    """Cost of a minus cost of b at every capacity and review-cost case; below 0 means a is cheaper."""
    rows = []
    for key in draws[a]:
        scenario, per_day = key.split("/")
        cost_a, cost_b = (results[m]["capacity"][per_day]["cost"][scenario] for m in (a, b))
        rows.append(
            {
                "model": a,
                "baseline": b,
                "review_cost": scenario,
                "per_day": int(per_day),
                "cost": cost_a["value"],
                "baseline_cost": cost_b["value"],
                "difference": cost_a["value"] - cost_b["value"],
                "difference_ci": bootstrap.interval(draws[a][key] - draws[b][key]),
                "intervals_overlap": not (cost_a["ci"][1] < cost_b["ci"][0] or cost_b["ci"][1] < cost_a["ci"][0]),
            }
        )
    return rows


# ----------------------------------------------------------------------------- the whole run
def run(
    df: pd.DataFrame,
    config: dict,
    split: SplitConfig,
    costs: dict[str, CostScenario],
    registry_root: Path,
    clock: Clock,
) -> dict:
    """Train on train, calibrate on calibration, then score test and later."""
    periods = {p.name: p for p in split.periods}
    step = df["step"].to_numpy()
    masks = {name: (step >= p.start) & (step <= p.end) for name, p in periods.items()}
    y, amount = df[LABEL].to_numpy().astype("int8"), df["amount"].to_numpy()
    sets = {name: list(load_registry().feature_sets[name]) for name in config["feature_sets"]}
    X = build_features(df, list(dict.fromkeys(c for columns in sets.values() for c in columns))).X
    leaky = yaml.safe_load(LEAKY_CONFIG.read_text(encoding="utf-8"))["extra_features"]
    masked = df[leaky]
    df = df[[*RULE_COLUMNS, "step", LABEL, "isFlaggedFraud"]]
    clock.done("features")

    train, cal = masks["train"], masks["calibration"]
    bundles = {}
    for name, columns, use_balance in zip(RULES, (RULE_COLUMNS, RULE_COLUMNS[:2]), (True, False), strict=True):
        rule = RuleBaseline(float(config[name]["amount_threshold"]), use_balance)
        bundles[name] = ModelBundle(name, columns, rule)
    for kind in KINDS:
        for set_name, columns in sets.items():
            model = new_model(kind, config).fit(X.loc[train, columns], y[train])
            calibrator = RiskCalibrator(config["calibration"][kind][set_name])
            calibrator.fit(model.raw_score(X.loc[cal, columns]), y[cal], step[cal], split)
            name = f"{kind}_{set_name}"
            bundles[name] = ModelBundle(name, tuple(columns), model, calibrator)
            clock.done(f"train {name}")

    settings = config["evaluation"]
    prevalence = float(y[cal].mean())
    results: dict = {"periods": {}, "class_balance": metrics.class_balance(df, split).to_dict("index")}
    reference = "isFlaggedFraud"
    for period_name in ("calibration", "test", "later"):
        m, period = masks[period_name], periods[period_name]
        rows = df[m]
        s = Scored(period, y[m], amount[m], step[m], {}, {}, {}, {})
        for name, b in bundles.items():
            s.raw[name] = b.raw_score(rows if b.calibrator is None else X[m])
            if b.calibrator is not None:
                s.before[name] = b.model.probability(X.loc[m, list(b.features)])
                s.estimate[name] = b.calibrator.estimate(s.raw[name])
        s.raw[reference] = reference_rule_score(rows)
        for name in (*RULES, reference):
            s.alertable[name] = s.raw[name] > 0
        boot = settings["bootstrap"]
        draws = bootstrap.draw_blocks(period, boot["block_steps"], boot["draws"], config["seed"])
        methods, cost_draws = {}, {}
        for name in s.raw:
            methods[name], cost_draws[name] = evaluate_method(s, name, config, costs, prevalence, draws)
        comparison = [row for a, b in settings["comparisons"] for row in compare_cost(a, b, methods, cost_draws)]
        results["periods"][period_name] = {"methods": methods, "comparisons": comparison}
        if period_name == "test":
            results["queue_check"] = {n: queue_check(s, n, settings["capacities_per_day"]) for n in s.estimate}
            results["rule_flags"] = {
                n: {"rows": len(s.y), "flagged": int(s.alertable[n].sum())} for n in (*RULES, reference)
            }
            results["pr_curves"] = {name: thin_curve(s.y, s.raw[name]) for name in bundles}
        clock.done(f"evaluate {period_name}")

    results["rule_threshold"] = float(config["rule_baseline"]["amount_threshold"])
    results["leakage"] = []
    test = masks["test"]
    X_leaky = X.assign(**{c: masked[c].to_numpy() for c in leaky})
    for kind in KINDS:
        for set_name, columns in sets.items():
            model = new_model(kind, config).fit(X_leaky.loc[train, [*columns, *leaky]], y[train])
            score = metrics.RankedLabels(y[test], model.raw_score(X_leaky.loc[test, [*columns, *leaky]]))
            clean = results["periods"]["test"]["methods"][f"{kind}_{set_name}"]["pr_auc"]["value"]
            results["leakage"].append(
                {"model": kind, "feature_set": set_name, "clean_pr_auc": clean, "leaky_pr_auc": score.pr_auc()}
            )
            clock.done(f"leakage experiment {kind}_{set_name}")

    version = new_version()
    train_period = periods["train"]
    for name, b in bundles.items():
        summary = {p: strip(results["periods"][p]["methods"][name]) for p in results["periods"]}
        steps = (train_period.start, train_period.end)
        save_model(b, version=version, split=split, training_steps=steps, metrics=summary, root=registry_root)
        loaded, _ = load_model(name, version, registry_root)
        sample = df[test].head(500) if b.calibrator is None else X[test].head(500)
        if not np.array_equal(loaded.raw_score(sample), b.raw_score(sample)):
            raise RuntimeError(f"{name}: the registered model gives other scores than the trained one")
    results["registry_version"] = version
    clock.done("model registry")
    return results


def strip(method: dict) -> dict:
    """Metrics without the long tables that only the figures need."""
    return {k: v for k, v in method.items() if k != "cost_curve" and not k.startswith("reliability")}


def thin_curve(y: np.ndarray, score: np.ndarray, points: int = 400) -> dict[str, list[float]]:
    precision, recall = metrics.RankedLabels(y, score).curve()
    keep = np.unique(np.searchsorted(recall, np.linspace(0, 1, points)).clip(0, len(recall) - 1))
    return {"precision": precision[keep].tolist(), "recall": recall[keep].tolist()}


def main(argv: list[str] | None = None) -> int:
    from evaluation_report import write_report

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--config", type=Path, default=DEFAULT_FINAL)
    parser.add_argument("--registry", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--artifacts", type=Path, default=REPO_ROOT / "artifacts" / "evaluation")
    parser.add_argument("--report", type=Path, default=REPO_ROOT / "docs" / "evaluation_report.md")
    args = parser.parse_args(argv)
    clock = Clock()
    config, split, costs = load_final(args.config), load_config(), load_costs()
    df = load_data(args.input)
    clock.done("load data")
    results = run(df, config, split, costs, args.registry, clock)
    version = results.pop("registry_version")
    args.artifacts.mkdir(parents=True, exist_ok=True)
    text = json.dumps(results, indent=1, sort_keys=True, allow_nan=False)
    (args.artifacts / "metrics.json").write_text(text, encoding="utf-8")
    write_report(results, config, costs, args.report, figures=args.report.parent / "figures" / "evaluation")
    clock.done("report")
    info = {
        "seconds": round(time.perf_counter() - clock.start, 1),
        "peak_memory_gb": peak_memory_gb(),
        "stages": clock.stages,
        "registry_version": version,
    }
    (args.artifacts / "run.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    with open(args.report, "a", encoding="utf-8", newline="\n") as f:
        memory = "not measured on Windows" if info["peak_memory_gb"] is None else f"{info['peak_memory_gb']} GB"
        f.write(
            "\n## Run time and memory\n\n"
            f"This run took **{info['seconds'] / 60:.1f} minutes** with a peak memory of **{memory}** "
            "(CPU only, starting from the Parquet file). The proposal's limit is 15 minutes and 8 GB. "
            "These two numbers differ a little between runs; all others do not.\n"
        )
    print(f"report: {args.report}\nregistry version: {version}\n{json.dumps(info)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
