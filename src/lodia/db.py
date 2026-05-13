"""DuckDB queries against the LoDIA parquet.

Provides:
  - get_connection(): a DuckDB connection with the spatial extension loaded.
  - build_projects(): materialize a small (~45k row) project-level parquet
    with rollups (LDIS, NDVI, biomass, area, centroid). Used by the app for
    fast project-level filtering and the map.
  - The site-level view is queried directly off the raw parquet via DuckDB.

The first call to build_projects() takes ~15-30s; results are cached on disk.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from lodia.data import DATA_PATH, REPO_ROOT, _require_data
from lodia.ldis import ldis_fail_columns

DERIVED_DIR = REPO_ROOT / "data" / "derived"
PROJECTS_PATH = DERIVED_DIR / "projects.parquet"


def get_connection(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:", read_only=False)
    con.execute("INSTALL spatial; LOAD spatial;")
    return con


def _ldis_sql_fragments() -> tuple[str, str]:
    """Return (ldis_score_sum_sql, any_fail_predicate_sql).

    NaN handled per paper semantics: missing == not applicable, counts as pass.
    """
    fail_cols = ldis_fail_columns()
    score_sum = " + ".join(
        f'COALESCE("{c}", 1)::INTEGER' for c in fail_cols
    )
    any_fail = " OR ".join(
        f'COALESCE("{c}", 1) = 0' for c in fail_cols
    )
    return score_sum, any_fail


def build_projects(force: bool = False) -> Path:
    """Aggregate sites parquet up to one row per project_id_reported.

    Cached at data/derived/projects.parquet.
    """
    _require_data()
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    if PROJECTS_PATH.exists() and not force:
        return PROJECTS_PATH

    score_sum, any_fail = _ldis_sql_fragments()
    sites_path = str(DATA_PATH)
    con = get_connection()

    con.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW sites_scored AS
        SELECT
            *,
            ({score_sum}) AS ldis_score,
            ({any_fail}) AS any_ldis_fail,
            TRY(ST_Centroid(geometry)) AS site_centroid,
            "NDVI_Polygon_1YearAfter" - "NDVI_Polygon_At_Planting" AS ndvi_delta_1yr,
            "NDVI_Polygon_5YearsAfter" - "NDVI_Polygon_At_Planting" AS ndvi_delta_5yr,
            "NDVI_Buffer_1YearAfter" - "NDVI_Buffer_At_Planting" AS ndvi_buffer_delta_1yr
        FROM read_parquet('{sites_path}')
        """
    )

    project_sql = """
        CREATE OR REPLACE TEMP TABLE projects AS
        SELECT
            project_id_reported AS project_id,
            any_value(host_name) AS host_name,
            mode(country) AS country,
            count(*) AS n_sites,
            sum(site_sqkm_derived) AS total_area_sqkm,
            avg(site_sqkm_derived) AS mean_site_area_sqkm,
            avg(ldis_score) AS mean_ldis,
            min(ldis_score) AS min_ldis,
            avg(CASE WHEN any_ldis_fail THEN 1.0 ELSE 0.0 END) AS share_failing,
            min(planting_date_derived) AS first_planting,
            max(planting_date_derived) AS last_planting,
            avg(TRY_CAST(planting_date_reported AS INTEGER)) AS mean_planting_year,
            mode(species_planted_derived) AS top_species_bucket,
            any_value(url) AS url,
            avg("NDVI_Polygon_At_Planting") AS ndvi_at_planting,
            avg("NDVI_Polygon_1YearAfter") AS ndvi_1yr_after,
            avg("NDVI_Polygon_5YearsAfter") AS ndvi_5yr_after,
            avg(ndvi_delta_1yr) AS ndvi_delta_1yr,
            avg(ndvi_delta_5yr) AS ndvi_delta_5yr,
            avg(ndvi_delta_1yr - ndvi_buffer_delta_1yr) AS ndvi_delta_net_1yr,
            avg("Biomass_change_1year_after") AS biomass_change_1yr,
            avg("Biomass_change_5years_after") AS biomass_change_5yr,
            avg("loss_post_5") AS loss_post_5,
            avg(ST_X(site_centroid)) AS centroid_lon,
            avg(ST_Y(site_centroid)) AS centroid_lat,
            sum(trees_planted_reported) AS trees_planted_reported_sum,
            avg(survival_rate_reported) AS survival_rate_mean,
            count(trees_planted_reported) AS n_sites_with_trees,
            count(survival_rate_reported) AS n_sites_with_survival
        FROM sites_scored
        WHERE project_id_reported IS NOT NULL
        GROUP BY project_id_reported
        ORDER BY n_sites DESC
    """
    con.execute(project_sql)

    out = PROJECTS_PATH
    con.execute(f"COPY projects TO '{out}' (FORMAT PARQUET)")
    return out


def open_app_connection() -> duckdb.DuckDBPyConnection:
    """Connection for the Streamlit app with projects + sites view registered."""
    _require_data()
    if not PROJECTS_PATH.exists():
        build_projects()
    con = get_connection()
    score_sum, any_fail = _ldis_sql_fragments()
    con.execute(
        f"""
        CREATE VIEW sites AS
        SELECT
            *,
            ({score_sum}) AS ldis_score,
            ({any_fail}) AS any_ldis_fail
        FROM read_parquet('{DATA_PATH}')
        """
    )
    con.execute(f"CREATE VIEW projects AS SELECT * FROM read_parquet('{PROJECTS_PATH}')")
    return con
