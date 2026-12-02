"""End-to-end SLA benchmark (< 60s) covering simulation, Bronze, dbt Gold, and SRE bridge."""

from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any

from zfm_industrial_oee import ZfmIndustrialOee

SLA_MAX_SECONDS = 60.0


def run_benchmark(
    workspace_dir: Path,
    *,
    seed: int = 42,
    frames_per_device: int = 120,
) -> dict[str, Any]:
    """Run full E2E pipeline + Gold queries + SRE dry-run and evaluate < 60s SLA."""
    t0 = time.perf_counter()
    svc = ZfmIndustrialOee(workspace_dir=workspace_dir)
    ingest_res = svc.ingest_and_build(
        seed=seed, frames_per_device=frames_per_device, run_dbt=True
    )
    oee_rows = svc.oee_summary()
    downtime_rows = svc.downtime_mtbf()
    fluvial_rows = svc.fluvial_risk()
    pin_rows = svc.pin_compliance()
    sre_res = svc.sre_alerts(execute=False)
    elapsed = round(time.perf_counter() - t0, 3)

    return {
        "elapsed_sec": elapsed,
        "sla_limit_sec": SLA_MAX_SECONDS,
        "sla_passed": elapsed < SLA_MAX_SECONDS,
        "ingest": ingest_res,
        "gold_row_counts": {
            "oee": len(oee_rows),
            "downtime": len(downtime_rows),
            "fluvial": len(fluvial_rows),
            "pin": len(pin_rows),
        },
        "sre_planned_count": sre_res["planned_count"],
    }


def main() -> int:
    """CLI entry point printing JSON benchmark summary."""
    with tempfile.TemporaryDirectory(prefix="zio_bench_", ignore_cleanup_errors=True) as tmp_dir:
        res = run_benchmark(Path(tmp_dir))
    print(json.dumps(res, indent=2))
    return 0 if res["sla_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
