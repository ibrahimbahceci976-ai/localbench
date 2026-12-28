"""Common contract for native (in-process, standard-library) analysis tools.

Every native tool exposes the same surface, so the job engine, exports, evidence records and a future
UI can treat them uniformly:

* ``spec``                       ToolSpec (same schema as EMBOSS tools; backend ``python:<module>``)
* ``prepare(params, inputs)``    validate + normalise inputs -> (inputs_text, warnings); raises ToolError
* ``run(params, inputs)``        -> result dict (JSON-serialisable, deterministic for identical inputs)
* ``evidence_results(result)``   -> [{"name","value","unit","subject"}] for localbench.evidence
* ``table(result)``              -> (header, rows) for CSV export
* ``estimate_mem_mb(inputs)``    rough working-set estimate used by the resource gate

Errors are ``ToolError(code, message, field)`` with a closed set of codes, so callers can map them to
HTTP status codes or UI messages without parsing text.
"""
from __future__ import annotations

from typing import Optional

from ..registry.schema import ToolSpec

ERROR_CODES = ("invalid_input", "invalid_parameter", "numerical", "resource", "unavailable", "internal")
RESULT_SCHEMA = "localbench.native-result"
RESULT_SCHEMA_VERSION = "1.0.0"


class ToolError(ValueError):
    """A user-facing, typed failure. Subclass of ValueError so existing 400-mapping keeps working."""

    def __init__(self, code: str, message: str, field: Optional[str] = None):
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code {code!r}")
        super().__init__(message)
        self.code, self.message, self.field = code, message, field

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "field": self.field}


class NativeTool:
    spec: ToolSpec
    method: str = ""
    references: list = []
    validation: dict = {}

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        raise NotImplementedError

    def run(self, params: dict, inputs: dict) -> dict:
        raise NotImplementedError

    def evidence_results(self, result: dict) -> list:
        return []

    def table(self, result: dict) -> tuple[list, list]:
        return [], []

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + sum(len(v) for v in inputs.values()) * 20 / 2**20

    def envelope(self, params: dict, result: dict, warnings: list) -> dict:
        """The JSON written to result.json: identical for identical (params, inputs)."""
        return {"schema": RESULT_SCHEMA, "schema_version": RESULT_SCHEMA_VERSION, "tool": self.spec.id,
                "version": self.spec.version, "method": self.method, "references": list(self.references),
                "validation": dict(self.validation), "params": params, "warnings": list(warnings),
                "result": result}
