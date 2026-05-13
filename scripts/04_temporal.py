"""Temporal trends: sites and area planted per year, and LDIS fail rate over time.

`planting_date_derived` is stored as a date string; `planting_date_reported` is
an int64 (year, per the paper). We prefer the derived field when present and
fall back to the reported year.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd

from lodia.data import load_parquet
from lodia.ldis import compute_ldis_failures, ldis_fail_columns
from lodia.viz import save_fig


def _extract_year(df: pd.DataFrame) -> pd.Series:
    derived = pd.to_datetime(df["planting_date_derived"], errors="coerce").dt.year
    reported = pd.to_numeric(df["planting_date_reported"], errors="coerce")
    year = derived.where(derived.notna(), reported)
    # Filter to a plausible window — the paper covers 33 years.
    return year.where((year >= 1990) & (year <= 2025))


def main() -> None:
    cols = [
        "planting_date_derived",
        "planting_date_reported",
        "site_sqkm_derived",
        "host_name",
        *ldis_fail_columns(),
    ]
    df = load_parquet(columns=cols)
    df["year"] = _extract_year(df)
    df["_ldis_fail"] = compute_ldis_failures(df) > 0

    has_year = df["year"].notna()
    print(f"Sites with a usable planting year: {has_year.sum():,} / {len(df):,}")

    yearly = (
        df[has_year]
        .groupby(df.loc[has_year, "year"].astype(int))
        .agg(
            sites=("year", "size"),
            area_sqkm=("site_sqkm_derived", "sum"),
            ldis_fail_share=("_ldis_fail", "mean"),
        )
        .sort_index()
    )
    print("\nSites and area per planting year:")
    print(
        yearly.assign(
            area_sqkm=lambda d: d.area_sqkm.round(0),
            ldis_fail_share=lambda d: d.ldis_fail_share.map(lambda x: f"{x:6.1%}"),
        ).to_string()
    )

    fig, axes = plt.subplots(2, 1, figsize=(10, 7), sharex=True)
    axes[0].bar(yearly.index, yearly["sites"], color="#4c72b0")
    axes[0].set_ylabel("Sites planted")
    axes[0].set_title("Reforestation sites by planting year")

    axes[1].plot(yearly.index, yearly["ldis_fail_share"], marker="o", color="#c44e52")
    axes[1].set_ylabel("Share failing >= 1 LDIS indicator")
    axes[1].yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1.0))
    axes[1].set_xlabel("Planting year")
    axes[1].set_title("LDIS fail rate over time")

    out = save_fig(fig, "temporal_trends.png")
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
