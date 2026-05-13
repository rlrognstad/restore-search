"""Characterize the small subset of sites with reported intervention data.

Filters to sites with BOTH `trees_planted_reported` and `survival_rate_reported`
(~2,400 sites, almost entirely Plant-for-the-Planet) and explores:

  - Planting density (trees / ha) using the geometry-derived area
  - Survival rate distribution and per-host breakdown
  - Survival vs LDIS (does data integrity correlate with reported success?)
  - Survival vs satellite NDVI change in the year after planting

Outputs PNGs into figures/ and prints summary tables to stdout.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lodia.data import load_parquet
from lodia.ldis import compute_ldis_score, ldis_fail_columns
from lodia.viz import save_fig

# Columns we need for this analysis.
INTERVENTION_COLS = [
    "host_name",
    "country",
    "trees_planted_reported",
    "survival_rate_reported",
    "site_sqkm_derived",
    "site_sqkm_reported",
    "species_planted_derived",
    "planting_date_derived",
    "NDVI_Polygon_At_Planting",
    "NDVI_Polygon_1YearAfter",
    "NDVI_Polygon_2YearsAfter",
    "NDVI_Buffer_At_Planting",
    "NDVI_Buffer_1YearAfter",
]


def _load_cohort() -> pd.DataFrame:
    cols = INTERVENTION_COLS + ldis_fail_columns()
    df = load_parquet(columns=cols)
    df["ldis_score"] = compute_ldis_score(df)
    mask = df["trees_planted_reported"].notna() & df["survival_rate_reported"].notna()
    cohort = df.loc[mask].copy()
    # Survival is stored as 0..100; normalize to fraction for plotting clarity.
    cohort["survival_frac"] = cohort["survival_rate_reported"].clip(0, 100) / 100.0
    # Planting density: trees per hectare (1 km^2 = 100 ha).
    area_ha = cohort["site_sqkm_derived"] * 100.0
    with np.errstate(divide="ignore", invalid="ignore"):
        cohort["trees_per_ha"] = cohort["trees_planted_reported"] / area_ha
    # NDVI change in the polygon, and net change subtracting buffer drift.
    cohort["ndvi_delta_polygon"] = (
        cohort["NDVI_Polygon_1YearAfter"] - cohort["NDVI_Polygon_At_Planting"]
    )
    cohort["ndvi_delta_buffer"] = (
        cohort["NDVI_Buffer_1YearAfter"] - cohort["NDVI_Buffer_At_Planting"]
    )
    cohort["ndvi_delta_net"] = cohort["ndvi_delta_polygon"] - cohort["ndvi_delta_buffer"]
    return cohort


def _print_overview(cohort: pd.DataFrame) -> None:
    print(f"Intervention cohort: {len(cohort):,} sites "
          f"(trees_planted AND survival_rate both reported)")
    print("\nHost breakdown:")
    print(cohort["host_name"].value_counts().to_string())

    print("\nTop countries:")
    print(cohort["country"].value_counts().head(10).to_string())


def _summarize(cohort: pd.DataFrame) -> None:
    def q(s: pd.Series) -> str:
        return (
            f"n={s.notna().sum():>5,d}  "
            f"p25={s.quantile(0.25):>10,.2f}  "
            f"p50={s.median():>10,.2f}  "
            f"p75={s.quantile(0.75):>10,.2f}"
        )

    print("\nReported intervention values:")
    print(f"  trees_planted_reported   {q(cohort['trees_planted_reported'])}")
    print(f"  survival_rate (%)        {q(cohort['survival_rate_reported'])}")
    print(f"  site_sqkm_derived        {q(cohort['site_sqkm_derived'])}")
    print(f"  trees_per_ha             {q(cohort['trees_per_ha'])}")

    print("\nLDIS within the cohort:")
    print(f"  mean LDIS score (max 10): {cohort['ldis_score'].mean():.2f}")
    print(f"  median LDIS score:        {int(cohort['ldis_score'].median())}")
    print(f"  share failing >=1 check:  {(cohort['ldis_score'] < 10).mean():.1%}")


def _plot_distributions(cohort: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 4))

    axes[0].hist(cohort["survival_rate_reported"].dropna(), bins=40, color="#55a868")
    axes[0].set_xlabel("Reported survival rate (%)")
    axes[0].set_ylabel("Sites")
    axes[0].set_title("Survival distribution")

    trees = cohort["trees_planted_reported"].dropna()
    trees = trees[trees > 0]
    axes[1].hist(np.log10(trees), bins=40, color="#4c72b0")
    axes[1].set_xlabel(r"$\log_{10}$(trees planted)")
    axes[1].set_ylabel("Sites")
    axes[1].set_title("Trees planted (log10)")

    density = cohort["trees_per_ha"].replace([np.inf, -np.inf], np.nan).dropna()
    density = density[(density > 0) & (density < 1e6)]
    axes[2].hist(np.log10(density), bins=40, color="#c44e52")
    axes[2].set_xlabel(r"$\log_{10}$(trees / hectare)")
    axes[2].set_ylabel("Sites")
    axes[2].set_title("Planting density")

    out = save_fig(fig, "intervention_distributions.png")
    print(f"\nWrote {out}")
    print(f"  trees/ha summary (positive, < 1e6 outliers removed): "
          f"n={len(density):,}, median={density.median():,.0f}, mean={density.mean():,.0f}")


def _plot_survival_vs_ldis(cohort: pd.DataFrame) -> None:
    grp = (
        cohort.groupby("ldis_score")["survival_rate_reported"]
        .agg(["count", "mean", "median"])
        .rename(columns={"count": "sites", "mean": "mean_survival", "median": "median_survival"})
    )
    print("\nSurvival by LDIS score (within cohort):")
    print(grp.to_string(float_format=lambda x: f"{x:6.2f}"))

    fig, ax = plt.subplots(figsize=(8, 5))
    cohort.plot.scatter(
        x="ldis_score",
        y="survival_rate_reported",
        ax=ax,
        alpha=0.25,
        s=15,
        color="#4c72b0",
    )
    grp_idx = grp.index.astype(int)
    ax.plot(grp_idx, grp["mean_survival"], color="#c44e52", marker="o", label="mean")
    ax.plot(grp_idx, grp["median_survival"], color="#dd8452", marker="s", label="median")
    ax.set_xlabel("LDIS score (passes, max=10)")
    ax.set_ylabel("Reported survival rate (%)")
    ax.set_title("Reported survival vs LDIS — intervention cohort")
    ax.legend()
    out = save_fig(fig, "intervention_survival_vs_ldis.png")
    print(f"Wrote {out}")


def _plot_survival_vs_ndvi(cohort: pd.DataFrame) -> None:
    valid = cohort.dropna(subset=["survival_rate_reported", "ndvi_delta_net"])
    if len(valid) < 50:
        print("\nNot enough rows with NDVI deltas to plot.")
        return

    corr_polygon = valid["survival_rate_reported"].corr(valid["ndvi_delta_polygon"])
    corr_net = valid["survival_rate_reported"].corr(valid["ndvi_delta_net"])
    print("\nSurvival vs NDVI change (1yr after - at planting):")
    print(f"  Pearson r (polygon NDVI delta):     {corr_polygon:+.3f}  (n={len(valid):,})")
    print(f"  Pearson r (polygon minus buffer):   {corr_net:+.3f}")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].scatter(
        valid["ndvi_delta_polygon"], valid["survival_rate_reported"],
        s=10, alpha=0.3, color="#4c72b0",
    )
    axes[0].set_xlabel("NDVI 1yr-after − at-planting (polygon)")
    axes[0].set_ylabel("Reported survival (%)")
    axes[0].set_title(f"Survival vs polygon NDVI Δ  (r = {corr_polygon:+.3f})")

    axes[1].scatter(
        valid["ndvi_delta_net"], valid["survival_rate_reported"],
        s=10, alpha=0.3, color="#55a868",
    )
    axes[1].axvline(0, color="black", linewidth=0.5, linestyle="--")
    axes[1].set_xlabel("NDVI Δ polygon − NDVI Δ buffer")
    axes[1].set_ylabel("Reported survival (%)")
    axes[1].set_title(f"Survival vs net NDVI Δ  (r = {corr_net:+.3f})")

    out = save_fig(fig, "intervention_survival_vs_ndvi.png")
    print(f"Wrote {out}")


def main() -> None:
    cohort = _load_cohort()
    _print_overview(cohort)
    _summarize(cohort)
    _plot_distributions(cohort)
    _plot_survival_vs_ldis(cohort)
    _plot_survival_vs_ndvi(cohort)


if __name__ == "__main__":
    main()
