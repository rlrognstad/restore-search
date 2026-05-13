"""Print schema, row count, and a quick summary of the LoDIA parquet."""

from __future__ import annotations

import pyarrow.parquet as pq

from lodia.data import DATA_PATH, _require_data, load_parquet
from lodia.ldis import LDIS_INDICATORS


def main() -> None:
    path = _require_data()
    meta = pq.read_metadata(path)
    print(f"File:      {path}")
    print(f"Rows:      {meta.num_rows:,}")
    print(f"Columns:   {meta.num_columns}")
    print(f"RowGroups: {meta.num_row_groups}")
    print()

    schema = pq.read_schema(path)
    print("Schema (column: type)")
    print("-" * 60)
    for field in schema:
        marker = "  *" if field.name in LDIS_INDICATORS else "   "
        print(f"{marker} {field.name:<40s} {field.type}")
    print()
    print("(* = LDIS indicator column)")
    print()

    id_cols = ["host_name", "country", "project_id_reported", "site_id_created"]
    sample = load_parquet(columns=id_cols).head(10)
    print("Sample rows:")
    print(sample.to_string(index=False))


if __name__ == "__main__":
    main()
