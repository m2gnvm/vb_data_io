"""Runtime settings, read from environment variables (see ``.env.example``)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_USER_AGENT = "vbdata/0.1 (non-commercial volleyball research crawler)"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str
    log_json: bool
    user_agent: str
    request_interval_s: float

    @property
    def bronze_dir(self) -> Path:
        return self.data_dir / "bronze"

    @property
    def lakehouse_dir(self) -> Path:
        """Iceberg catalog (SQLite) and warehouse for Silver tables."""
        return self.data_dir / "lakehouse"

    @property
    def gold_path(self) -> Path:
        """DuckDB database that dbt builds the Gold models into."""
        return self.data_dir / "gold" / "vbdata.duckdb"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            data_dir=Path(os.environ.get("VBDATA_DATA_DIR", "./data")),
            log_level=os.environ.get("VBDATA_LOG_LEVEL", "INFO").upper(),
            log_json=os.environ.get("VBDATA_LOG_JSON", "false").lower() in {"1", "true", "yes"},
            user_agent=os.environ.get("VBDATA_USER_AGENT", DEFAULT_USER_AGENT),
            request_interval_s=float(os.environ.get("VBDATA_REQUEST_INTERVAL_S", "1.0")),
        )
