"""Access library for Zaptec Portal API."""

from __future__ import annotations

from pyzaptec.api import (
    STREAM_TRANSIENT_ERRORS,
    Charger,
    Installation,
    Zaptec,
    ZaptecBase,
    has_write_role,
)
from pyzaptec.const import MISSING, RETRYABLE_HTTP_STATUSES, Missing
from pyzaptec.exceptions import (
    AuthenticationError,
    InsufficientRoleError,
    RequestConnectionError,
    RequestDataError,
    RequestError,
    RequestRetryError,
    RequestTimeoutError,
    ZaptecApiError,
)
from pyzaptec.redact import Redactor
from pyzaptec.utils import get_ocmf_max_reader_value
from pyzaptec.zconst import ZCONST

__all__ = [
    "MISSING",
    "RETRYABLE_HTTP_STATUSES",
    "STREAM_TRANSIENT_ERRORS",
    "ZCONST",
    "AuthenticationError",
    "Charger",
    "Installation",
    "InsufficientRoleError",
    "Missing",
    "Redactor",
    "RequestConnectionError",
    "RequestDataError",
    "RequestError",
    "RequestRetryError",
    "RequestTimeoutError",
    "Zaptec",
    "ZaptecApiError",
    "ZaptecBase",
    "get_ocmf_max_reader_value",
    "has_write_role",
]
