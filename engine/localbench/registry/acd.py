"""EMBOSS ACD (Ajax Command Definition) parser -> ToolSpec.

Supported: application block, sections, the ACD datatypes used by the initial protein tools
(seqall, sequence, seqset, datafile, matrixf, matrix, boolean, toggle, integer, float, list,
selection, string, outfile, align, report, graph, xygraph), prompting levels
(parameter/standard/additional/advanced), literal defaults, min/max, list values, EDAM relations,
and the conditional form  @($(acdprotein) ? A : B)  which is resolved for protein input.

Everything else (arbitrary @() expressions, $(other.attr) calculations, nullok/nulldefault logic,
failrange/trueminimum, ...) is NOT evaluated: it is kept verbatim in `condition` and listed in
`unsupported`, so the gap is explicit instead of silently guessed.
"""
from __future__ import annotations

import pathlib
import re
from typing import Iterator

from ..fsutil import rel, sha256_file
from .schema import Param, ToolSpec

_TOKEN = re.compile(r'\s*(?:(#[^\n]*)|("(?:[^"\\]|\\.)*")|(\[)|(\])|(:)|([A-Za-z_][\w.]*)|(\S))', re.S)

INPUT_SEQ = {"seqall": True, "seqset": True, "seqsetall": True, "sequence": False}
OUTPUTS = {"outfile", "align", "report", "seqout", "seqoutall", "outdir"}
GRAPHS = {"graph", "xygraph"}
DATAFILES = {"datafile", "matrixf", "matrix", "infile"}


def tokenize(text: str) -> Iterator[tuple]:
    for m in _TOKEN.finditer(text):
        comment, string, lb, rb, colon, ident, other = m.groups()
        if comment:
            continue
        if string is not None:
            yield ("str", string[1:-1])
        elif lb:
            yield ("[", lb)
        elif rb:
            yield ("]", rb)
        elif colon:
            yield (":", colon)
        elif ident:
            yield ("id", ident)
        elif other:
            yield ("other", other)


def parse_blocks(text: str) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """Return [(type, name, [(attr, value), ...]), ...] in file order."""
    toks = list(tokenize(text))
    out, i = [], 0
    while i < len(toks):
        kind, val = toks[i]
        if kind == "id" and i + 2 < len(toks) and toks[i + 1][0] == ":":
            typ, name = val, toks[i + 2][1]
            i += 3
            attrs = []
            if i < len(toks) and toks[i][0] == "[":
                i += 1
                while i < len(toks) and toks[i][0] != "]":
                    if toks[i][0] == "id" and toks[i + 1][0] == ":":
                        attrs.append((toks[i][1], toks[i + 2][1]))
                        i += 3
                    else:
                        i += 1
                i += 1
            out.append((typ, name, attrs))
        else:
            i += 1
    return out


_COND = re.compile(r"^@\(\s*\$\(acdprotein\)\s*\?\s*([^:]+?)\s*:\s*([^)]+?)\s*\)$")
_REF = re.compile(r"\$\(([\w.]+)\)")


def _clean(s: str) -> str:
    return " ".join(s.split())


def resolve(value: str, protein: bool = True):
    """Resolve the subset of ACD expressions we support. Returns (value, unsupported_note|None)."""
    v = value.strip()
    m = _COND.match(v)
    if m:
        return (m.group(1) if protein else m.group(2)).strip(), None
    if v.startswith("@(") or "$(" in v:
        return None, v
    return v, None


def _num(v):
    try:
        return int(v) if re.fullmatch(r"[+-]?\d+", v) else float(v)
    except (TypeError, ValueError):
        return None


