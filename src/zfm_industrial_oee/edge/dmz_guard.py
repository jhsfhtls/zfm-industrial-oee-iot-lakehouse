"""Purdue L3.5 DMZ outbound-only and POP_T_154 privacy boundary guards."""

from __future__ import annotations

from pathlib import Path

from zfm_industrial_oee.exceptions import (
    OutboundOnlyViolationError,
    PrivacyBoundaryError,
)

FORBIDDEN_MSG_TYPES: frozenset[str] = frozenset({"NCMD", "DCMD"})


class PurdueDmzGuard:
    """Enforces unidirectional OT->IT telemetry flow and POP_T_154 path isolation."""

    @staticmethod
    def assert_outbound_only(msg_type: str, topic: str | None = None) -> None:
        """Reject inbound Sparkplug command envelopes (NCMD/DCMD) at the DMZ boundary."""
        normalized = msg_type.strip().upper()
        if normalized in FORBIDDEN_MSG_TYPES:
            raise OutboundOnlyViolationError(
                f"Inbound command msg_type '{normalized}' is forbidden across Purdue L3.5 DMZ."
            )
        if topic is not None:
            parts = topic.split("/")
            if len(parts) >= 3 and parts[2].strip().upper() in FORBIDDEN_MSG_TYPES:
                raise OutboundOnlyViolationError(
                    f"Inbound command topic '{topic}' is forbidden across Purdue L3.5 DMZ."
                )

    @staticmethod
    def assert_safe_output_path(
        target_path: Path,
        *,
        repo_root: Path,
        is_real_client_data: bool = False,
    ) -> Path:
        """Block .env access and forbid persisting real client data inside the public repo."""
        resolved_target = target_path.resolve()
        resolved_root = repo_root.resolve()

        if any(part.startswith(".env") for part in resolved_target.parts):
            raise PrivacyBoundaryError(
                f"Access to environment secret path '{resolved_target}' is forbidden (POP_T_009)."
            )

        if is_real_client_data:
            try:
                resolved_target.relative_to(resolved_root)
            except ValueError:
                return resolved_target
            raise PrivacyBoundaryError(
                f"Real client data cannot be written inside public repository '{resolved_root}' (POP_T_154)."
            )

        return resolved_target
