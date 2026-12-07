"""Ingestion: dataset-specific parsers behind one contract."""

from logpulse.ingest.base import (
    ContractViolation,
    DatasetParser,
    ParseOutput,
    get_parser,
    register_parser,
    registered_parsers,
    validate_output,
)

__all__ = [
    "ContractViolation",
    "DatasetParser",
    "ParseOutput",
    "get_parser",
    "register_parser",
    "registered_parsers",
    "validate_output",
]
