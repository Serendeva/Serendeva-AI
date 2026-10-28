"""Validated queue contracts, separate from the existing direct HTTP DTOs."""

from shared.contracts.outfit import (
    CONTRACT_VERSION,
    OUTFIT_JOB_TYPE,
    OUTFIT_QUEUE,
    ContractValidationError,
    ContractVersionMismatchError,
    OutfitJob,
    OutfitJobResult,
    parse_outfit_job,
    parse_outfit_result,
    serialize_outfit_result,
)

__all__ = [
    "CONTRACT_VERSION",
    "OUTFIT_JOB_TYPE",
    "OUTFIT_QUEUE",
    "ContractValidationError",
    "ContractVersionMismatchError",
    "OutfitJob",
    "OutfitJobResult",
    "parse_outfit_job",
    "parse_outfit_result",
    "serialize_outfit_result",
]
