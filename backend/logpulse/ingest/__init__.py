"""Ingestion: dataset-specific parsers behind one contract."""

# Importing the parser modules registers them.
from logpulse.ingest import bgl, openstack  # noqa: E402,F401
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
