"""Typer CLI `zio` delegating all operations to ZfmIndustrialOee."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from zfm_industrial_oee.api import create_app
from zfm_industrial_oee.exceptions import ZfmOeeError
from zfm_industrial_oee.service import ZfmIndustrialOee

app = typer.Typer(help="ZFM Industrial OEE IoT Lakehouse CLI (zio).")

WorkspaceOpt = Annotated[Path | None, typer.Option("--workspace", help="Workspace directory.")]
JsonOpt = Annotated[bool, typer.Option("--json/--no-json", help="Emit JSON output.")]


def _emit_json(payload: object) -> None:
    typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))


def _svc(workspace: Path | None) -> ZfmIndustrialOee:
    return ZfmIndustrialOee(workspace_dir=workspace)


@app.command()
def status(workspace: WorkspaceOpt = None, json_output: JsonOpt = True) -> None:
    """Show workspace health and gateway source modes."""
    res = _svc(workspace).status()
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command()
def ingest(
    seed: Annotated[int, typer.Option("--seed", help="Deterministic simulation seed.")] = 42,
    frames_per_device: Annotated[int, typer.Option("--frames", help="Frames per workcenter.")] = 120,
    run_dbt: Annotated[bool, typer.Option("--dbt/--no-dbt", help="Run dbt build.")] = True,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Simulate telemetry, flush Bronze Parquet ZSTD, and build dbt Gold marts."""
    try:
        res = _svc(workspace).ingest_and_build(
            seed=seed, frames_per_device=frames_per_device, run_dbt=run_dbt
        )
    except (ZfmOeeError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command()
def oee(
    workcenter_id: Annotated[str | None, typer.Option("--workcenter", help="Filter workcenter.")] = None,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Query ISO 22400 shift OEE metrics."""
    res = _svc(workspace).oee_summary(workcenter_id=workcenter_id)
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command()
def downtime(
    workcenter_id: Annotated[str | None, typer.Option("--workcenter", help="Filter workcenter.")] = None,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Query MTBF and MTTR reliability metrics."""
    res = _svc(workspace).downtime_mtbf(workcenter_id=workcenter_id)
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command("fluvial-risk")
def fluvial_risk(
    risk_status: Annotated[str | None, typer.Option("--risk-status", help="Filter risk.")] = None,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Query Amazon fluvial safety stock and starvation risk."""
    try:
        res = _svc(workspace).fluvial_risk(risk_status=risk_status)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command("pin-compliance")
def pin_compliance(
    risk_status: Annotated[str | None, typer.Option("--risk-status", help="Filter PIN risk.")] = None,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Query Suframa 120d PIN and PPB compliance ledger."""
    try:
        res = _svc(workspace).pin_compliance(risk_status=risk_status)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command("sre-alerts")
def sre_alerts(
    execute: Annotated[bool, typer.Option("--execute/--dry-run", help="Execute dispatch.")] = False,
    confirm: Annotated[bool, typer.Option("--confirm", help="Confirm external dispatch.")] = False,
    max_alerts: Annotated[int, typer.Option("--max-alerts", help="Max alerts per run.")] = 10,
    workspace: WorkspaceOpt = None,
    json_output: JsonOpt = True,
) -> None:
    """Collect and dispatch idempotent SRE alerts (--dry-run by default)."""
    try:
        res = _svc(workspace).sre_alerts(execute=execute, confirm=confirm, max_alerts=max_alerts)
    except (ZfmOeeError, ValueError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    _emit_json(res) if json_output else typer.echo(str(res))


@app.command()
def serve(
    host: Annotated[str, typer.Option("--host", help="Local bind host.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Local bind port.")] = 8090,
    workspace: WorkspaceOpt = None,
) -> None:
    """Launch FastAPI REST server bound strictly to localhost by default."""
    uvicorn.run(create_app(_svc(workspace)), host=host, port=port)


def main() -> None:
    """CLI entry point."""
    app()
