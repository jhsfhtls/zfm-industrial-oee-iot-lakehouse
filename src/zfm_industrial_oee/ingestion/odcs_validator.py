"""ODCS v3.1 validator for Bronze Sparkplug B telemetry envelopes."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from zfm_industrial_oee.edge.dmz_guard import PurdueDmzGuard
from zfm_industrial_oee.exceptions import ContractValidationError, OutboundOnlyViolationError
from zfm_industrial_oee.simulator.models import SparkplugEnvelope

DEFAULT_CONTRACT_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "odcs" / "sparkplug_telemetry.odcs.yaml"
)


class OdcsSparkplugValidator:
    """Validates raw payloads against ODCS v3.1 Sparkplug B contract and DMZ rules."""

    def __init__(self, contract_path: Path | None = None) -> None:
        self._contract_path = contract_path or DEFAULT_CONTRACT_PATH
        doc = yaml.safe_load(self._contract_path.read_text(encoding="utf-8"))
        if doc.get("apiVersion") != "v3.1.0" or doc.get("kind") != "DataContract":
            raise ContractValidationError(f"Invalid ODCS v3.1 contract: {self._contract_path}")
        props = {p["name"]: p for p in doc["schema"][0]["properties"]}
        msg_opts = props["msg_type"]["logicalTypeOptions"]
        self._allowed_msg_types = set(msg_opts["enum"])
        self._forbidden_msg_types = set(msg_opts.get("forbiddenValues", ()))

    def validate(self, raw_payload: Mapping[str, Any]) -> tuple[SparkplugEnvelope | None, str | None]:
        """Validate one envelope; return (SparkplugEnvelope, None) or (None, error_reason)."""
        msg_type = str(raw_payload.get("msg_type", "")).strip().upper()
        topic = raw_payload.get("topic")
        try:
            PurdueDmzGuard.assert_outbound_only(
                msg_type,
                topic=str(topic) if topic is not None else None,
            )
        except OutboundOnlyViolationError as exc:
            return None, f"outbound_only_violation: {exc}"

        if msg_type in self._forbidden_msg_types or msg_type not in self._allowed_msg_types:
            return None, f"contract_msg_type_rejected: '{msg_type}'"

        try:
            envelope = SparkplugEnvelope.model_validate(raw_payload)
        except ValidationError as exc:
            return None, f"odcs_schema_error: {exc.errors()[0].get('msg', str(exc))}"

        return envelope, None
