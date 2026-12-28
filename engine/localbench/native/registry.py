"""Registry of native tools: one place where a tool is declared (UGENE-style registry, without plugins).

Adding a tool = write a module with a ``TOOL`` object that follows ``base.NativeTool`` and list it here.
Everything else (catalogue, job engine, exports, evidence, HTTP API) discovers it from this registry.
"""
from __future__ import annotations

from . import (accession, assembly, blast, codon, conservation, ligation, msa, mutagenesis, orf, pcr,
               primer, primerqc, restriction, sanger, superpose)
from .base import NativeTool

_TOOLS: dict[str, NativeTool] = {t.spec.id: t for t in (superpose.TOOL, conservation.TOOL, restriction.TOOL,
                                                        orf.TOOL, primer.TOOL, primerqc.TOOL, ligation.TOOL,
                                                        codon.TOOL, mutagenesis.TOOL, sanger.TOOL, pcr.TOOL,
                                                        assembly.TOOL, msa.TOOL, blast.TOOL,
                                                        accession.TOOL)}


def ids() -> list[str]:
    return sorted(_TOOLS)


def get(tool_id: str) -> NativeTool:
    try:
        return _TOOLS[tool_id]
    except KeyError:
        raise KeyError(f"unknown tool {tool_id}") from None


def is_native(tool_id: str) -> bool:
    return tool_id in _TOOLS


def describe(tool_id: str) -> dict:
    """Spec + method + references + validation, for UI and documentation."""
    t = get(tool_id)
    d = t.spec.to_dict()
    d.update(method=t.method, references=list(t.references), validation=dict(t.validation),
             interface={"inputs": [p.name for p in t.spec.params
                                   if p.type in ("structure", "alignment", "sequence", "trace")],
                        "result_schema": "localbench.native-result 1.x (result.json)",
                        "errors": "ToolError {code, message, field}; code in invalid_input, invalid_parameter, "
                                  "numerical, resource, unavailable, internal"})
    return d
