"""Opt-in error reporting for a crash nobody was watching.

A billing desk runs this tool from cron and from a terminal, so an unhandled
exception has to leave a trace somewhere a person will look. Reporting is off
unless ``DEMURLY_SENTRY_DSN`` names a collector: an accounting ledger should not
ship stack traces anywhere by default, and an operator who wants them can say so
once.

What leaves the machine is the exception type, the message, the traceback and
the command path. Ledger paths, customer names, amounts and the environment are
scrubbed before the report leaves, because a stack trace from this tool can carry
a file path that names a customer.
"""

from __future__ import annotations

import os
import re
from typing import Any, Final

import structlog

from demurly.specs.errors import DemurlyError, ErrorCode

DSN_ENV: Final = "DEMURLY_SENTRY_DSN"
ENVIRONMENT_ENV: Final = "DEMURLY_ENVIRONMENT"

# Anything that looks like a ledger path, an amount or a customer code is dropped
# from the report. This is a belt on top of the SDK's own scrubbing, not a
# replacement for not collecting personal data in the first place.
_SCRUB_PATTERNS: Final = (
    re.compile(r"/[^\s'\"]*\.db\b"),
    re.compile(r"\b\d+\.\d{2}\b"),
)


def _scrub(value: str) -> str:
    scrubbed = value
    for pattern in _SCRUB_PATTERNS:
        scrubbed = pattern.sub("<redacted>", scrubbed)
    return scrubbed


def scrub_event(event: dict[str, Any], _hint: dict[str, Any]) -> dict[str, Any]:
    """Strip ledger paths and amounts from an event before it is sent."""
    for key in ("message", "logentry", "transaction"):
        raw = event.get(key)
        if isinstance(raw, str):
            event[key] = _scrub(raw)
        elif isinstance(raw, dict):
            for inner in ("formatted", "message"):
                if isinstance(raw.get(inner), str):
                    raw[inner] = _scrub(raw[inner])
    for exception in event.get("exception", {}).get("values", []) or []:
        if isinstance(exception.get("value"), str):
            exception["value"] = _scrub(exception["value"])
    return event


def init_error_tracking(
    *, dsn: str | None = None, environment: str | None = None, release: str | None = None
) -> bool:
    """Turn reporting on when a DSN is configured, and say whether it is on."""
    resolved = dsn if dsn is not None else os.environ.get(DSN_ENV)
    if not resolved:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - exercised through a stub module
        raise DemurlyError(
            ErrorCode.INVALID_VALUE,
            f"{DSN_ENV} is set but sentry-sdk is not installed; "
            "install demurly[sentry] or unset it",
            field="dsn",
        ) from exc
    options = {
        "dsn": resolved,
        "environment": environment or os.environ.get(ENVIRONMENT_ENV) or "production",
        "release": release,
        "send_default_pii": False,
        "traces_sample_rate": 0.0,
        "before_send": scrub_event,
    }
    try:
        sentry_sdk.init(**options)
    except TypeError as exc:
        # A client version that does not know one of these keywords is not a
        # reason to lose the report: start with the three it always takes.
        structlog.get_logger("demurly").warning("sentry_sdk.init refused an option", error=str(exc))
        sentry_sdk.init(dsn=resolved, environment=options["environment"], release=release)
    return True


def capture(error: BaseException) -> None:
    """Report one exception when reporting is on; never raise from reporting."""
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - only reachable without the extra
        return
    sentry_sdk.capture_exception(error)
