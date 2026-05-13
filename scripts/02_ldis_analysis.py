"""LDIS distribution: per-indicator fail rates and overall LDIS score histogram.

LDIS scoring follows the paper: 1 = pass, 0 = fail, NaN = not applicable.
LDIS = sum of passes (max 10, higher = better). A site "fails LDIS" if it
trips one or more indicators (i.e. any 0).

Outputs PNGs into figures/ and prints summary tables to stdout.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from lodia.data import load_parquet
from lodia.ldis import (
    LDIS_INDICATORS,
    compute_ldis_failures,
    compute_ldis_score,
    ldis_fail_columns,
    ldis_fail_rates,
)
from lodia.viz import save_fig


def main() -> None:
    cols = ["host_name", "country", "project_id_reported", *ldis_fail_columns()]
    df = load_parquet(columns=cols)
    print(f"Loaded {len(df):,} sites with {len(ldis_fail_columns())} LDIS indicators.")

    fail_rates = ldis_fail_rates(df).sort_values()
    print("\nPer-indicator fail rate (share of sites with value == 0):")
    print(fail_rates.to_string(float_format=lambda x: f"{x:6.1%}"))

    fig, ax = plt.subplots(figsize=(10, 5))
    fail_rates.plot.barh(ax=ax, color="#c44e52")
    ax.set_xlabel("Share of sites flagged")
    ax.set_title("LDIS indicator fail rates")
    ax.xaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1.0))
    out = save_fig(fig, "ldis_indicator_fail_rates.png")
    print(f"Wrote {out}")

    score = compute_ldis_score(df)
    failures = compute_ldis_failures(df)

    print("\nLDIS score distribution (passes, max=10, higher = better):")
    dist = score.value_counts().sort_index()
    pct = dist / dist.sum()
    print(pd.DataFrame({"sites": dist, "share": pct.map(lambda x: f"{x:6.2%}")}).to_string())

    any_fail = (failures > 0).mean()
    print(f"\nShare of sites failing >= 1 indicator: {any_fail:.1%}")
    print(f"Mean LDIS:    {score.mean():.2f} / 10")
    print(f"Median LDIS:  {int(score.median())} / 10")

    fig, ax = plt.subplots(figsize=(8, 5))
    sns.histplot(score, bins=range(0, 12), ax=ax, color="#4c72b0", discrete=True)
    ax.set_xlabel("LDIS score (indicators passed, max=10)")
    ax.set_ylabel("Sites")
    ax.set_title("LDIS score distribution across planting sites")
    out = save_fig(fig, "ldis_score_distribution.png")
    print(f"Wrote {out}")

    df["_any_fail"] = failures > 0
    per_host = (
        df.groupby("host_name")
        .agg(
            sites=("_any_fail", "size"),
            fail_rate=("_any_fail", "mean"),
            mean_ldis=("host_name", lambda _g: 0),  # placeholder, replaced below
        )
        .drop(columns="mean_ldis")
        .sort_values("sites", ascending=False)
        .head(15)
    )
    # mean LDIS per host
    mean_ldis_per_host = score.groupby(df["host_name"]).mean().rename("mean_ldis")
    per_host = per_host.join(mean_ldis_per_host)
    print("\nTop 15 hosts (registries / aggregators) by site count:")
    print(
        per_host.assign(
            fail_rate=lambda d: d.fail_rate.map(lambda x: f"{x:6.1%}"),
            mean_ldis=lambda d: d.mean_ldis.map(lambda x: f"{x:4.2f}"),
        ).to_string()
    )


if __name__ == "__main__":
    main()
