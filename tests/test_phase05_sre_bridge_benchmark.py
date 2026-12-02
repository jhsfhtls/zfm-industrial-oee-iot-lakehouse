"""Phase 05 tests: SRE bridge (--dry-run, HumanConfirmationError, replay idempotency) & E2E SLA."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from scripts.benchmark_e2e import run_benchmark
from typer.testing import CliRunner

from zfm_industrial_oee import ZfmIndustrialOee
from zfm_industrial_oee.api import create_app
from zfm_industrial_oee.cli import app as cli_app
from zfm_industrial_oee.exceptions import HumanConfirmationError
from zfm_industrial_oee.mcp_server import ZioMcpServer


def _extract_mcp_payload(resp: dict) -> object:
    text = resp["result"]["content"][0]["text"]
    inner = re.sub(r"^<untrusted_data[^>]*>\n|\n</untrusted_data>$", "", text)
    return json.loads(inner)


def test_sre_bridge_dry_run_confirmation_replay_and_parity(tmp_path: Path) -> None:
    """Verify dry-run default, HumanConfirmationError, replay idempotency, and 4x parity."""
    svc = ZfmIndustrialOee(workspace_dir=tmp_path)
    svc.ingest_and_build(seed=42, frames_per_device=60, run_dbt=True)

    sdk_dry = svc.sre_alerts()
    assert sdk_dry["mode"] == "dry_run" and sdk_dry["external_dispatched"] == 0
    assert sdk_dry["planned_count"] >= 4
    severities = {inc["severity"] for inc in sdk_dry["incidents"]}
    assert {"SEV-1", "SEV-2"}.issubset(severities)

    # 4-interface parity on dry-run
    runner = CliRunner()
    cli_res = runner.invoke(cli_app, ["sre-alerts", "--workspace", str(tmp_path), "--json"])
    assert cli_res.exit_code == 0, cli_res.output
    cli_dry = json.loads(cli_res.output)

    client = TestClient(create_app(svc))
    api_res = client.post("/api/v1/sre-alerts", json={"execute": False, "confirm": False})
    assert api_res.status_code == 200
    api_dry = api_res.json()

    mcp = ZioMcpServer(svc)
    mcp_resp = mcp.handle_request(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "zio_sre_alerts", "arguments": {}}}
    )
    assert mcp_resp is not None
    mcp_dry = _extract_mcp_payload(mcp_resp)
    assert sdk_dry == cli_dry == api_dry == mcp_dry

    # HumanConfirmationError when --execute without --confirm across all 4 interfaces
    with pytest.raises(HumanConfirmationError):
        svc.sre_alerts(execute=True, confirm=False)
    cli_err = runner.invoke(cli_app, ["sre-alerts", "--execute", "--workspace", str(tmp_path)])
    assert cli_err.exit_code == 2
    assert client.post("/api/v1/sre-alerts", json={"execute": True, "confirm": False}).status_code == 403
    mcp_err = mcp.handle_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "zio_sre_alerts", "arguments": {"execute": True, "confirm": False}}}
    )
    assert mcp_err is not None and mcp_err["error"]["code"] == -32003

    # Replay storm: 3 consecutive confirmed executions emit 0 duplicates on runs 2 and 3
    run1 = svc.sre_alerts(execute=True, confirm=True)
    run2 = svc.sre_alerts(execute=True, confirm=True)
    run3 = svc.sre_alerts(execute=True, confirm=True)
    assert run1["external_dispatched"] == run1["planned_count"] > 0
    assert run2["external_dispatched"] == 0 and run2["skipped_duplicates"] == run1["planned_count"]
    assert run3["external_dispatched"] == 0 and run3["skipped_duplicates"] == run1["planned_count"]


def test_benchmark_e2e_under_60s_sla(tmp_path: Path) -> None:
    """Verify full simulation + Bronze + dbt Gold + SRE dry-run finishes under 60s SLA."""
    bench = run_benchmark(tmp_path, seed=42, frames_per_device=120)
    assert bench["sla_passed"] is True, f"Benchmark exceeded 60s SLA: {bench}"
    assert bench["gold_row_counts"]["oee"] == 4
    assert bench["sre_planned_count"] >= 4
