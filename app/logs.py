"""Logs as one JSON object per line, the format Cloud Logging reads natively.

Each line carries a severity, the request's ID and Cloud Trace's ID, so every line
from one request can be found together. An error with a traceback is marked so that
Cloud Error Reporting groups it and can send an alert, with no extra service.

Visitor material must never be logged. Log events and counts, not content.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import sys
import traceback

request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="")
trace: contextvars.ContextVar[str] = contextvars.ContextVar("trace", default="")

ERROR_EVENT = "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"

# Fields that `logger.info(..., extra={...})` may add to a line.
EVENT_FIELDS = ("event", "kind", "attempts", "seconds", "status", "reason", "path", "units")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict = {
            "severity": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
        }
        if record.exc_info:
            # Error Reporting needs the traceback inside the message itself.
            line["message"] += "\n" + "".join(traceback.format_exception(*record.exc_info))
            line["@type"] = ERROR_EVENT
        for field in EVENT_FIELDS:
            if hasattr(record, field):
                line[field] = getattr(record, field)
        if request_id.get():
            line["request_id"] = request_id.get()
        if trace.get():
            line["logging.googleapis.com/trace"] = trace.get()
        return json.dumps(line, default=str)


def trace_of(header: str, project: str | None) -> str:
    """Turn `X-Cloud-Trace-Context: TRACE/SPAN;o=1` into the name Cloud Logging uses."""
    trace_id = header.split("/", 1)[0].strip()
    if not trace_id or not project:
        return ""
    return f"projects/{project}/traces/{trace_id}"


def setup() -> None:
    """JSON on Cloud Run, plain text on a laptop, where a person reads it."""
    handler = logging.StreamHandler(sys.stdout)
    if os.environ.get("K_SERVICE") or os.environ.get("LOG_FORMAT") == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # Cloud Run already writes a request log line, with status and latency.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
