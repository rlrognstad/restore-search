"""LDIS (Location Data Integrity Score) indicators.

Per John et al., Scientific Data 2025 (doi:10.1038/s41597-025-05930-9, Table 2),
the LDIS is the **sum of 10 binary indicators** where each indicator is:

    1.0 = PASS  (no issue detected)
    0.0 = FAIL  (issue detected)
    NaN = check not applicable (e.g. no geometry available)

So a higher LDIS means *better* location data integrity, max 10.
"""

from __future__ import annotations

import pandas as pd

# Column name -> short human-readable label describing the FAIL condition.
LDIS_INDICATORS: dict[str, str] = {
    "geometry validity":         "Invalid geometry",
    "perfect_circle_indicator":  "Suspicious perfect-circle shape",
    "admin_area_indicator":      "Polygon matches an admin boundary",
    "stable_cropland_score":     ">=20% stable cropland inside polygon",
    "other_landcover_score":     ">=20% non-forest land cover inside polygon",
    "Intersecting Polygon":      "Overlaps another project",
    "Nesting Polygon":           "Nested inside another project",
    "Road_presence":             ">=10% roads inside polygon",
    "Built_area_presence":       ">=10% built-up area inside polygon",
    "forest_at_planting_glad":   ">=20% pre-existing forest at planting (GLAD)",
}


def ldis_fail_columns() -> list[str]:
    return list(LDIS_INDICATORS.keys())


def _present_cols(df: pd.DataFrame) -> list[str]:
    cols = [c for c in ldis_fail_columns() if c in df.columns]
    if not cols:
        raise KeyError("None of the LDIS indicator columns are present in df.")
    return cols


def compute_ldis_score(df: pd.DataFrame) -> pd.Series:
    """LDIS = number of indicators passed (0 = worst, 10 = best).

    NaN is treated as a pass: per the paper a missing check is "not applicable"
    rather than a failure. This matches the paper's headline "~79% fail at
    least 1 of 10" since that statistic counts explicit 0.0 fails.
    """
    cols = _present_cols(df)
    return df[cols].fillna(1).astype(bool).sum(axis=1).astype("int8")


def compute_ldis_failures(df: pd.DataFrame) -> pd.Series:
    """Number of indicators a site explicitly fails (0 = clean, 10 = all fail)."""
    cols = _present_cols(df)
    return (df[cols] == 0).sum(axis=1).astype("int8")


def ldis_fail_rates(df: pd.DataFrame) -> pd.Series:
    """Per-indicator failure rate: share of sites with value == 0."""
    cols = _present_cols(df)
    return (df[cols] == 0).mean().rename(LDIS_INDICATORS)
