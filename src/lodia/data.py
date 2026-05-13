"""Loading and basic shaping of the LoDIA parquet."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data" / "raw"
DATA_PATH = DATA_DIR / "updated_LoDIA_Reforestation_Dataset.parquet"

DATAVERSE_FILE_ID = 12556067
DATAVERSE_DOWNLOAD_URL = (
    f"https://dataverse.harvard.edu/api/access/datafile/{DATAVERSE_FILE_ID}"
)
DATAVERSE_PERSISTENT_ID = "doi:10.7910/DVN/ZJODGO"


def _require_data() -> Path:
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Parquet not found at {DATA_PATH}. Run `uv run scripts/00_download.py`."
        )
    return DATA_PATH


def parquet_schema() -> list[tuple[str, str]]:
    """Return (name, type-as-str) pairs without reading row data."""
    path = _require_data()
    schema = pq.read_schema(path)
    return [(f.name, str(f.type)) for f in schema]


def load_parquet(
    columns: Iterable[str] | None = None,
    *,
    filters: list | None = None,
) -> pd.DataFrame:
    """Load the LoDIA parquet (optionally projecting columns / pushing filters)."""
    path = _require_data()
    cols = list(columns) if columns is not None else None
    table = pq.read_table(path, columns=cols, filters=filters)
    return table.to_pandas()


def load_geodataframe(
    columns: Iterable[str] | None = None,
    *,
    filters: list | None = None,
    crs: str = "EPSG:4326",
):
    """Load the LoDIA parquet and parse the WKB `geometry` column into a GeoDataFrame.

    The `geometry` column is stored as Well-Known Binary; geopandas does not yet
    expose `read_parquet` for non-geoparquet files, so we hydrate manually.
    """
    import geopandas as gpd
    from shapely import wkb

    cols = list(columns) if columns is not None else None
    if cols is not None and "geometry" not in cols:
        cols = [*cols, "geometry"]

    df = load_parquet(columns=cols, filters=filters)
    geometry = df["geometry"].map(lambda b: wkb.loads(b) if b is not None else None)
    return gpd.GeoDataFrame(df.drop(columns=["geometry"]), geometry=geometry, crs=crs)
