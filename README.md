# restore-search

Analysis of the **LoDIA** global reforestation dataset from
John et al., *A Global Dataset of Location Data Integrity-Assessed Reforestation Efforts*,
Scientific Data (2025), [doi:10.1038/s41597-025-05930-9](https://doi.org/10.1038/s41597-025-05930-9).

The dataset covers **1,289,068 planting sites from 45,628 projects over 33 years**
and includes the authors' Location Data Integrity Score (LDIS) and a wealth of
auxiliary geospatial features (NDVI/SAVI/NDRE time series, tree-cover history,
biomass change, climate, road / built-area presence, etc.).

Data: Harvard Dataverse [doi:10.7910/DVN/ZJODGO](https://doi.org/10.7910/DVN/ZJODGO),
CC0 1.0. This repo pulls only the consolidated 1.2 GiB parquet — not the
per-site Sentinel-2 TIFFs.

## Setup

Requires [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync
```

Geopandas depends on system GDAL; on Debian/Ubuntu install
`libgdal-dev` first if `uv sync` fails on `pyogrio`.

## Usage

```bash
# 1. Download the parquet (~1.15 GiB) into data/raw/
uv run scripts/00_download.py

# 2. Inspect schema + sample rows
uv run scripts/01_explore.py

# 3. LDIS distribution and per-indicator fail rates
uv run scripts/02_ldis_analysis.py

# 4. Per-country counts; pass --geometry for a global scatter map
uv run scripts/03_geographic.py [--geometry]

# 5. Sites planted per year + LDIS fail rate over time
uv run scripts/04_temporal.py

# 6. Intervention cohort (P4P sites with reported tree counts + survival)
uv run scripts/05_intervention_subset.py
```

Figures are written to `figures/`.

## Search app (local)

A Streamlit app for browsing the dataset by criteria — geography, time,
host/registry, data integrity, and remote-sensing outcomes.

```bash
uv run streamlit run app.py
```

First run precomputes a project-level aggregate parquet
(`data/derived/projects.parquet`, ~0.4 MB, ~3 s build). The app then
queries the raw site parquet via DuckDB; only filtered rows are pulled
into memory.

Features:

- **Toggle** between **Projects** (~6.3k, aggregated) and **Sites** (~1.29M).
- **Filters**: country, project size, planting year, host, species bucket,
  text search, LDIS thresholds (overall and per-indicator), NDVI Δ window,
  post-planting forest loss, biomass gain.
- **Views**: sortable table with CSV/GeoJSON export, clustered map of
  project centroids, summary metrics + LDIS histogram, and a project
  detail page (URL-addressable as `?project=<id>`).

Note: the consolidated parquet contains **6,321 distinct projects** —
the paper's headline 45,628 figure refers to a finer granularity that
was not preserved during consolidation. Site count (1,289,068) matches.

## Layout

```
src/lodia/        # importable helpers (data loading, LDIS scoring, plotting)
scripts/          # numbered, runnable analysis scripts
data/raw/         # parquet drops here (gitignored)
figures/          # script output (gitignored)
```

## LDIS indicators

Each indicator is binary: **`1.0` = PASS** (no issue), **`0.0` = FAIL** (issue
detected), **`NaN` = check not applicable**. The LDIS is the *sum of passes*
(max 10, higher = better integrity). The paper's headline finding is that
~79% of sites fail at least one of these 10 checks.

| Column                    | Fail condition (value == 0)                    |
|---------------------------|------------------------------------------------|
| `geometry validity`       | Invalid / non-closed geometry                  |
| `perfect_circle_indicator`| >=95% circularity (likely buffered point)      |
| `admin_area_indicator`    | >98% overlap with a GADM admin boundary        |
| `stable_cropland_score`   | >=20% stable cropland inside polygon           |
| `other_landcover_score`   | >=20% non-forest land cover inside polygon     |
| `Intersecting Polygon`    | Overlaps another project's polygon             |
| `Nesting Polygon`         | Nested inside another project's polygon        |
| `Road_presence`           | >=10% roads inside polygon                     |
| `Built_area_presence`     | >=10% built-up area inside polygon             |
| `forest_at_planting_glad` | >=20% pre-existing forest at planting (GLAD)   |
