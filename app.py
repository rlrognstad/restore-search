"""Restoration practice intelligence — search projects & sites with criteria.

    uv run streamlit run app.py
"""

from __future__ import annotations

from typing import Any

import altair as alt
import duckdb
import folium
import pandas as pd
import streamlit as st
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium

from lodia.db import open_app_connection
from lodia.ldis import LDIS_INDICATORS, ldis_fail_columns

st.set_page_config(page_title="LoDIA restoration search", layout="wide")


@st.cache_resource
def get_con() -> duckdb.DuckDBPyConnection:
    return open_app_connection()


@st.cache_data(show_spinner=False)
def list_countries() -> list[str]:
    con = get_con()
    rows = con.execute(
        "SELECT country FROM projects WHERE country IS NOT NULL "
        "GROUP BY country ORDER BY count(*) DESC"
    ).fetchall()
    return [r[0] for r in rows]


@st.cache_data(show_spinner=False)
def list_hosts() -> list[str]:
    con = get_con()
    rows = con.execute(
        "SELECT host_name FROM projects WHERE host_name IS NOT NULL "
        "GROUP BY host_name ORDER BY count(*) DESC"
    ).fetchall()
    return [r[0] for r in rows]


@st.cache_data(show_spinner=False)
def list_species(limit: int = 50) -> list[str]:
    con = get_con()
    rows = con.execute(
        f"SELECT top_species_bucket FROM projects "
        f"WHERE top_species_bucket IS NOT NULL "
        f"GROUP BY top_species_bucket ORDER BY count(*) DESC LIMIT {limit}"
    ).fetchall()
    return [r[0] for r in rows]


@st.cache_data(show_spinner=False)
def project_year_range() -> tuple[int, int]:
    con = get_con()
    row = con.execute(
        "SELECT min(mean_planting_year)::INT, max(mean_planting_year)::INT "
        "FROM projects WHERE mean_planting_year IS NOT NULL"
    ).fetchone()
    return (row[0] or 1990, row[1] or 2024)


def _filter_sidebar() -> dict[str, Any]:
    st.sidebar.header("Filters")

    unit = st.sidebar.radio(
        "Search unit",
        ("Projects", "Sites"),
        horizontal=True,
        help="Projects = aggregate per project_id (~6.3k). "
             "Sites = individual polygons (~1.29M).",
    )

    with st.sidebar.expander("Where", expanded=True):
        countries = st.multiselect("Country (any)", options=list_countries())
        col1, col2 = st.columns(2)
        with col1:
            min_sites = st.number_input("Min sites", min_value=1, value=1, step=1)
        with col2:
            min_area = st.number_input(
                "Min total area (km²)", min_value=0.0, value=0.0, step=1.0
            )

    with st.sidebar.expander("When + who", expanded=True):
        yr_lo, yr_hi = project_year_range()
        year_range = st.slider(
            "Mean planting year",
            min_value=yr_lo, max_value=yr_hi, value=(yr_lo, yr_hi),
        )
        hosts = st.multiselect("Host / registry", options=list_hosts())
        species = st.multiselect(
            "Species bucket (top 50)",
            options=list_species(50),
            help="Coarse derived buckets like 'native and non-native trees'",
        )
        text = st.text_input("Project ID contains", value="")

    with st.sidebar.expander("Data integrity (LDIS)", expanded=False):
        min_ldis = st.slider(
            "Minimum mean LDIS (max 10)",
            min_value=0.0, max_value=10.0, value=0.0, step=0.5,
        )
        max_share_failing = st.slider(
            "Max share of sites failing ≥1 indicator",
            min_value=0.0, max_value=1.0, value=1.0, step=0.05,
        )
        require_passing = st.multiselect(
            "Require project's sites to pass on average:",
            options=ldis_fail_columns(),
            format_func=lambda c: LDIS_INDICATORS[c],
            help="Each selected indicator requires avg(indicator) > 0.5 across the project.",
        )

    with st.sidebar.expander("Outcomes", expanded=False):
        ndvi_window = st.radio(
            "NDVI Δ window", ("1-year", "5-year"), horizontal=True,
            help="Mean polygon NDVI after − at planting",
        )
        ndvi_delta_min = st.slider(
            f"Min NDVI Δ ({ndvi_window})",
            min_value=-0.5, max_value=0.5, value=-0.5, step=0.01,
        )
        require_no_post_loss = st.checkbox(
            "No post-planting forest loss (loss_post_5 = 0)", value=False
        )
        require_biomass_gain = st.checkbox(
            "Biomass gain after planting (5y > 0)", value=False
        )

    return {
        "unit": unit, "countries": countries,
        "min_sites": int(min_sites), "min_area": float(min_area),
        "year_range": year_range, "hosts": hosts, "species": species,
        "text": text.strip(),
        "min_ldis": float(min_ldis),
        "max_share_failing": float(max_share_failing),
        "require_passing": require_passing,
        "ndvi_window": ndvi_window,
        "ndvi_delta_min": float(ndvi_delta_min),
        "require_no_post_loss": bool(require_no_post_loss),
        "require_biomass_gain": bool(require_biomass_gain),
    }


