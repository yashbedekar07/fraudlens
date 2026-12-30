"""Exploratory data analysis of PaySim (plan step P1.2) -> docs/eda.md + small PNG figures.

    python scripts/eda_report.py                                   # real data (data/processed/paysim.parquet)
    python scripts/eda_report.py --input tests/fixtures/paysim_fixture.csv --out-md /tmp/eda.md --fig-dir /tmp/eda

Reads Parquet or CSV. Everything is computed from the input, so the report can be rebuilt at any
time; the notebook notebooks/01_eda.ipynb reuses the same functions. CI runs this script only on
the synthetic fixture, never on real PaySim data.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from paysim_schema import COLUMNS, invalid_mask  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = REPO_ROOT / "data" / "processed" / "paysim.parquet"
DEFAULT_MD = REPO_ROOT / "docs" / "eda.md"
DEFAULT_FIG_DIR = REPO_ROOT / "docs" / "figures" / "eda"

STEP_SPLIT_PROBE = 400  # the proposal's tentative end of the training period
# Proposal §6.3 periods, marked "[assumption, fix after EDA]"; measured here, decided in P1.3.
PROPOSED_PERIODS = [("train", 1, 400), ("calibration", 401, 500), ("test", 501, 600), ("later snapshots", 601, 743)]
MIN_PERIOD_FRAUD = 300  # P1.3 acceptance target for calibration and test
FLAG_THRESHOLD = 200_000.0
CENT = 0.01

# Prediction-time availability of every raw column (feeds the P1.4 feature registry).
LEAKAGE = [
    ("step", "before", "keep", "Hour of the simulation; known when the transaction arrives. Split key."),
    ("type", "before", "keep", "Transaction type is part of the request."),
    ("amount", "before", "keep", "Requested amount."),
    ("nameOrig", "before", "keep (ID only)", "Pseudonymise; use only for past-only history features."),
    (
        "oldbalanceOrg",
        "before",
        "keep, review",
        "Balance before the transaction. Kaggle warns all balance columns are affected by the simulator cancelling "
        "fraud; see balance section.",
    ),
    ("newbalanceOrig", "after", "MASK", "Origin balance after the transaction: a post-event outcome."),
    ("nameDest", "before", "keep (ID only)", "Pseudonymise; prefix M/C gives merchant vs customer; past-only history."),
    (
        "oldbalanceDest",
        "before",
        "keep, review",
        "Destination balance before; empty for merchants; zero-balance patterns look like simulator artefacts.",
    ),
    ("newbalanceDest", "after", "MASK", "Destination balance after the transaction: a post-event outcome."),
    ("isFraud", "label", "TARGET only", "Ground truth, known only after investigation."),
    (
        "isFlaggedFraud",
        "after",
        "MASK (reference rule)",
        "Output of the simulator's legacy rule, produced by the system after scoring; report as a reference rule, "
        "never a model feature.",
    ),
]


# ----------------------------------------------------------------------------- helpers
def load(path: Path) -> pd.DataFrame:
    df = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
    missing = set(COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"{path} is missing columns: {sorted(missing)}")
    df = df[COLUMNS].copy()
    df["hour"] = df["step"] % 24
    df["day"] = df["step"] // 24
    return df


def rate(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def pct(x: float, digits: int = 2) -> str:
    return f"{100 * x:.{digits}f}%"


def fmt_int(x: float) -> str:
    return f"{int(x):,}"


def md_table(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)


# ----------------------------------------------------------------------------- statistics
def compute_stats(df: pd.DataFrame) -> dict:
    s: dict = {}
    fraud = df["isFraud"] == 1
    n, nf = len(df), int(fraud.sum())
    s["rows"], s["fraud"], s["fraud_rate"] = n, nf, rate(nf, n)
    s["step_min"], s["step_max"] = int(df["step"].min()), int(df["step"].max())
    s["days"] = int(df["day"].nunique())
    invalid = invalid_mask(df)
    s["invalid_rows"] = int(invalid.sum())
    s["invalid_zero_amount_fraud"] = int((invalid & (df["amount"] <= 0) & fraud).sum())

    # fraud by transaction type
    by_type = df.groupby("type").agg(rows=("isFraud", "size"), fraud=("isFraud", "sum")).reset_index()
    by_type["fraud_rate"] = by_type["fraud"] / by_type["rows"]
    by_type["share_of_fraud"] = by_type["fraud"] / max(nf, 1)
    s["by_type"] = by_type.sort_values("rows", ascending=False).reset_index(drop=True)
    s["fraud_types"] = sorted(by_type.loc[by_type["fraud"] > 0, "type"].tolist())
    tc = df["type"].isin(["TRANSFER", "CASH_OUT"])
    s["tc_share_rows"] = rate(tc.sum(), n)
    s["tc_share_fraud"] = rate((tc & fraud).sum(), nf)

    # amounts
    q = [0.5, 0.9, 0.99]
    amt = []
    for label, mask in (("legit", ~fraud), ("fraud", fraud)):
        a = df.loc[mask, "amount"]
        qs = a.quantile(q) if len(a) else pd.Series([0.0] * 3, index=q)
        amt.append(
            {
                "class": label,
                "rows": len(a),
                "median": qs[0.5],
                "p90": qs[0.9],
                "p99": qs[0.99],
                "max": a.max() if len(a) else 0.0,
            }
        )
    s["amounts"] = pd.DataFrame(amt)
    drain = (df["amount"] - df["oldbalanceOrg"]).abs() <= CENT
    legit_tc = ~fraud & tc
    s["drain_fraud"] = rate((drain & fraud).sum(), nf)
    s["drain_legit_tc_count"] = int((drain & legit_tc).sum())
    s["legit_tc_count"] = int(legit_tc.sum())
    s["overdraw_legit_tc"] = rate(((df["amount"] > df["oldbalanceOrg"] + CENT) & legit_tc).sum(), legit_tc.sum())
    s["fraud_at_cap"] = int((fraud & (df["amount"] >= 10_000_000 - CENT)).sum())
    s["fraud_max_amount"] = float(df.loc[fraud, "amount"].max()) if nf else 0.0

    # time
    per_day = df.groupby("day").agg(rows=("isFraud", "size"), fraud=("isFraud", "sum")).reset_index()
    per_day["fraud_rate"] = per_day["fraud"] / per_day["rows"]
    s["per_day"] = per_day
    late = df["step"] > STEP_SPLIT_PROBE
    s["late_share_rows"] = rate(late.sum(), n)
    s["late_share_fraud"] = rate((late & fraud).sum(), nf)
    s["late_fraud_rate"] = rate((late & fraud).sum(), late.sum())
    s["early_fraud_rate"] = rate((~late & fraud).sum(), (~late).sum())
    periods = []
    for name, lo, hi in PROPOSED_PERIODS:
        m = df["step"].between(lo, hi)
        periods.append(
            {
                "period": name,
                "steps": f"{lo}-{hi}",
                "rows": int(m.sum()),
                "fraud": int((m & fraud).sum()),
                "fraud_rate": rate((m & fraud).sum(), m.sum()),
            }
        )
    s["periods"] = pd.DataFrame(periods)
    by_hour = df.groupby("hour").agg(rows=("isFraud", "size"), fraud=("isFraud", "sum")).reset_index()
    by_hour["fraud_rate"] = by_hour["fraud"] / by_hour["rows"]
    s["by_hour"] = by_hour
    night = df["hour"].between(0, 6)
    s["night_fraud_rate"] = rate((night & fraud).sum(), night.sum())
    s["day_fraud_rate"] = rate((~night & fraud).sum(), (~night).sum())
    s["night_share_rows"] = rate(night.sum(), n)

    # balance fields, restricted to TRANSFER/CASH_OUT so classes are comparable
    sub = df[tc]
    f_sub = sub["isFraud"] == 1
    patterns = {
        "oldbalanceOrg = 0": sub["oldbalanceOrg"].abs() <= CENT,
        "newbalanceOrig = 0 (post-event)": sub["newbalanceOrig"].abs() <= CENT,
        "origin emptied (amount = oldbalanceOrg)": (sub["amount"] - sub["oldbalanceOrg"]).abs() <= CENT,
        "dest old = new = 0 (post-event)": (sub["oldbalanceDest"].abs() <= CENT)
        & (sub["newbalanceDest"].abs() <= CENT),
        "origin balance error (old - amount != new)": (
            sub["oldbalanceOrg"] - sub["amount"] - sub["newbalanceOrig"]
        ).abs()
        > CENT,
        "dest balance error (old + amount != new)": (
            sub["oldbalanceDest"] + sub["amount"] - sub["newbalanceDest"]
        ).abs()
        > CENT,
    }
    s["balance_patterns"] = pd.DataFrame(
        [
            {
                "pattern": k,
                "legit": rate((m & ~f_sub).sum(), (~f_sub).sum()),
                "fraud": rate((m & f_sub).sum(), f_sub.sum()),
            }
            for k, m in patterns.items()
        ]
    )

    # isFlaggedFraud vs isFraud
    flagged = df["isFlaggedFraud"] == 1
    s["flagged"] = int(flagged.sum())
    s["flagged_tp"] = int((flagged & fraud).sum())
    s["flag_precision"] = rate(s["flagged_tp"], s["flagged"])
    s["flag_recall"] = rate(s["flagged_tp"], nf)
    big_transfers = (df["type"] == "TRANSFER") & (df["amount"] > FLAG_THRESHOLD)
    s["transfers_over_200k"] = int(big_transfers.sum())
    s["fraud_transfers_over_200k"] = int((big_transfers & fraud).sum())
    s["flag_crosstab"] = pd.crosstab(df["isFlaggedFraud"], df["isFraud"]).reindex(
        index=[0, 1], columns=[0, 1], fill_value=0
    )

    # merchants vs customers
    dest_prefix = df["nameDest"].astype(str).str[0]
    orig_prefix = df["nameOrig"].astype(str).str[0]
    acc = []
    for side, prefix in (("origin", orig_prefix), ("destination", dest_prefix)):
        for p in sorted(prefix.unique()):
            m = prefix == p
            acc.append(
                {
                    "side": side,
                    "prefix": p,
                    "rows": int(m.sum()),
                    "fraud": int((m & fraud).sum()),
                    "fraud_rate": rate((m & fraud).sum(), m.sum()),
                }
            )
    s["accounts"] = pd.DataFrame(acc)
    s["fraud_to_merchant"] = int(((dest_prefix == "M") & fraud).sum())

    # repeat accounts
    orig_counts = df["nameOrig"].map(df["nameOrig"].value_counts())
    dest_counts = df["nameDest"].map(df["nameDest"].value_counts())
    s["orig_unique"] = int(df["nameOrig"].nunique())
    s["dest_unique"] = int(df["nameDest"].nunique())
    s["orig_repeat_share"] = rate((orig_counts > 1).sum(), n)
    s["dest_repeat_share"] = rate((dest_counts > 1).sum(), n)
    first_dest_step = df.groupby("nameDest")["step"].transform("min")
    seen_before = df["step"] > first_dest_step
    s["dest_seen_before_fraud"] = rate((seen_before & fraud).sum(), nf)
    s["dest_seen_before_legit"] = rate((seen_before & ~fraud).sum(), n - nf)
    fraud_transfer_dests = set(df.loc[fraud & (df["type"] == "TRANSFER"), "nameDest"])
    fraud_cashout_origs = set(df.loc[fraud & (df["type"] == "CASH_OUT"), "nameOrig"])
    s["fraud_transfers"] = len(fraud_transfer_dests)
    s["chain_linked"] = len(fraud_transfer_dests & fraud_cashout_origs)
    s["chain_share"] = rate(s["chain_linked"], s["fraud_transfers"])
    return s


# ----------------------------------------------------------------------------- figures
def _save(fig, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, dpi=80, metadata={"Software": None})
    plt.close(fig)


def make_figures(df: pd.DataFrame, s: dict, fig_dir: Path) -> dict[str, Path]:
    fig_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}
    fraud = df["isFraud"] == 1

    bt = s["by_type"]
    fig, axes = plt.subplots(1, 2, figsize=(8, 3))
    axes[0].bar(bt["type"], bt["rows"], color="#7a8ca5")
    axes[0].set_yscale("log")
    axes[0].set_title("Transactions by type (log scale)")
    axes[1].bar(bt["type"], 100 * bt["fraud_rate"], color="#c0504d")
    axes[1].set_title("Fraud rate by type (%)")
    for ax in axes:
        ax.tick_params(axis="x", labelrotation=30, labelsize=8)
    out["fraud_by_type"] = fig_dir / "fraud_by_type.png"
    _save(fig, out["fraud_by_type"])

    fig, ax = plt.subplots(figsize=(8, 3))
    bins = np.linspace(0, 8, 49)
    for label, mask, color in (("legit", ~fraud, "#7a8ca5"), ("fraud", fraud, "#c0504d")):
        a = df.loc[mask & (df["amount"] > 0), "amount"]
        if len(a):
            ax.hist(np.log10(a), bins=bins, density=True, alpha=0.6, label=label, color=color)
    ax.set_xlabel("log10(amount)")
    ax.set_title("Amount distribution by class (density)")
    ax.legend()
    out["amount_by_class"] = fig_dir / "amount_by_class.png"
    _save(fig, out["amount_by_class"])

    per_step = df.groupby("step").agg(rows=("isFraud", "size"), fraud=("isFraud", "sum"))
    fig, axes = plt.subplots(2, 1, figsize=(8, 4.2), sharex=True)
    axes[0].plot(per_step.index, per_step["rows"], color="#7a8ca5", lw=0.8)
    axes[0].set_yscale("log")
    axes[0].set_title("Transactions per step (log)")
    axes[1].plot(per_step.index, per_step["fraud"], color="#c0504d", lw=0.8)
    axes[1].set_title("Fraud per step")
    axes[1].set_xlabel("step (hour of simulation)")
    for ax in axes:
        ax.axvline(STEP_SPLIT_PROBE, color="black", ls="--", lw=0.8)
    out["fraud_over_time"] = fig_dir / "fraud_over_time.png"
    _save(fig, out["fraud_over_time"])

    bh = s["by_hour"]
    fig, ax1 = plt.subplots(figsize=(8, 3))
    ax1.bar(bh["hour"], bh["rows"], color="#7a8ca5", label="transactions")
    ax1.set_xlabel("hour of day (step % 24)")
    ax1.set_ylabel("transactions")
    ax2 = ax1.twinx()
    ax2.plot(bh["hour"], 100 * bh["fraud_rate"], color="#c0504d", marker="o", ms=3, label="fraud rate %")
    ax2.set_ylabel("fraud rate (%)")
    ax1.set_title("Volume and fraud rate by hour of day")
    out["fraud_by_hour"] = fig_dir / "fraud_by_hour.png"
    _save(fig, out["fraud_by_hour"])

    bp = s["balance_patterns"]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    y = np.arange(len(bp))
    ax.barh(y - 0.2, 100 * bp["legit"], height=0.4, label="legit", color="#7a8ca5")
    ax.barh(y + 0.2, 100 * bp["fraud"], height=0.4, label="fraud", color="#c0504d")
    ax.set_yticks(y, bp["pattern"], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("% of TRANSFER + CASH_OUT rows")
    ax.set_title("Balance patterns by class")
    ax.legend(fontsize=8)
    out["balance_patterns"] = fig_dir / "balance_patterns.png"
    _save(fig, out["balance_patterns"])
    return out


# ----------------------------------------------------------------------------- findings
def findings(s: dict) -> list[str]:
    f: list[str] = []
    f.append(
        f"**Imbalance ({pct(s['fraud_rate'], 3)} fraud).** Accuracy is meaningless; report PR-AUC, recall at fixed "
        "precision and metrics at fixed review capacities (P2.6). Calibration and test periods need enough frauds, "
        "not just rows."
    )
    if set(s["fraud_types"]) <= {"TRANSFER", "CASH_OUT"}:
        f.append(
            f"**Fraud occurs only in {', '.join(s['fraud_types'])}.** These types are {pct(s['tc_share_rows'], 1)} of "
            "rows. "
            "The baseline rule (P2.1) and the review queue can be restricted to them; the other types can be "
            "auto-scored as "
            "low risk, which the UI should say explicitly rather than hide."
        )
    else:
        f.append(f"**Fraud occurs in {', '.join(s['fraud_types'])}**, so type alone cannot pre-filter the queue.")
    per = s["periods"].set_index("period")
    short = [p for p in ("calibration", "test") if per.loc[p, "fraud"] < MIN_PERIOD_FRAUD]
    f.append(
        f"**Time split (P1.3).** Steps after {STEP_SPLIT_PROBE} hold {pct(s['late_share_rows'], 1)} of rows but "
        f"{pct(s['late_share_fraud'], 1)} of frauds (fraud rate {pct(s['late_fraud_rate'], 2)} vs "
        f"{pct(s['early_fraud_rate'], 3)} before). With the proposal's periods, train has "
        f"{pct(per.loc['train', 'fraud_rate'], 3)} fraud but calibration "
        f"{pct(per.loc['calibration', 'fraud_rate'], 2)} "
        f"and test {pct(per.loc['test', 'fraud_rate'], 2)}"
        + (
            f"; {' and '.join(short)} fall below the {MIN_PERIOD_FRAUD}-fraud target"
            if short
            else f". Both clear the {MIN_PERIOD_FRAUD}-fraud target ({fmt_int(per.loc['calibration', 'fraud'])} and "
            f"{fmt_int(per.loc['test', 'fraud'])}), so the risk in gap G5 is prevalence shift, not a tiny test set"
        )
        + ". Report prevalence per period, calibrate on the calibration period (not train), and give a "
        "prevalence-adjusted cost (decided in [split.md](split.md))."
    )
    if s["night_fraud_rate"] > 2 * s["day_fraud_rate"]:
        f.append(
            f"**Hour of day.** Hours 0-6 carry {pct(s['night_share_rows'], 1)} of rows but a fraud rate of "
            f"{pct(s['night_fraud_rate'], 2)} vs {pct(s['day_fraud_rate'], 3)} at other hours: fraud volume is roughly "
            "flat "
            "while legitimate volume follows a daily cycle. `hour = step % 24` is a useful pre-event feature, but the "
            "effect is partly a simulator artefact; mention it in the model card."
        )
    f.append(
        f"**Account draining is almost a perfect separator, and that is a simulator artefact.** "
        f"{pct(s['drain_fraud'], 1)} of frauds move exactly the origin's whole balance (amount = oldbalanceOrg), "
        f"against {fmt_int(s['drain_legit_tc_count'])} of {fmt_int(s['legit_tc_count'])} legitimate TRANSFER/CASH_OUT; "
        f"{pct(s['overdraw_legit_tc'], 1)} of legitimate ones move more than the balance, which a real bank would "
        "refuse. "
        "The drain flag is pre-event and allowed, but it makes the rule baseline (P2.1) very strong and model scores "
        "look near-perfect. P2.4 should report results with and without it so the comparison is honest."
    )
    bp = s["balance_patterns"].set_index("pattern")
    zero_dest = bp.loc["dest old = new = 0 (post-event)"]
    f.append(
        f"**Post-event balances leak.** Destination balances stay at 0 for {pct(zero_dest['fraud'], 1)} of frauds vs "
        f"{pct(zero_dest['legit'], 1)} of legitimate TRANSFER/CASH_OUT, and balance arithmetic errors differ sharply "
        "by "
        "class. `newbalanceOrig` and `newbalanceDest` must be masked (P1.4) and only used in the leakage experiment "
        "(P2.4)."
    )
    f.append(
        f"**isFlaggedFraud is not a usable baseline.** It fires {fmt_int(s['flagged'])} times "
        f"(precision {pct(s['flag_precision'], 1)}, recall {pct(s['flag_recall'], 2)}), although "
        f"{fmt_int(s['transfers_over_200k'])} TRANSFERs exceed 200,000. Keep it only as a reference rule and never as "
        "a feature."
    )
    f.append(
        f"**Accounts.** Only {pct(s['orig_repeat_share'], 2)} of rows have an origin account that appears more than "
        "once, "
        f"so origin history features would be almost empty (gap G6 confirmed). Destinations repeat in "
        f"{pct(s['dest_repeat_share'], 1)} of rows, and a never-seen destination is a signal: "
        f"{pct(1 - s['dest_seen_before_fraud'], 1)} of frauds go to a destination not seen in an earlier step vs "
        f"{pct(1 - s['dest_seen_before_legit'], 1)} of legitimate rows. "
        f"{fmt_int(s['fraud_to_merchant'])} frauds go to merchant (M) accounts, so all merchant payments can be "
        "low-risk."
    )
    chain = (
        "None" if s["chain_linked"] == 0 else f"Only {fmt_int(s['chain_linked'])} ({pct(s['chain_share'], 1)})"
    ) + f" of the {fmt_int(s['fraud_transfers'])} fraudulent TRANSFER destinations"
    f.append(
        f"**No account chain.** {chain} reappear as the origin of a fraudulent CASH_OUT, so the TRANSFER-then-CASH_OUT "
        "pattern cannot be followed through account IDs in PaySim. Drop the proposal's feature \"destination's prior "
        'share of CASH_OUT after incoming TRANSFER" (it would be empty), and the evidence panel must not promise a '
        "linked chain."
    )
    f.append(
        "**UI (P3.5/P3.6).** The evidence panel should show amount vs origin balance (drain), destination history, "
        "transaction "
        "type and hour, with a note that zero-balance patterns are simulator artefacts. Post-event balances must never "
        "appear "
        "as evidence."
    )
    return f


# ----------------------------------------------------------------------------- markdown
def render_markdown(s: dict, figs: dict[str, Path], md_path: Path, source: str) -> str:
    def img(key: str, alt: str) -> str:
        rel = (
            Path(figs[key]).resolve().relative_to(md_path.parent.resolve())
            if _is_relative(figs[key], md_path.parent)
            else figs[key]
        )
        return f"![{alt}]({Path(rel).as_posix()})"

    bt = s["by_type"].copy()
    bt["rows"] = bt["rows"].map(fmt_int)
    bt["fraud"] = bt["fraud"].map(fmt_int)
    bt["fraud_rate"] = bt["fraud_rate"].map(lambda x: pct(x, 3))
    bt["share_of_fraud"] = bt["share_of_fraud"].map(lambda x: pct(x, 1))

    am = s["amounts"].copy()
    am["rows"] = am["rows"].map(fmt_int)
    for c in ("median", "p90", "p99", "max"):
        am[c] = am[c].map(lambda x: f"{x:,.0f}")

    bp = s["balance_patterns"].copy()
    bp["legit"] = bp["legit"].map(lambda x: pct(x, 1))
    bp["fraud"] = bp["fraud"].map(lambda x: pct(x, 1))

    ct = s["flag_crosstab"]
    flag_tbl = pd.DataFrame(
        {
            "": ["isFlaggedFraud = 0", "isFlaggedFraud = 1"],
            "isFraud = 0": [fmt_int(ct.loc[0, 0]), fmt_int(ct.loc[1, 0])],
            "isFraud = 1": [fmt_int(ct.loc[0, 1]), fmt_int(ct.loc[1, 1])],
        }
    )

    accts = s["accounts"].copy()
    accts["rows"] = accts["rows"].map(fmt_int)
    accts["fraud"] = accts["fraud"].map(fmt_int)
    accts["fraud_rate"] = accts["fraud_rate"].map(lambda x: pct(x, 3))

    pd_day = s["per_day"]
    day_tbl = pd.DataFrame(
        {
            "day (step // 24)": pd_day["day"],
            "rows": pd_day["rows"].map(fmt_int),
            "fraud": pd_day["fraud"].map(fmt_int),
            "fraud_rate": pd_day["fraud_rate"].map(lambda x: pct(x, 2)),
        }
    )

    leak = pd.DataFrame(LEAKAGE, columns=["column", "known", "P1.4 action", "why"])
    leak["known"] = leak["known"].map(
        {"before": "before decision", "after": "**after** decision", "label": "**label**"}
    )

    parts = [
        "# PaySim exploratory data analysis (P1.2)",
        "",
        f"Generated by `scripts/eda_report.py` from `{source}`. Do not edit by hand; rerun the script. "
        "All data is synthetic (PaySim); every number describes the simulator, not real people.",
        "",
        "## Overview",
        "",
        md_table(
            pd.DataFrame(
                {
                    "metric": [
                        "rows",
                        "fraud (isFraud = 1)",
                        "fraud rate",
                        "steps",
                        "days (step // 24)",
                        "rows failing basic validity rules",
                    ],
                    "value": [
                        fmt_int(s["rows"]),
                        fmt_int(s["fraud"]),
                        pct(s["fraud_rate"], 3),
                        f"{s['step_min']}-{s['step_max']}",
                        str(s["days"]),
                        fmt_int(s["invalid_rows"]),
                    ],
                }
            )
        ),
        "",
        f"Of the rows failing validity rules, {fmt_int(s['invalid_zero_amount_fraud'])} are zero-amount transactions "
        "labelled as fraud. They stay in the data (they are part of the labelled fraud) but the feature builder must "
        "handle `amount = 0` without dividing by it.",
        "",
        "## 1. Class imbalance and fraud by transaction type",
        "",
        md_table(bt),
        "",
        f"Fraud appears in: **{', '.join(s['fraud_types']) or 'none'}**. TRANSFER + CASH_OUT are "
        f"{pct(s['tc_share_rows'], 1)} of rows and {pct(s['tc_share_fraud'], 1)} of frauds.",
        "",
        img("fraud_by_type", "Transactions and fraud rate by type"),
        "",
        "## 2. Amounts",
        "",
        md_table(am),
        "",
        f"- {pct(s['drain_fraud'], 1)} of frauds move the whole origin balance (amount = oldbalanceOrg); "
        f"{fmt_int(s['drain_legit_tc_count'])} of {fmt_int(s['legit_tc_count'])} legitimate TRANSFER/CASH_OUT do, "
        f"and {pct(s['overdraw_legit_tc'], 1)} of legitimate ones move more than the origin balance.",
        f"- Largest fraud amount: {s['fraud_max_amount']:,.0f}; frauds at the 10,000,000 cap: "
        f"{fmt_int(s['fraud_at_cap'])}.",
        "",
        img("amount_by_class", "Amount distribution by class"),
        "",
        "## 3. Fraud over time",
        "",
        f"`step` is one simulated hour; `hour = step % 24`, `day = step // 24`. Steps after {STEP_SPLIT_PROBE} hold "
        f"{pct(s['late_share_rows'], 1)} of rows and {pct(s['late_share_fraud'], 1)} of frauds "
        f"(fraud rate {pct(s['late_fraud_rate'], 2)} after vs {pct(s['early_fraud_rate'], 3)} up to step "
        f"{STEP_SPLIT_PROBE}).",
        "",
        img("fraud_over_time", "Transactions and fraud per step"),
        "",
        "The proposal's split (§6.3, marked as an assumption to fix after EDA), measured:",
        "",
        md_table(
            s["periods"].assign(
                rows=lambda d: d["rows"].map(fmt_int),
                fraud=lambda d: d["fraud"].map(fmt_int),
                fraud_rate=lambda d: d["fraud_rate"].map(lambda x: pct(x, 3)),
            )
        ),
        "",
        "P1.3 adopted these boundaries in `configs/splits.yaml`. The split, the fraud counts per period and how the "
        "prevalence shift is handled are in [split.md](split.md).",
        "",
        f"Hours 0-6: {pct(s['night_share_rows'], 1)} of rows, fraud rate {pct(s['night_fraud_rate'], 2)}; "
        f"other hours: {pct(s['day_fraud_rate'], 3)}.",
        "",
        img("fraud_by_hour", "Volume and fraud rate by hour of day"),
        "",
        "<details><summary>Rows and fraud per day</summary>",
        "",
        md_table(day_tbl),
        "",
        "</details>",
        "",
        "## 4. Balance fields and zero-balance patterns",
        "",
        "Share of TRANSFER + CASH_OUT rows (the only types with fraud) showing each pattern:",
        "",
        md_table(bp),
        "",
        "Kaggle notes that transactions detected as fraud are cancelled in the simulator, which is why balance "
        "arithmetic does not add up for frauds. Patterns that use post-event balances are leakage, not signal.",
        "",
        img("balance_patterns", "Balance patterns by class"),
        "",
        "## 5. isFlaggedFraud vs isFraud",
        "",
        md_table(flag_tbl),
        "",
        f"The rule fires {fmt_int(s['flagged'])} times: precision {pct(s['flag_precision'], 1)}, recall "
        f"{pct(s['flag_recall'], 2)}. There are {fmt_int(s['transfers_over_200k'])} TRANSFERs above 200,000 "
        f"({fmt_int(s['fraud_transfers_over_200k'])} of them fraud), so the flag is not simply `amount > 200,000`.",
        "",
        "## 6. Merchant (M) vs customer (C) accounts",
        "",
        md_table(accts),
        "",
        "## 7. Repeat accounts",
        "",
        md_table(
            pd.DataFrame(
                {
                    "metric": [
                        "unique origin accounts",
                        "rows whose origin appears more than once",
                        "unique destination accounts",
                        "rows whose destination appears more than once",
                        "frauds whose destination was seen in an earlier step",
                        "legit rows whose destination was seen in an earlier step",
                        "fraudulent TRANSFER destinations that later CASH_OUT fraudulently",
                    ],
                    "value": [
                        fmt_int(s["orig_unique"]),
                        pct(s["orig_repeat_share"], 2),
                        fmt_int(s["dest_unique"]),
                        pct(s["dest_repeat_share"], 1),
                        pct(s["dest_seen_before_fraud"], 1),
                        pct(s["dest_seen_before_legit"], 1),
                        f"{fmt_int(s['chain_linked'])} of {fmt_int(s['fraud_transfers'])} ({pct(s['chain_share'], 1)})",
                    ],
                }
            )
        ),
        "",
        "## 8. Leakage: what is known at decision time",
        "",
        "Input for the feature availability registry (P1.4). *Before* = known when the transaction is scored; "
        "*after* = produced by the transaction or by the system after scoring; *label* = known only after "
        "investigation.",
        "",
        md_table(leak),
        "",
        "**Candidates to mask:** `newbalanceOrig`, `newbalanceDest` (post-event), `isFlaggedFraud` (system output, "
        "reference rule only) and `isFraud` (target). The pre-event balances stay available but are reviewed because "
        "the simulator's cancellation of fraud also shapes them.",
        "",
        "## 9. Findings and implications",
        "",
        *[f"{i}. {b}" for i, b in enumerate(findings(s), start=1)],
        "",
    ]
    return "\n".join(parts)


def _is_relative(path: Path, base: Path) -> bool:
    try:
        Path(path).resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def run(input_path: Path, md_path: Path, fig_dir: Path) -> dict:
    df = load(input_path)
    s = compute_stats(df)
    figs = make_figures(df, s, fig_dir)
    try:
        source = input_path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        source = input_path.name
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(s, figs, md_path, source), encoding="utf-8", newline="\n")
    return s


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-md", type=Path, default=DEFAULT_MD)
    parser.add_argument("--fig-dir", type=Path, default=DEFAULT_FIG_DIR)
    args = parser.parse_args()
    if not args.input.exists():
        raise SystemExit(
            f"{args.input} not found; run `make data` first (or pass --input tests/fixtures/paysim_fixture.csv)"
        )
    s = run(args.input, args.out_md, args.fig_dir)
    print(
        f"rows {s['rows']:,}, fraud {s['fraud']:,} ({s['fraud_rate']:.4%}); wrote {args.out_md} and figures in "
        f"{args.fig_dir}"
    )


if __name__ == "__main__":
    main()
