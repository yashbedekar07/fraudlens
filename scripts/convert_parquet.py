"""Convert the raw PaySim CSV to Parquet with explicit column types.

    python scripts/convert_parquet.py                          # auto-find the CSV in data/raw
    python scripts/convert_parquet.py --input a.csv --output b.parquet
    python scripts/convert_parquet.py --engine duckdb          # optional DuckDB engine

The default engine is pyarrow (used by pandas). DuckDB is optional; it is blocked on some Windows
machines by Smart App Control. Both engines write the same column types and print the row count
and the fraud count of the written file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from paysim_schema import COLUMNS, DUCKDB_TYPES

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
DEFAULT_OUT = REPO_ROOT / "data" / "processed" / "paysim.parquet"


def find_csv(raw_dir: Path) -> Path:
    csvs = sorted(raw_dir.glob("*.csv"))
    if len(csvs) != 1:
        sys.exit(f"expected exactly one CSV in {raw_dir}, found {len(csvs)}; run `make data` or pass --input")
    return csvs[0]


def arrow_schema():
    """Arrow schema with the same types as DUCKDB_TYPES."""
    import pyarrow as pa

    to_arrow = {"INTEGER": pa.int32(), "DOUBLE": pa.float64(), "VARCHAR": pa.string(), "TINYINT": pa.int8()}
    return pa.schema([(c, to_arrow[DUCKDB_TYPES[c]]) for c in COLUMNS])


def convert_pyarrow(src: Path, dst: Path) -> tuple[int, int]:
    import pyarrow.compute as pc
    import pyarrow.csv as pv
    import pyarrow.parquet as pq

    schema = arrow_schema()
    table = pv.read_csv(
        src,
        read_options=pv.ReadOptions(block_size=64 << 20),
        convert_options=pv.ConvertOptions(column_types=schema, include_columns=COLUMNS, strings_can_be_null=False),
    )
    table = table.select(COLUMNS).cast(schema)
    pq.write_table(table, dst, compression="zstd")
    fraud = pc.sum(table["isFraud"]).as_py() or 0
    return table.num_rows, int(fraud)


def convert_duckdb(src: Path, dst: Path) -> tuple[int, int]:
    import duckdb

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
    rows, fraud = con.execute("SELECT count(*), sum(isFraud)::BIGINT FROM read_parquet(?)", [dst.as_posix()]).fetchone()
    return int(rows), int(fraud or 0)


def convert(src: Path, dst: Path, engine: str = "pyarrow") -> tuple[int, int]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if engine == "duckdb":
        return convert_duckdb(src, dst)
    return convert_pyarrow(src, dst)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--engine", choices=["pyarrow", "duckdb"], default="pyarrow")
    args = parser.parse_args()
    src = args.input or find_csv(RAW_DIR)
    rows, fraud = convert(src, args.output, args.engine)
    print(f"engine:  {args.engine}")
    print(f"source:  {src}")
    print(f"output:  {args.output}")
    print(f"rows:    {rows:,}")
    print(f"fraud:   {fraud:,} ({fraud / rows:.4%})" if rows else "fraud:   0")


if __name__ == "__main__":
    main()