def _build_project_query(f: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    where: list[str] = []
    params: dict[str, Any] = {}
    if f["countries"]:
        where.append("country IN $countries"); params["countries"] = f["countries"]
    if f["hosts"]:
        where.append("host_name IN $hosts"); params["hosts"] = f["hosts"]
    if f["species"]:
        where.append("top_species_bucket IN $species"); params["species"] = f["species"]
    if f["text"]:
        where.append("project_id ILIKE $text"); params["text"] = f"%{f['text']}%"
    where.append("n_sites >= $min_sites"); params["min_sites"] = f["min_sites"]
    if f["min_area"] > 0:
        where.append("total_area_sqkm >= $min_area"); params["min_area"] = f["min_area"]
    where.append(
        "(mean_planting_year IS NULL OR mean_planting_year BETWEEN $yr_lo AND $yr_hi)"
    )
    params["yr_lo"], params["yr_hi"] = f["year_range"]
    where.append("mean_ldis >= $min_ldis"); params["min_ldis"] = f["min_ldis"]
    where.append("share_failing <= $max_share_failing")
    params["max_share_failing"] = f["max_share_failing"]
    ndvi_col = "ndvi_delta_1yr" if f["ndvi_window"] == "1-year" else "ndvi_delta_5yr"
    if f["ndvi_delta_min"] > -0.5:
        where.append(f"{ndvi_col} >= $ndvi_min")
        params["ndvi_min"] = f["ndvi_delta_min"]
    if f["require_no_post_loss"]:
        where.append("(loss_post_5 IS NULL OR loss_post_5 = 0)")
    if f["require_biomass_gain"]:
        where.append("biomass_change_5yr > 0")

    sql = "SELECT * FROM projects"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY n_sites DESC"
    return sql, params


def _build_site_query(f: dict[str, Any], limit: int = 10_000) -> tuple[str, dict[str, Any]]:
    cols = [
        "site_id_created",
        "project_id_reported AS project_id",
        "host_name", "country", "planting_date_derived", "site_sqkm_derived",
        "ldis_score", "any_ldis_fail",
        '"NDVI_Polygon_At_Planting" AS ndvi_at_planting',
        '"NDVI_Polygon_1YearAfter" AS ndvi_1yr_after',
        '"NDVI_Polygon_5YearsAfter" AS ndvi_5yr_after',
        '"loss_post_5" AS loss_post_5',
        "trees_planted_reported", "survival_rate_reported",
        "species_planted_derived",
    ]
    where: list[str] = []
    params: dict[str, Any] = {}
    if f["countries"]:
        where.append("country IN $countries"); params["countries"] = f["countries"]
    if f["hosts"]:
        where.append("host_name IN $hosts"); params["hosts"] = f["hosts"]
    if f["species"]:
        where.append("species_planted_derived IN $species")
        params["species"] = f["species"]
    if f["text"]:
        where.append("project_id_reported ILIKE $text"); params["text"] = f"%{f['text']}%"
    where.append("site_sqkm_derived IS NOT NULL")
    where.append("ldis_score >= $min_ldis_site")
    params["min_ldis_site"] = int(f["min_ldis"])
    if f["min_area"] > 0:
        where.append("site_sqkm_derived >= $min_area"); params["min_area"] = f["min_area"]
    if f["require_no_post_loss"]:
        where.append('("loss_post_5" IS NULL OR "loss_post_5" = 0)')
    if f["require_biomass_gain"]:
        where.append('"Biomass_change_5years_after" > 0')
    ndvi_col = (
        '"NDVI_Polygon_1YearAfter" - "NDVI_Polygon_At_Planting"'
        if f["ndvi_window"] == "1-year"
        else '"NDVI_Polygon_5YearsAfter" - "NDVI_Polygon_At_Planting"'
    )
    if f["ndvi_delta_min"] > -0.5:
        where.append(f"({ndvi_col}) >= $ndvi_min")
        params["ndvi_min"] = f["ndvi_delta_min"]
    sql = f"SELECT {', '.join(cols)} FROM sites"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" LIMIT {limit}"
    return sql, params


def _to_geojson_centroids(df: pd.DataFrame) -> str:
    import json
    features = []
    for _, r in df.iterrows():
        if pd.isna(r.get("centroid_lon")) or pd.isna(r.get("centroid_lat")):
            continue
        props = {
            k: (None if pd.isna(v) else v)
            for k, v in r.items() if k not in {"centroid_lon", "centroid_lat"}
        }
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [float(r["centroid_lon"]), float(r["centroid_lat"])],
            },
            "properties": props,
        })
    return json.dumps({"type": "FeatureCollection", "features": features})


