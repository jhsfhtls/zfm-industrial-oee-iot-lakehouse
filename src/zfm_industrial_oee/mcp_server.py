"""Optional stdio JSON-RPC 2.0 MCP server (`zio-mcp`) with OWASP LLM01 untrusted_data framing."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from zfm_industrial_oee.exceptions import HumanConfirmationError
from zfm_industrial_oee.service import ZfmIndustrialOee

_CLOSE_TAG_RE = re.compile(r"</untrusted_data\s*>", re.IGNORECASE)

MCP_TOOLS = [
    {"name": "zio_status", "description": "Workspace health and gateway source modes.", "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "zio_oee_summary", "description": "Query Gold ISO 22400 shift OEE metrics.", "inputSchema": {"type": "object", "properties": {"workcenter_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "zio_downtime_mtbf", "description": "Query Gold MTBF and MTTR reliability metrics.", "inputSchema": {"type": "object", "properties": {"workcenter_id": {"type": "string"}}, "additionalProperties": False}},
    {"name": "zio_fluvial_risk", "description": "Query Amazon drought-adjusted safety stock.", "inputSchema": {"type": "object", "properties": {"risk_status": {"type": "string"}}, "additionalProperties": False}},
    {"name": "zio_pin_compliance", "description": "Query Suframa 120d PIN and PPB compliance.", "inputSchema": {"type": "object", "properties": {"risk_status": {"type": "string"}}, "additionalProperties": False}},
    {"name": "zio_sre_alerts", "description": "Collect and dispatch SRE incidents (--dry-run default).", "inputSchema": {"type": "object", "properties": {"execute": {"type": "boolean"}, "confirm": {"type": "boolean"}, "max_alerts": {"type": "integer"}}, "additionalProperties": False}},
]


def wrap_untrusted_data(payload_text: str, source: str = "zfm_gold_duckdb") -> str:
    """Wrap external/lakehouse payload in <untrusted_data> and neutralize closing tags."""
    safe_body = _CLOSE_TAG_RE.sub("[/untrusted_data]", payload_text)
    return f'<untrusted_data source="{source}">\n{safe_body}\n</untrusted_data>'


def _contains_nested_float(obj: Any) -> bool:
    if isinstance(obj, float):
        return True
    if isinstance(obj, dict):
        return any(_contains_nested_float(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_contains_nested_float(v) for v in obj)
    return False


class ZioMcpServer:
    """JSON-RPC 2.0 MCP request handler delegating to ZfmIndustrialOee."""

    def __init__(self, service: ZfmIndustrialOee | None = None) -> None:
        self._svc = service or ZfmIndustrialOee()

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request dict and return response dict (or None for notifications)."""
        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        if method == "notifications/initialized" or req_id is None:
            return None
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "zio-mcp", "version": "0.1.0"}}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
        if method != "tools/call":
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

        tool_name = params.get("name")
        args = params.get("arguments") or {}
        if not isinstance(args, dict) or _contains_nested_float(args):
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Invalid tool arguments."}}

        try:
            result = self._dispatch_tool(str(tool_name), args)
        except HumanConfirmationError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32003, "message": str(exc)}}
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}

        wrapped = wrap_untrusted_data(json.dumps(result, ensure_ascii=False))
        return {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": wrapped}]}}

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> Any:
        allowed_keys = {
            "zio_status": set(),
            "zio_oee_summary": {"workcenter_id"},
            "zio_downtime_mtbf": {"workcenter_id"},
            "zio_fluvial_risk": {"risk_status"},
            "zio_pin_compliance": {"risk_status"},
            "zio_sre_alerts": {"execute", "confirm", "max_alerts"},
        }
        if name not in allowed_keys:
            raise ValueError(f"Unknown tool: {name}")
        extra = set(args.keys()) - allowed_keys[name]
        if extra:
            raise ValueError(f"Unexpected arguments: {sorted(extra)}")
        if name == "zio_status":
            return self._svc.status()
        if name == "zio_oee_summary":
            return self._svc.oee_summary(workcenter_id=args.get("workcenter_id"))
        if name == "zio_downtime_mtbf":
            return self._svc.downtime_mtbf(workcenter_id=args.get("workcenter_id"))
        if name == "zio_fluvial_risk":
            return self._svc.fluvial_risk(risk_status=args.get("risk_status"))
        if name == "zio_sre_alerts":
            return self._svc.sre_alerts(
                execute=bool(args.get("execute", False)),
                confirm=bool(args.get("confirm", False)),
                max_alerts=int(args.get("max_alerts", 10)),
            )
        return self._svc.pin_compliance(risk_status=args.get("risk_status"))


def main(workspace_dir: Path | None = None) -> None:
    """Run stdio JSON-RPC 2.0 loop for zio-mcp."""
    server = ZioMcpServer(ZfmIndustrialOee(workspace_dir=workspace_dir))
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        resp = server.handle_request(json.loads(stripped))
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
