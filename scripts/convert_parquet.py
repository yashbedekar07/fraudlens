"""Convert the raw PaySim CSV to Parquet with explicit column types.

    python scripts/convert_parquet.py                       # auto-find CSV in data/raw
    python scripts/convert_parquet.py --input path/to.csv --output out.parquet

Prints the row count and the fraud count of the written file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

from paysim_schema import COLUMNS, DUCKDB_TYPES

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_OUT = REPO_ROOT / "data" / "processed" / "paysim.parquet"


def find_csv(raw_dir: Path) -> Path:
    csvs = sorted(raw_dir.glob("*.csv"))
    if len(csvs) != 1:
        sys.exit(f"expected exactly one CSV in {raw_dir}, found {len(csvs)}; run `make data` or pass --input")
    return csvs[0]


def convert(src: Path, dst: Path) -> tuple[int, int]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    columns = "{" + ", ".join(f"'{c}': '{DUCKDB_TYPES[c]}'" for c in COLUMNS) + "}"
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
            SELECT * FROM read_csv(?, header = true, columns = {columns})
        ) TO '{dst.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
        """,
        [src.as_posix()],
    )
    rows, fraud = con.execute(
        "SELECT count(*), sum(isFraud)::BIGINT FROM read_parquet(?)", [dst.as_posix()]
    ).fetchone()
    return int(rows), int(fraud or 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    src = args.input or find_csv(RAW_DIR)
    rows, fraud = convert(src, args.output)
    print(f"source:  {src}")
    print(f"output:  {args.output}")
    print(f"rows:    {rows:,}")
    print(f"fraud:   {fraud:,} ({fraud / rows:.4%})" if rows else "fraud:   0")


if __name__ == "__main__":
    main()
