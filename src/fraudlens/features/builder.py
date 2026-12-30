"""Leakage-safe feature builder (P1.4, issue #7), driven by configs/feature_registry.yaml.

    python -m fraudlens.features.builder        # build both feature sets on full PaySim, report history coverage

Only `pre_event` fields can be emitted; asking for anything else raises FeatureAvailabilityError. Each
derived feature receives only the input columns the registry lists for it, so a masked column cannot reach
a calculation by accident. History features use strictly earlier steps. Build on the full timeline first
and split afterwards (`build_periods`), so the first rows of a period still see the history before it.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from fraudlens.data.split import DEFAULT_INPUT, LABEL, SplitConfig, assign_periods, load_config

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REGISTRY = REPO_ROOT / "configs" / "feature_registry.yaml"
AVAILABILITIES = ("pre_event", "post_event", "reference_rule", "label")
CENT = 0.01
MAX_TOTAL_CENTS = 2**62  # keeps the int64 running total far from overflow


class RegistryError(ValueError):
    """The feature registry is invalid."""


class FeatureAvailabilityError(ValueError):
    """A field was requested that a model must not see."""


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # raw | derived
    availability: str
    source: str
    # None = this transaction only; else (start, end) steps, inclusive. start None = from the first step on.
    window: tuple[int | None, int] | None
    inputs: tuple[str, ...] = ()
    model_feature: bool = False
    reveals_drain: bool = False
    categories: tuple[str, ...] = ()

    @property
    def is_history(self) -> bool:
        return self.window is not None

    @property
    def provenance(self) -> str:
        """Source text shown next to the value in the UI."""
        return self.source if self.kind == "derived" else f"{self.source}, unchanged"


@dataclass(frozen=True)
class Registry:
    fields: dict[str, Field]
    feature_sets: dict[str, tuple[str, ...]]

    def require_model_features(self, names: Sequence[str]) -> list[Field]:
        """Return the fields, or raise if any of them must not be a model column."""
        if len(set(names)) != len(names):
            raise FeatureAvailabilityError(f"duplicate features requested: {list(names)}")
        out = []
        for name in names:
            field = self.fields.get(name)
            if field is None:
                raise FeatureAvailabilityError(f"{name!r} is not in the feature registry")
            if field.availability != "pre_event":
                raise FeatureAvailabilityError(
                    f"{name!r} is {field.availability}, not pre_event: it is masked and can never be a feature"
                )
            if not field.model_feature:
                raise FeatureAvailabilityError(f"{name!r} is an ID or time key, not a model feature")
            out.append(field)
        return out


@dataclass(frozen=True)
class FeatureMatrix:
    X: pd.DataFrame
    provenance: dict[str, str]  # column -> source text

    def evidence(self, row: object) -> list[dict[str, object]]:
        """Name, value and source text of every feature of one row (index label), for the evidence panel."""
        values = self.X.loc[row]
        return [{"feature": c, "value": values[c], "source": self.provenance[c]} for c in self.X.columns]


# ----------------------------------------------------------------------------- calculations
def _log_amount(d: pd.DataFrame, _: Field) -> np.ndarray:
    return np.log1p(d["amount"].to_numpy())


def _amount_to_oldbalance_org(d: pd.DataFrame, _: Field) -> np.ndarray:
    return d["amount"].to_numpy() / np.maximum(d["oldbalanceOrg"].to_numpy(), 1.0)


def _hour_of_day(d: pd.DataFrame, _: Field) -> np.ndarray:
    return (d["step"].to_numpy() % 24).astype("int8")


def _drains_account(d: pd.DataFrame, _: Field) -> np.ndarray:
    # Compare whole cents, so float rounding cannot decide the result.
    amount, balance = _cents(d["amount"]), _cents(d["oldbalanceOrg"])
    return ((amount > 0) & (np.abs(amount - balance) <= 1)).astype("int8")


def _cents(values: pd.Series) -> np.ndarray:
    return np.rint(values.to_numpy() * 100).astype("int64")


def _window_bounds(steps: np.ndarray, accounts: pd.Series, window: tuple[int | None, int]) -> tuple[np.ndarray, ...]:
    """Sort rows by (account, step); for each row give the sorted slice [lo, hi) that lies in its window."""
    start, end = window
    codes = pd.factorize(accounts)[0].astype("int64")
    back = 0 if start is None else -start
    offset = steps.astype("int64") - int(steps.min()) + back  # >= back, so looking back stays in the block
    span = int(offset.max()) + 1
    key = codes * span + offset  # one block of `span` values per account
    order = np.argsort(key, kind="stable")
    sorted_key = key[order]
    lo = np.searchsorted(sorted_key, codes * span if start is None else key + start, side="left")
    hi = np.searchsorted(sorted_key, key + end, side="right")
    return order, lo, hi


def _dest_prior_txn_count(d: pd.DataFrame, field: Field) -> np.ndarray:
    _, lo, hi = _window_bounds(d["step"].to_numpy(), d["nameDest"], field.window)
    return (hi - lo).astype("int32")


def _dest_prior_amount(d: pd.DataFrame, field: Field) -> np.ndarray:
    order, lo, hi = _window_bounds(d["step"].to_numpy(), d["nameDest"], field.window)
    # Running total in whole cents: exact, so later rows cannot change a value even through float rounding.
    total = np.concatenate([[0], np.cumsum(_cents(d["amount"])[order])])
    return (total[hi] - total[lo]) / 100.0


def _dest_seen_before(d: pd.DataFrame, field: Field) -> np.ndarray:
    _, lo, hi = _window_bounds(d["step"].to_numpy(), d["nameDest"], field.window)
    return (hi > lo).astype("int8")


CALCULATIONS: dict[str, Callable[[pd.DataFrame, Field], np.ndarray]] = {
    "log_amount": _log_amount,
    "amount_to_oldbalance_org": _amount_to_oldbalance_org,
    "hour_of_day": _hour_of_day,
    "drains_account": _drains_account,
    "dest_prior_txn_count_24h": _dest_prior_txn_count,
    "dest_prior_amount_24h": _dest_prior_amount,
    "dest_seen_before": _dest_seen_before,
}


# ----------------------------------------------------------------------------- registry
def _parse_window(name: str, raw: object) -> tuple[int | None, int] | None:
    if raw == "event":
        return None
    valid = isinstance(raw, dict) and set(raw) == {"start", "end"} and type(raw["end"]) is int
    if not valid or not (raw["start"] == "first_step" or type(raw["start"]) is int):
        raise RegistryError(f"{name}: window must be 'event' or {{start, end}} in whole steps, got {raw!r}")
    start, end = None if raw["start"] == "first_step" else raw["start"], raw["end"]
    if end > -1:
        raise RegistryError(f"{name}: window ends at {end}; history must end at -1 or earlier (never the same step)")
    if start is not None and start > end:
        raise RegistryError(f"{name}: window start {start} is after end {end}")
    return start, end


def parse_registry(raw: object) -> Registry:
    """Validate the parsed YAML. Any mistake that could let a masked field through is an error."""
    if not isinstance(raw, dict) or not raw.get("fields") or not raw.get("feature_sets"):
        raise RegistryError("registry must be a mapping with 'fields' and 'feature_sets'")
    fields: dict[str, Field] = {}
    for item in raw["fields"]:
        missing = {"name", "kind", "availability", "source", "window", "model_feature"} - set(item)
        if missing:
            raise RegistryError(f"{item.get('name', item)!r} is missing {sorted(missing)}")
        name = item["name"]
        if name in fields:
            raise RegistryError(f"duplicate field {name!r}")
        if item["kind"] not in ("raw", "derived"):
            raise RegistryError(f"{name}: kind must be raw or derived, got {item['kind']!r}")
        if item["availability"] not in AVAILABILITIES:
            raise RegistryError(f"{name}: unknown availability {item['availability']!r}; use one of {AVAILABILITIES}")
        if not isinstance(item["source"], str) or not item["source"].strip():
            raise RegistryError(f"{name}: source must be a non-empty text")
        fields[name] = Field(
            name=name,
            kind=item["kind"],
            availability=item["availability"],
            source=item["source"],
            window=_parse_window(name, item["window"]),
            inputs=tuple(item.get("inputs", ())),
            model_feature=item["model_feature"] is True,
            reveals_drain=item.get("reveals_drain", False) is True,
            categories=tuple(item.get("categories", ())),
        )
    for f in fields.values():
        if f.model_feature and f.availability != "pre_event":
            raise RegistryError(f"{f.name}: a {f.availability} field cannot be a model feature")
        if f.kind == "derived":
            if f.name not in CALCULATIONS:
                raise RegistryError(f"{f.name}: no calculation in builder.py")
            if not f.inputs:
                raise RegistryError(f"{f.name}: a derived feature must list its inputs")
            for name in f.inputs:
                source = fields.get(name)
                if source is None or source.kind != "raw":
                    raise RegistryError(f"{f.name}: input {name!r} is not a raw column in the registry")
                if source.availability != "pre_event":
                    raise RegistryError(f"{f.name}: input {name!r} is {source.availability}, not pre_event")
    registry = Registry(fields, {k: tuple(v) for k, v in raw["feature_sets"].items()})
    for names in registry.feature_sets.values():
        registry.require_model_features(names)
    revealing = [n for n in registry.feature_sets.get("without_drain", ()) if fields[n].reveals_drain]
    if revealing:
        raise RegistryError(f"without_drain contains fields that reveal the drain: {revealing}")
    return registry


def load_registry(path: Path = DEFAULT_REGISTRY) -> Registry:
    with open(path, encoding="utf-8") as f:
        return parse_registry(yaml.safe_load(f))


# ----------------------------------------------------------------------------- building
def _check_input(d: pd.DataFrame, fields: dict[str, Field]) -> None:
    """Fail on rows the import step should have rejected, instead of producing wrong features."""
    if d.empty:
        raise ValueError("no rows to build features from")
    for col in d.columns:
        if d[col].isna().any():
            raise ValueError(f"{col} has missing values")
        if col in ("amount", "oldbalanceOrg", "oldbalanceDest"):
            values = d[col].to_numpy()
            if not np.isfinite(values).all() or (values < 0).any():
                raise ValueError(f"{col} has negative or infinite values")
            if values.sum() * 100 > MAX_TOTAL_CENTS:
                raise ValueError(f"{col} is too large to add up exactly")
        if fields[col].categories:
            unknown = set(d[col].unique()) - set(fields[col].categories)
            if unknown:
                raise ValueError(f"{col} has unknown values {sorted(unknown)}")
    if "step" in d and not pd.api.types.is_integer_dtype(d["step"]):
        raise ValueError("step must be a whole number")


def build_features(
    df: pd.DataFrame, features: str | Sequence[str] = "with_drain", registry: Registry | None = None
) -> FeatureMatrix:
    """Build model columns for every row of df, in df's row order.

    `features` is a feature set name or a list of field names. Pass the full timeline: a row's history is
    looked up in df itself, so a df that starts at a period boundary would lose the steps before it.
    """
    registry = registry or load_registry()
    if isinstance(features, str):
        if features not in registry.feature_sets:
            raise FeatureAvailabilityError(f"unknown feature set {features!r}; use {sorted(registry.feature_sets)}")
        features = registry.feature_sets[features]
    fields = registry.require_model_features(features)
    needed = sorted({c for f in fields for c in (f.inputs if f.kind == "derived" else (f.name,))})
    absent = [c for c in needed if c not in df.columns]
    if absent:
        raise ValueError(f"input is missing columns {absent}")
    allowed = df[needed]  # masked columns are not in here
    _check_input(allowed, registry.fields)

    columns = {}
    for f in fields:
        if f.kind == "derived":
            columns[f.name] = CALCULATIONS[f.name](allowed[list(f.inputs)], f)
        elif f.categories:
            columns[f.name] = pd.Categorical(allowed[f.name], categories=list(f.categories))
        else:
            columns[f.name] = allowed[f.name].to_numpy()
    return FeatureMatrix(pd.DataFrame(columns, index=df.index), {f.name: f.provenance for f in fields})


def build_periods(
    df: pd.DataFrame,
    features: str | Sequence[str] = "with_drain",
    registry: Registry | None = None,
    split: SplitConfig | None = None,
) -> dict[str, FeatureMatrix]:
    """Build on the full timeline, then split by step. Returns one matrix per period."""
    split = split or load_config()
    period = assign_periods(df[split.split_column], split)
    full = build_features(df, features, registry)
    return {p.name: FeatureMatrix(full.X[period == i], full.provenance) for i, p in enumerate(split.periods)}


# ----------------------------------------------------------------------------- coverage report
def history_coverage(
    df: pd.DataFrame, X: pd.DataFrame, registry: Registry | None = None, split: SplitConfig | None = None
) -> pd.DataFrame:
    """Share of rows of df whose history features in X are not zero, per period and class.

    The class columns cover TRANSFER + CASH_OUT only, the only types with fraud.
    """
    registry, split = registry or load_registry(), split or load_config()
    history = [c for c in X.columns if registry.fields[c].is_history]
    period = assign_periods(df[split.split_column], split)
    scope = df["type"].isin(["TRANSFER", "CASH_OUT"]).to_numpy()
    fraud = (df[LABEL] == 1).to_numpy()
    rows = []
    for name in history:
        filled = (X[name] > 0).to_numpy()

        def share(mask: np.ndarray, filled: np.ndarray = filled) -> float:
            return float(filled[mask].mean()) if mask.any() else float("nan")

        masks = [("all", np.ones(len(df), bool))] + [(p.name, period == i) for i, p in enumerate(split.periods)]
        for label, m in masks:
            rows.append(
                {
                    "feature": name,
                    "period": label,
                    "all_types": share(m),
                    "transfer_cash_out": share(m & scope),
                    "legit": share(m & scope & ~fraud),
                    "fraud": share(m & scope & fraud),
                }
            )
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="full timeline, not one period")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    args = parser.parse_args(argv)
    if not args.input.exists():
        print(f"{args.input} not found; run `make data` first", file=sys.stderr)
        return 1
    registry = load_registry(args.registry)
    df = pd.read_parquet(args.input)
    history = [f.name for f in registry.fields.values() if f.is_history]
    union = list(dict.fromkeys([*(n for names in registry.feature_sets.values() for n in names), *history]))
    X = build_features(df, union, registry).X  # one pass; each feature set is a selection of these columns
    for name, columns in registry.feature_sets.items():
        print(f"{name}: {len(X[list(columns)]):,} rows x {len(columns)} features")
    print("\nShare of rows with a non-zero value:")
    print(history_coverage(df, X, registry).to_string(index=False, float_format=lambda x: f"{x:.1%}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
