"""Unified tool schema shared by EMBOSS ACD, Galaxy XML and native tools.

A ToolSpec is plain data (JSON-serialisable). The UI (Guided and Expert), the job engine and
the exporters all read the same spec, so both interface modes run the same command.
"""
from __future__ import annotations

import dataclasses as dc
from typing import Any, Optional

# structure/alignment/trace: inputs of native tools (text, not parameters). "trace" carries an instrument
# file (Sanger .ab1) as base64 text, because a job's inputs are stored and hashed as text.
PARAM_TYPES = ("sequence", "file", "boolean", "integer", "float", "choice", "string", "output", "graph",
               "structure", "alignment", "trace")
INPUT_TYPES = ("sequence", "structure", "alignment", "trace")
LEVELS = ("parameter", "standard", "additional", "advanced")  # ACD prompting levels; Guided shows the first two


@dc.dataclass
class Param:
    name: str
    type: str
    label: str = ""
    help: str = ""
    default: Any = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    choices: list = dc.field(default_factory=list)       # [[value, label], ...]
    level: str = "advanced"
    required: bool = False
    seq_type: str = ""                                   # protein / nucleotide / any (sequence params)
    multiple: bool = False                               # seqall / repeat
    formats: list = dc.field(default_factory=list)
    condition: str = ""                                  # raw expression controlling availability
    depends_on: list = dc.field(default_factory=list)    # parameter names referenced by expressions
    edam: list = dc.field(default_factory=list)
    guided_text: str = ""
    unsupported: list = dc.field(default_factory=list)   # semantics we could not translate

    def __post_init__(self):
        if self.type not in PARAM_TYPES:
            raise ValueError(f"bad param type {self.type}")


@dc.dataclass
class ToolSpec:
    id: str
    name: str
    version: str
    suite: str
    purpose: str
    backend: str                                         # e.g. "emboss", "python:sequencelab"
    params: list = dc.field(default_factory=list)
    outputs: list = dc.field(default_factory=list)       # [{"name","format","description"}]
    command: dict = dc.field(default_factory=dict)       # backend-specific invocation info
    references: list = dc.field(default_factory=list)
    resources: dict = dc.field(default_factory=dict)     # {"cpu": "low", "timeout_s": 300, "max_input_mb": 50}
    groups: list = dc.field(default_factory=list)
    edam: list = dc.field(default_factory=list)
    guided: dict = dc.field(default_factory=dict)        # goal phrasing, questions, interpretation hints
    source: dict = dc.field(default_factory=dict)        # where the spec came from (acd file + sha256, xml...)
    unsupported: list = dc.field(default_factory=list)
    status: dict = dc.field(default_factory=dict)        # verified / approximate / unsupported per feature

    def param(self, name: str) -> Param:
        for p in self.params:
            if p.name == name:
                return p
        raise KeyError(name)

    def to_dict(self) -> dict:
        return dc.asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "ToolSpec":
        d = dict(d)
        d["params"] = [Param(**p) for p in d.get("params", [])]
        return cls(**d)


def coerce(param: Param, value: Any) -> Any:
    """Validate and convert a user value for `param`. Raises ValueError with a readable message."""
    if value is None or value == "":
        if param.required:
            raise ValueError(f"{param.name} is required")
        return param.default
    t = param.type
    if t == "boolean":
        if isinstance(value, bool):
            return value
        s = str(value).strip().lower()
        if s in ("y", "yes", "true", "1", "on"):
            return True
        if s in ("n", "no", "false", "0", "off"):
            return False
        raise ValueError(f"{param.name}: expected yes/no")
    if t in ("integer", "float"):
        try:
            v = int(value) if t == "integer" else float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{param.name}: expected a {t}") from None
        if t == "integer" and isinstance(value, float) and value != int(value):
            raise ValueError(f"{param.name}: expected an integer")
        if param.minimum is not None and v < param.minimum:
            raise ValueError(f"{param.name}: must be >= {param.minimum}")
        if param.maximum is not None and v > param.maximum:
            raise ValueError(f"{param.name}: must be <= {param.maximum}")
        return v
    if t == "choice":
        allowed = [str(c[0]) for c in param.choices]
        if str(value) not in allowed:
            raise ValueError(f"{param.name}: must be one of {', '.join(allowed)}")
        return str(value)
    return str(value)
