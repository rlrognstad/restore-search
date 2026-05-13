"""Geographic distribution: per-country counts and a global scatter map.

Uses site centroids (cheap) rather than full polygons so we do not need to
hydrate 1.29M WKB blobs. Pass --geometry to use real polygons instead.
"""

from __future__ import annotations

import argparse

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from lodia.data import load_geodataframe, load_parquet
from lodia.ldis import compute_ldis_failures, ldis_fail_columns
from lodia.viz import save_fig


def _country_summary(df: pd.DataFrame) -> pd.DataFrame:
    out = (
        df.groupby("country", dropna=False)
        .agg(
            sites=("country", "size"),
            area_sqkm=("site_sqkm_derived", "sum"),
            ldis_fail_share=("_ldis_fail", "mean"),
        )
        .sort_values("sites", ascending=False)
    )
    out["area_sqkm"] = out["area_sqkm"].round(1)
    return out


def main(use_geometry: bool) -> None:
    base_cols = ["country", "site_sqkm_derived", *ldis_fail_columns()]

    if use_geometry:
        gdf = load_geodataframe(columns=base_cols)
        centroids = gdf.geometry.representative_point()
        df = pd.DataFrame(
            {
                "lon": centroids.x,
                "lat": centroids.y,
                **{c: gdf[c].values for c in base_cols},
            }
        )
    else:
        df = load_parquet(columns=base_cols)
        # No lat/lon column was projected; we just skip the scatter plot.
        df["lon"] = np.nan
        df["lat"] = np.nan

    df["_ldis_fail"] = compute_ldis_failures(df) > 0

    summary = _country_summary(df)
    print(f"Countries represented: {summary.shape[0]:,}")
    print(f"Total sites:           {summary['sites'].sum():,}")
    print(f"Total area (sq km):    {summary['area_sqkm'].sum():,.0f}")
    print("\nTop 20 countries by site count:")
    print(
        summary.head(20)
        .assign(ldis_fail_share=lambda d: d.ldis_fail_share.map(lambda x: f"{x:6.1%}"))
        .to_string()
    )

    fig, ax = plt.subplots(figsize=(10, 6))
    top = summary.head(25)
    top["sites"].iloc[::-1].plot.barh(ax=ax, color="#55a868")
    ax.set_xlabel("Sites")
    ax.set_title("Planting sites by country (top 25)")
    out = save_fig(fig, "sites_by_country_top25.png")
    print(f"\nWrote {out}")

    if use_geometry and df["lon"].notna().any():
        fig, ax = plt.subplots(figsize=(12, 6))
        ax.scatter(
            df["lon"], df["lat"], s=0.4, alpha=0.25, c="#4c72b0", linewidths=0
        )
        ax.set_xlim(-180, 180)
        ax.set_ylim(-60, 85)
        ax.set_xlabel("Longitude")
        ax.set_ylabel("Latitude")
        ax.set_title("Global distribution of LoDIA planting sites")
        ax.set_aspect("equal", adjustable="box")
        out = save_fig(fig, "global_site_scatter.png")
        print(f"Wrote {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--geometry",
        action="store_true",
        help="Hydrate WKB polygons to compute centroids and render a global map "
        "(slow, uses several GB of RAM).",
    )
    args = parser.parse_args()
    main(use_geometry=args.geometry)