def _render_table(df: pd.DataFrame, unit: str) -> None:
    st.write(f"**{len(df):,}** {unit.lower()} match")
    st.dataframe(df, width="stretch", height=420)
    col1, col2 = st.columns(2)
    with col1:
        st.download_button(
            "Download CSV",
            df.to_csv(index=False).encode("utf-8"),
            file_name=f"lodia_{unit.lower()}.csv",
            mime="text/csv",
        )
    with col2:
        if {"centroid_lon", "centroid_lat"}.issubset(df.columns):
            st.download_button(
                "Download GeoJSON (centroids)",
                _to_geojson_centroids(df),
                file_name=f"lodia_{unit.lower()}.geojson",
                mime="application/geo+json",
            )


def _render_map(df: pd.DataFrame, max_points: int = 2000) -> None:
    if "centroid_lon" not in df.columns or "centroid_lat" not in df.columns:
        st.info("Map is only available for project-level results.")
        return
    pts = df.dropna(subset=["centroid_lon", "centroid_lat"])
    if pts.empty:
        st.warning("No mappable rows in current filter.")
        return
    truncated = len(pts) > max_points
    plot = pts.head(max_points)
    m = folium.Map(
        location=[plot["centroid_lat"].mean(), plot["centroid_lon"].mean()],
        zoom_start=2,
    )
    cluster = MarkerCluster().add_to(m)
    for _, r in plot.iterrows():
        popup = (
            f"<b>{r.get('project_id', '')}</b><br>"
            f"host: {r.get('host_name', '')}<br>"
            f"country: {r.get('country', '')}<br>"
            f"sites: {int(r.get('n_sites', 0))}<br>"
            f"mean LDIS: {r.get('mean_ldis', float('nan')):.2f}"
        )
        folium.CircleMarker(
            location=[r["centroid_lat"], r["centroid_lon"]],
            radius=4, popup=popup, color="#4c72b0", fill=True, fill_opacity=0.7,
        ).add_to(cluster)
    if truncated:
        st.caption(f"Showing {max_points:,} of {len(pts):,} matches on map.")
    st_folium(m, height=520, use_container_width=True, returned_objects=[])


def _render_stats(df: pd.DataFrame, unit: str) -> None:
    if df.empty:
        st.info("No rows.")
        return
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(unit, f"{len(df):,}")
    if "n_sites" in df.columns:
        c2.metric("Total sites", f"{int(df['n_sites'].sum()):,}")
    elif "site_sqkm_derived" in df.columns:
        c2.metric("Sites", f"{len(df):,}")
    if "total_area_sqkm" in df.columns:
        c3.metric("Total area (km²)", f"{df['total_area_sqkm'].sum():,.0f}")
    elif "site_sqkm_derived" in df.columns:
        c3.metric("Total area (km²)", f"{df['site_sqkm_derived'].sum():,.1f}")
    if "mean_ldis" in df.columns:
        c4.metric("Mean LDIS", f"{df['mean_ldis'].mean():.2f}")
    elif "ldis_score" in df.columns:
        c4.metric("Mean LDIS", f"{df['ldis_score'].mean():.2f}")

    if "mean_ldis" in df.columns:
        chart = (
            alt.Chart(df.dropna(subset=["mean_ldis"]))
            .mark_bar()
            .encode(
                alt.X("mean_ldis:Q", bin=alt.Bin(maxbins=20), title="Mean LDIS"),
                alt.Y("count()", title="Projects"),
            )
        )
        st.altair_chart(chart, width="stretch")
    elif "ldis_score" in df.columns:
        chart = (
            alt.Chart(df.dropna(subset=["ldis_score"]))
            .mark_bar()
            .encode(
                alt.X("ldis_score:O", title="LDIS score"),
                alt.Y("count()", title="Sites"),
            )
        )
        st.altair_chart(chart, width="stretch")


