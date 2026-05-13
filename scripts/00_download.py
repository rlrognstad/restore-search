"""Download the LoDIA parquet file from Harvard Dataverse.

Dataset: doi:10.7910/DVN/ZJODGO
File:    updated_LoDIA_Reforestation_Dataset.parquet  (~1.15 GiB)
"""

from __future__ import annotations

import os
import sys

# Use the OS trust store so the download works behind corporate TLS-intercepting
# proxies (Zscaler, Netskope, etc.) whose root CA is in the system store but not
# in certifi's bundle. Must run before `requests` is imported.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:
    system_bundle = "/etc/ssl/certs/ca-certificates.crt"
    if os.path.exists(system_bundle):
        os.environ.setdefault("REQUESTS_CA_BUNDLE", system_bundle)
        os.environ.setdefault("SSL_CERT_FILE", system_bundle)

import requests  # noqa: E402
from tqdm import tqdm  # noqa: E402

from lodia.data import DATA_PATH, DATAVERSE_DOWNLOAD_URL  # noqa: E402


def download(force: bool = False) -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DATA_PATH.exists() and not force:
        size_mb = DATA_PATH.stat().st_size / (1024 * 1024)
        print(f"Already present: {DATA_PATH} ({size_mb:,.1f} MiB). Use --force to redownload.")
        return

    print(f"Downloading parquet from {DATAVERSE_DOWNLOAD_URL}")
    with requests.get(DATAVERSE_DOWNLOAD_URL, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        tmp_path = DATA_PATH.with_suffix(DATA_PATH.suffix + ".part")
        with open(tmp_path, "wb") as f, tqdm(
            total=total, unit="B", unit_scale=True, desc=DATA_PATH.name
        ) as bar:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if chunk:
                    f.write(chunk)
                    bar.update(len(chunk))
        tmp_path.rename(DATA_PATH)
    print(f"Saved to {DATA_PATH}")


if __name__ == "__main__":
    download(force="--force" in sys.argv)
