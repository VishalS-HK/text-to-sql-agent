"""Turn database values into plain JSON values.

Postgres returns Decimals, dates, intervals and so on. Tool results are sent to the
model as JSON (and later to the frontend), so every value is converted here, in one
place, before it leaves the backend.
"""

import datetime as dt
from decimal import Decimal
from typing import Any
from uuid import UUID


def to_jsonable(value: Any, max_chars: int | None = None) -> Any:
    """Convert one value. Strings longer than `max_chars` are shortened, if it is set."""
    if isinstance(value, Decimal):
        return str(value)  # keeps 4.99 exact instead of a float like 4.9900000001
    if isinstance(value, dt.date | dt.time):  # dt.datetime is a subclass of dt.date
        return value.isoformat()
    if isinstance(value, dt.timedelta | UUID):  # e.g. return_date - rental_date
        return str(value)
    if isinstance(value, bytes | memoryview):
        return "<binary>"
    if isinstance(value, list):
        return [to_jsonable(v, max_chars) for v in value]
    if isinstance(value, str) and max_chars is not None and len(value) > max_chars:
        return value[:max_chars] + "…"
    return value
