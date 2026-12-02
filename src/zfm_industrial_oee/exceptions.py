"""Domain exceptions for ZFM Industrial OEE IoT Lakehouse."""


class ZfmOeeError(Exception):
    """Base exception for ZFM Industrial OEE domain and pipeline errors."""


class OutboundOnlyViolationError(ZfmOeeError):
    """Raised when an inbound PLC command (NCMD/DCMD) violates Purdue L3.5 DMZ isolation."""


class PrivacyBoundaryError(ZfmOeeError):
    """Raised when real client data or secret paths violate POP_T_154 / POP_T_009 boundaries."""


class ContractValidationError(ZfmOeeError):
    """Raised when an ODCS v3.1 contract check fails."""


class HumanConfirmationError(ZfmOeeError):
    """Raised when an external SRE dispatch is attempted without explicit human confirmation."""
