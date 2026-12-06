"""Tool catalogue: ToolSpecs generated from ACD (or Galaxy XML) + Guided-mode overlays.

Specs are cached in library/registry/<id>.json together with the source checksum; the cache is
rebuilt automatically when the ACD file changes. Guided texts live in config/guided.json so they can
be edited without touching code.
"""
from __future__ import annotations

import pathlib
from typing import Optional

from ..fsutil import ROOT, atomic_write_json, read_json, sha256_file
from .acd import parse_acd
from .schema import ToolSpec

ACD_DIR = ROOT / "sources" / "emboss" / "EMBOSS-6.6.0" / "emboss" / "acd"
REG_DIR = ROOT / "library" / "registry"
GUIDED = ROOT / "config" / "guided.json"
EMBOSS_TOOLS = ["pepstats", "iep", "pepinfo", "needle", "water"]


class Catalog:
    def __init__(self, tools: Optional[list[str]] = None):
        self.tools = tools or EMBOSS_TOOLS
        self._specs: dict[str, ToolSpec] = {}

    def _build(self, name: str) -> ToolSpec:
        acd = ACD_DIR / f"{name}.acd"
        cache = REG_DIR / f"emboss.{name}.json"
        cached = read_json(cache)
        if cached and cached.get("source", {}).get("acd_sha256") == sha256_file(acd):
            spec = ToolSpec.from_dict(cached)
        else:
            spec = parse_acd(acd)
            atomic_write_json(cache, spec.to_dict())
        overlay = (read_json(GUIDED, {}) or {}).get(spec.id, {})
        spec.guided = overlay
        for p in spec.params:
            g = overlay.get("params", {}).get(p.name, {})
            if g.get("text"):
                p.guided_text = g["text"]
            if g.get("level"):
                p.level = g["level"]
        if overlay.get("resources"):
            spec.resources.update(overlay["resources"])
        if overlay.get("status"):
            spec.status = overlay["status"]
        return spec

    def get(self, tool_id: str) -> ToolSpec:
        if tool_id.startswith("native."):
            from ..native import registry as native
            return native.get(tool_id).spec
        name = tool_id.split(".", 1)[-1]
        if name not in self.tools:
            raise KeyError(f"unknown tool {tool_id}")
        if name not in self._specs:
            self._specs[name] = self._build(name)
        return self._specs[name]

    def all(self) -> list[ToolSpec]:
        """EMBOSS tools (unchanged list used by the current UI and status pages)."""
        return [self.get(t) for t in self.tools]

    def native(self) -> list[ToolSpec]:
        """Native in-process tools (rea.native.registry); same ToolSpec schema, backend python:<module>."""
        from ..native import registry as native
        return [native.get(t).spec for t in native.ids()]
