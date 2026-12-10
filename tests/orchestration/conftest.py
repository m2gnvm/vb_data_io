"""Importing the Dagster definitions sets dbt env vars from VBDATA_DATA_DIR and may
run `dbt parse`; point the data dir at a temporary folder first."""

import os
import tempfile

os.environ["VBDATA_DATA_DIR"] = tempfile.mkdtemp(prefix="vbdata-dagster-")
