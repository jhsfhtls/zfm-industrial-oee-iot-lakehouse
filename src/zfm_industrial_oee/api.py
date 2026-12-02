"""FastAPI REST API (/api/v1/*) with strict local binding and DuckDB read_only=True."""

from __future__ import annotations

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt

from zfm_industrial_oee.exceptions import HumanConfirmationError, PrivacyBoundaryError
from zfm_industrial_oee.service import ZfmIndustrialOee


class IngestRequest(BaseModel):
    """Strict schema for POST /api/v1/ingest."""

    model_config = ConfigDict(extra="forbid")

    seed: StrictInt = 42
    frames_per_device: StrictInt = 120
    run_dbt: StrictBool = True


class SreAlertsRequest(BaseModel):
    """Strict schema for POST /api/v1/sre-alerts."""

    model_config = ConfigDict(extra="forbid")

    execute: StrictBool = False
    confirm: StrictBool = False
    max_alerts: StrictInt = 10


def create_app(service: ZfmIndustrialOee | None = None) -> FastAPI:
    """Create FastAPI application delegating all routes to ZfmIndustrialOee."""
    svc = service or ZfmIndustrialOee()
    api = FastAPI(title="ZFM Industrial OEE IoT Lakehouse API", version="0.1.0")

    @api.exception_handler(PrivacyBoundaryError)
    async def _privacy_handler(_: Request, exc: PrivacyBoundaryError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @api.exception_handler(HumanConfirmationError)
    async def _confirm_handler(_: Request, exc: HumanConfirmationError) -> JSONResponse:
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @api.exception_handler(ValueError)
    async def _value_handler(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @api.exception_handler(FileNotFoundError)
    async def _not_found_handler(_: Request, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/api/v1/status")
    def get_status() -> dict[str, object]:
        return svc.status()

    @api.post("/api/v1/ingest")
    def post_ingest(req: IngestRequest) -> dict[str, object]:
        return svc.ingest_and_build(
            seed=req.seed, frames_per_device=req.frames_per_device, run_dbt=req.run_dbt
        )

    @api.get("/api/v1/oee")
    def get_oee(workcenter_id: str | None = Query(default=None)) -> list[dict[str, object]]:
        return svc.oee_summary(workcenter_id=workcenter_id)

    @api.get("/api/v1/downtime")
    def get_downtime(workcenter_id: str | None = Query(default=None)) -> list[dict[str, object]]:
        return svc.downtime_mtbf(workcenter_id=workcenter_id)

    @api.get("/api/v1/fluvial-risk")
    def get_fluvial_risk(risk_status: str | None = Query(default=None)) -> list[dict[str, object]]:
        return svc.fluvial_risk(risk_status=risk_status)

    @api.get("/api/v1/pin-compliance")
    def get_pin_compliance(risk_status: str | None = Query(default=None)) -> list[dict[str, object]]:
        return svc.pin_compliance(risk_status=risk_status)

    @api.post("/api/v1/sre-alerts")
    def post_sre_alerts(req: SreAlertsRequest) -> dict[str, object]:
        return svc.sre_alerts(
            execute=req.execute, confirm=req.confirm, max_alerts=req.max_alerts
        )

    return api