def parse_acd(path: pathlib.Path, version: str = "6.6.0") -> ToolSpec:
    text = path.read_text(encoding="latin-1")
    blocks = parse_blocks(text)
    app = next(b for b in blocks if b[0] == "application")
    a = dict()
    for k, v in app[2]:
        a.setdefault(k, []).append(v)
    spec = ToolSpec(
        id=f"emboss.{app[1]}", name=app[1], version=version, suite="EMBOSS",
        purpose=_clean(a.get("documentation", [""])[0]), backend="emboss",
        groups=[g.strip() for g in ",".join(a.get("groups", [])).split(",") if g.strip()],
        edam=[_clean(r) for r in a.get("relations", [])],
        source={"acd": rel(path), "acd_sha256": sha256_file(path)},
        resources={"cpu": a.get("cpu", ["low"])[0], "timeout_s": 300, "max_input_mb": 50},
        command={"program": app[1], "style": "emboss-qualifiers"},
        references=["Rice P., Longden I., Bleasby A. EMBOSS: The European Molecular Biology Open Software Suite. "
                    "Trends Genet. 2000;16(6):276-277"],
    )
    section = ""
    for typ, name, attrs in blocks:
        if typ == "section":
            section = name
            continue
        if typ in ("application", "endsection", "variable"):
            if typ == "variable":
                spec.unsupported.append(f"variable {name}")
            continue
        d = {}
        for k, v in attrs:
            d.setdefault(k, []).append(v)
        g = lambda k, default="": d.get(k, [default])[0]  # noqa: E731
        notes, deps = [], set()
        for k, vals in d.items():
            for v in vals:
                deps.update(r.split(".")[0] for r in _REF.findall(v) if r != "acdprotein")
        level = "advanced"
        cond = ""
        for lv in ("parameter", "standard", "additional"):
            if lv in d:
                val, unsup = resolve(g(lv))
                if unsup:
                    cond = unsup
                    level = lv
                elif str(val).upper().startswith("Y"):
                    level = lv
                    break
        if typ in INPUT_SEQ:
            ptype, multiple = "sequence", INPUT_SEQ[typ]
        elif typ in DATAFILES:
            ptype, multiple = "file", False
        elif typ in ("boolean", "toggle"):
            ptype, multiple = "boolean", False
        elif typ in ("integer", "float", "string"):
            ptype, multiple = typ, False
        elif typ in ("list", "selection"):
            ptype, multiple = "choice", False
        elif typ in OUTPUTS:
            ptype, multiple = "output", False
        elif typ in GRAPHS:
            ptype, multiple = "graph", False
        else:
            spec.unsupported.append(f"{typ}: {name} (datatype not mapped)")
            continue
        default = None
        if "default" in d:
            default, unsup = resolve(g("default"))
            if unsup:
                notes.append(f"default expression not evaluated: {unsup}")
        if typ == "matrixf" and default is None:
            default = "EBLOSUM62"  # ACD built-in default for protein comparisons (EDNAFULL for nucleotide)
            notes.append("default matrix depends on sequence type (EBLOSUM62 protein / EDNAFULL nucleotide)")
        if ptype == "boolean" and default is not None:
            default = str(default).upper().startswith("Y")
        if ptype in ("integer", "float") and default is not None:
            default = _num(str(default))
        lo = hi = None
        for k in ("minimum", "maximum"):
            if k in d:
                val, unsup = resolve(g(k))
                if unsup:
                    notes.append(f"{k} expression not evaluated: {unsup}")
                elif k == "minimum":
                    lo = _num(val)
                else:
                    hi = _num(val)
        choices = []
        if ptype == "choice":
            delim, cdelim = g("delimiter", ";"), g("codedelimiter", ":")
            for item in g("values").split(delim):
                if item.strip():
                    code, _, label = item.partition(cdelim)
                    choices.append([code.strip(), _clean(label) or code.strip()])
        seq_type = ""
        if ptype == "sequence":
            st, unsup = resolve(g("type", "any"))
            seq_type = st or "any"
            if unsup:
                notes.append(f"sequence type expression: {unsup}")
        for k in ("nullok", "nulldefault", "failrange", "trueminimum", "multiple", "valid", "expected"):
            if k in d and k not in ("valid", "expected"):
                notes.append(f"{k}={g(k)} not enforced")
        p = Param(
            name=name, type=ptype, label=_clean(g("information") or g("prompt") or name), help=_clean(g("help")),
            default=default, minimum=lo, maximum=hi, choices=choices, level=level,
            required=(level == "parameter" and ptype in ("sequence",)), seq_type=seq_type, multiple=multiple,
            formats=[g("aformat")] if "aformat" in d else [], condition=cond, depends_on=sorted(deps),
            edam=[_clean(r) for r in d.get("relations", [])], unsupported=notes,
        )
        if typ in ("align", "report"):
            p.formats = [g("aformat") or g("rformat") or "default"]
        spec.params.append(p)
        if ptype in ("output", "graph"):
            spec.outputs.append({"name": name, "kind": typ, "format": (p.formats or ["text"])[0],
                                 "description": p.label, "section": section})
    return spec
