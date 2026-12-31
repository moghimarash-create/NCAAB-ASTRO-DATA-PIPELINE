"""Strict recursive JSON sanitizer & FastAPI SafeJSONResponse.

Guarantees that no endpoint or on-disk JSON artifact ever serializes `NaN`,
`Infinity`, `-Infinity`, or raw NumPy scalar/array objects.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from typing import Any

import numpy as np
from fastapi.responses import JSONResponse


def sanitize_json_payload(obj: Any) -> Any:
    """Recursively convert non-finite floats to `None` and NumPy types to native Python."""
    if obj is None or isinstance(obj, (str, bool, int)):
        return obj
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, np.ndarray):
        return [sanitize_json_payload(x) for x in obj.tolist()]
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): sanitize_json_payload(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [sanitize_json_payload(x) for x in obj]
    return obj


def dumps_safe_json(payload: Any, *, indent: int | None = None) -> str:
    """Serialize `payload` to strict RFC-8259 JSON (`allow_nan=False`)."""
    cleaned = sanitize_json_payload(payload)
    if indent is not None:
        return json.dumps(cleaned, indent=indent, ensure_ascii=False, allow_nan=False)
    return json.dumps(cleaned, ensure_ascii=False, allow_nan=False)


class SafeJSONResponse(JSONResponse):
    """FastAPI response class enforcing `NaN`/`Infinity`-free RFC-8259 JSON."""

    def render(self, content: Any) -> bytes:
        cleaned = sanitize_json_payload(content)
        return json.dumps(
            cleaned,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