def _render_project_detail(project_id: str) -> None:
    con = get_con()
    proj = con.execute("SELECT * FROM projects WHERE project_id = ?", [project_id]).fetchdf()
    if proj.empty:
        st.warning(f"Project '{project_id}' not found.")
        return
    row = proj.iloc[0]
    st.subheader(row["project_id"])
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Host", row.get("host_name") or "—")
    c2.metric("Country", row.get("country") or "—")
    c3.metric("Sites", f"{int(row['n_sites']):,}")
    c4.metric("Mean LDIS", f"{row['mean_ldis']:.2f}")

    st.write(f"**URL:** {row.get('url') or '—'}")
    st.write(f"**Top species bucket:** {row.get('top_species_bucket') or '—'}")
    st.write(
        f"**Planting window:** {row.get('first_planting') or '—'} → "
        f"{row.get('last_planting') or '—'}"
    )

    sites = con.execute(
        """
        SELECT
            site_id_created, site_sqkm_derived, ldis_score, planting_date_derived,
            "NDVI_Polygon_At_Planting" AS ndvi_at_planting,
            "NDVI_Polygon_1YearAfter" AS ndvi_1yr_after,
            "NDVI_Polygon_5YearsAfter" AS ndvi_5yr_after,
            "Biomass_change_5years_after" AS biomass_change_5yr,
            "loss_post_5" AS loss_post_5
        FROM sites
        WHERE project_id_reported = ?
        """,
        [project_id],
    ).fetchdf()
    st.write(f"### Sites ({len(sites):,})")

    if not sites.empty:
        means = (
            sites[["ndvi_at_planting", "ndvi_1yr_after", "ndvi_5yr_after"]]
            .mean()
            .reset_index()
        )
        means.columns = ["phase", "ndvi"]
        means["phase"] = means["phase"].map({
            "ndvi_at_planting": "At planting",
            "ndvi_1yr_after": "1y after",
            "ndvi_5yr_after": "5y after",
        })
        chart = (
            alt.Chart(means).mark_line(point=True)
            .encode(
                x=alt.X("phase:N", sort=["At planting", "1y after", "5y after"]),
                y=alt.Y("ndvi:Q", title="Mean NDVI (across project sites)"),
            )
        )
        st.altair_chart(chart, width="stretch")

    st.dataframe(sites, width="stretch", height=360)


def main() -> None:
    st.title("🌳 LoDIA restoration practice search")
    st.caption(
        "Search the LoDIA global reforestation dataset "
        "([John et al., Scientific Data 2025](https://doi.org/10.1038/s41597-025-05930-9)) "
        "by data integrity, geography, time, and remote-sensing outcomes."
    )

    selected = st.query_params.get("project")
    if selected:
        if st.button("← back to search"):
            st.query_params.clear()
            st.rerun()
        _render_project_detail(selected)
        return

    f = _filter_sidebar()
    con = get_con()

    if f["unit"] == "Projects":
        sql, params = _build_project_query(f)
    else:
        sql, params = _build_site_query(f)
    df = con.execute(sql, params).fetchdf()

    tab_table, tab_map, tab_stats, tab_detail = st.tabs(
        ["Table", "Map", "Stats", "Project detail"]
    )
    with tab_table:
        _render_table(df, f["unit"])
    with tab_map:
        if f["unit"] == "Projects":
            _render_map(df)
        else:
            st.info("Map view is project-level. Switch to Projects to map results.")
    with tab_stats:
        _render_stats(df, f["unit"])
    with tab_detail:
        if f["unit"] == "Projects" and not df.empty:
            ids = df["project_id"].dropna().head(200).tolist()
            picked = st.selectbox("Pick a project", options=ids)
            if picked:
                _render_project_detail(picked)
                st.caption(f"Direct link: `?project={picked}` — bookmarkable URL.")
        else:
            st.info("Switch to Projects and run a search to inspect a single project.")


if __name__ == "__main__":
    main()
