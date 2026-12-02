"""Dual connector reading ../public-data-gateway Parquet artifacts with offline CSV fallback."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_GATEWAY_ROOT = REPO_ROOT.parent / "public-data-gateway"
DEFAULT_REFERENCE_DIR = REPO_ROOT / "data" / "reference"

_DATASET_MAP = {
    "ana_river_levels": ("data/silver/ana_river_levels.parquet", "ana_river_levels_seed42.csv"),
    "aneel_tariffs": ("data/silver/aneel_tariffs.parquet", "aneel_tou_tariffs.csv"),
    "suframa_pin_ledger": ("data/silver/suframa_pin_ledger.parquet", "suframa_pin_ledger_seed42.csv"),
}


@dataclass(frozen=True)
class GatewaySourceInfo:
    """Metadata describing the resolved source path and mode for a public dataset."""

    dataset: str
    source_mode: str
    path: Path
    row_count: int


class PublicDataGatewayAdapter:
    """Reads ../public-data-gateway local Parquet snapshots or offline seed=42 CSV fixtures."""

    def __init__(
        self,
        gateway_root: Path | None = None,
        reference_dir: Path | None = None,
    ) -> None:
        self._gateway_root = gateway_root or DEFAULT_GATEWAY_ROOT
        self._reference_dir = reference_dir or DEFAULT_REFERENCE_DIR

    def _resolve_source(self, dataset: str) -> tuple[str, Path]:
        parquet_rel, csv_name = _DATASET_MAP[dataset]
        gw_parquet = self._gateway_root / parquet_rel
        if gw_parquet.exists():
            return "public_data_gateway", gw_parquet.resolve()
        return "offline_reference_seed42", (self._reference_dir / csv_name).resolve()

    def _load_dataset(self, dataset: str) -> tuple[GatewaySourceInfo, list[dict[str, Any]]]:
        mode, path = self._resolve_source(dataset)
        if mode == "public_data_gateway":
            conn = duckdb.connect(database=":memory:")
            try:
                rel = conn.execute("SELECT * FROM read_parquet(?)", [str(path)])
                cols = [d[0] for d in rel.description]
                rows = [dict(zip(cols, row, strict=True)) for row in rel.fetchall()]
            finally:
                conn.close()
        else:
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = [dict(r) for r in csv.DictReader(handle)]

        return GatewaySourceInfo(dataset=dataset, source_mode=mode, path=path, row_count=len(rows)), rows

    def load_river_levels(self) -> list[dict[str, Any]]:
        """Load ANA/SNIRH river level observations."""
        _, rows = self._load_dataset("ana_river_levels")
        return rows

    def load_aneel_tariffs(self) -> list[dict[str, Any]]:
        """Load ANEEL/ONS time-of-use tariff schedule."""
        _, rows = self._load_dataset("aneel_tariffs")
        return rows

    def load_suframa_pin_ledger(self) -> list[dict[str, Any]]:
        """Load Suframa PIN & NF-e compliance ledger."""
        _, rows = self._load_dataset("suframa_pin_ledger")
        return rows

    def describe_sources(self) -> list[GatewaySourceInfo]:
        """Return resolved source modes and row counts for all public datasets."""
        return [self._load_dataset(name)[0] for name in _DATASET_MAP]
