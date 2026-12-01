"""Logging setup: one line per event, as JSON in production or readable text locally.

Every line carries the request_id of the HTTP request it belongs to, so all the lines
for one question can be found with a single search. Structured values go in
`extra={"fields": {...}}` and become top-level JSON keys:

    log.info("turn finished", extra={"fields": {"steps": 3, "cost_usd": 0.0004}})
"""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

# Set per request by the middleware in main.py. A ContextVar, not a global: each
# request's task and the worker threads it starts see their own value.
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if getattr(record, "request_id", None):
            line["request_id"] = record.request_id
        line.update(getattr(record, "fields", {}))
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        rid = getattr(record, "request_id", None)
        fields = " ".join(f"{k}={v}" for k, v in getattr(record, "fields", {}).items())
        text = f"{self.formatTime(record, '%H:%M:%S')} {record.levelname:<7} {record.name}"
        text += f" [{rid[:8]}]" if rid else ""
        text += f" {record.getMessage()}" + (f" {fields}" if fields else "")
        if record.exc_info:
            text += "\n" + self.formatException(record.exc_info)
        return text


def configure_logging(fmt: str = "text", level: str = "INFO") -> None:
    """Send `app.*` logs to stderr in the chosen format. Safe to call more than once."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())
    handler.addFilter(_RequestIdFilter())
    logger = logging.getLogger("app")
    logger.handlers = [handler]
    logger.setLevel(level)
