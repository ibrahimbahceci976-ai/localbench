"""Galaxy tool XML importer prototype -> ToolSpec.

Supported: <tool> metadata, <macros><import> + <token> substitution + <expand macro=...> of <xml>
macros, <requirements>, <command> (kept verbatim as a Cheetah template - NOT executed), <inputs>
params of type data/integer/float/text/boolean/select (incl. options), <section>, <conditional>
and <repeat> (flattened, recorded as unsupported structure), <outputs><data>, <tests>, <citations>.
The importer never runs Cheetah; execution of imported tools must go through a backend that maps
spec params to a real command (e.g. the EMBOSS backend), which keeps Galaxy XML purely descriptive.
"""
from __future__ import annotations

import copy
import pathlib
import xml.etree.ElementTree as ET

from ..fsutil import rel, sha256_file
from .schema import Param, ToolSpec


def _load_macros(tool_root: ET.Element, base: pathlib.Path) -> tuple[dict, dict]:
    tokens, xmls = {}, {}
    m = tool_root.find("macros")
    sources = []
    if m is not None:
        sources.append(m)
        for imp in m.findall("import"):
            sources.append(ET.parse(base / imp.text.strip()).getroot())
    for src in sources:
        for t in src.findall("token"):
            tokens[t.get("name")] = t.text or ""
        for x in src.findall("xml"):
            xmls[x.get("name")] = list(x)
    return tokens, xmls


def _expand(elem: ET.Element, xmls: dict) -> None:
    i = 0
    while i < len(elem):
        child = elem[i]
        if child.tag == "expand" and child.get("macro") in xmls:
            elem.remove(child)
            for j, sub in enumerate(copy.deepcopy(xmls[child.get("macro")])):
                elem.insert(i + j, sub)
            continue
        _expand(child, xmls)
        i += 1


def _subst(text: str, tokens: dict) -> str:
    for k, v in tokens.items():
        text = text.replace(k, v)
    return text


def _num(v):
    try:
        return int(v) if v is not None and v.lstrip("-").isdigit() else float(v)
    except (TypeError, ValueError):
        return None


def parse_galaxy(path: pathlib.Path) -> ToolSpec:
    path = pathlib.Path(path)
    raw = path.read_text(encoding="utf-8")
    root0 = ET.fromstring(raw)
    tokens, xmls = _load_macros(root0, path.parent)
    root = ET.fromstring(_subst(raw, tokens))
    _expand(root, xmls)
    unsupported = []
    spec = ToolSpec(
        id=f"galaxy.{root.get('id')}", name=root.get("name"), version=root.get("version", ""), suite="Galaxy",
        purpose=(root.findtext("description") or "").strip(), backend="galaxy-descriptive",
        source={"galaxy_xml": rel(path), "sha256": sha256_file(path)},
        command={"template": (root.findtext("command") or "").strip(), "language": "cheetah",
                 "executed": False},
        references=[c.text for c in root.iter("citation") if c.text],
        resources={"requirements": [f"{r.text}=={r.get('version')}" for r in root.iter("requirement")]},
    )

    def walk(node, prefix="", structure=""):
        for p in node:
            if p.tag == "param":
                t = p.get("type")
                name = prefix + p.get("name")
                kw = dict(name=name, label=p.get("label") or name, help=p.get("help") or "", level="standard",
                          condition=structure)
                if t == "data":
                    spec.params.append(Param(type="sequence", seq_type="any", required=p.get("optional") != "true",
                                             formats=(p.get("format") or "").split(","),
                                             multiple=p.get("multiple") == "true", **kw))
                elif t in ("integer", "float"):
                    spec.params.append(Param(type=t, default=_num(p.get("value")), minimum=_num(p.get("min")),
                                             maximum=_num(p.get("max")), **kw))
                elif t == "boolean":
                    spec.params.append(Param(type="boolean", default=p.get("checked") in ("true", "yes"), **kw))
                elif t == "select":
                    opts = [[o.get("value"), (o.text or o.get("value")).strip()] for o in p.findall("option")]
                    sel = next((o.get("value") for o in p.findall("option") if o.get("selected") in ("true", "yes")),
                               opts[0][0] if opts else None)
                    if p.find("options") is not None:
                        unsupported.append(f"{name}: dynamic <options> not imported")
                    spec.params.append(Param(type="choice", choices=opts, default=sel, **kw))
                elif t == "text":
                    spec.params.append(Param(type="string", default=p.get("value"), **kw))
                else:
                    unsupported.append(f"{name}: param type '{t}'")
            elif p.tag == "section":
                walk(p, prefix + p.get("name") + "|", structure)
            elif p.tag == "conditional":
                unsupported.append(f"conditional {p.get('name')} flattened (branch logic recorded in condition)")
                walk([p.find("param")] if p.find("param") is not None else [], prefix + p.get("name") + "|", structure)
                for w in p.findall("when"):
                    walk(w, prefix + p.get("name") + "|", f"{p.get('name')}=={w.get('value')}")
            elif p.tag == "repeat":
                unsupported.append(f"repeat {p.get('name')} flattened to a single instance")
                walk(p, prefix + p.get("name") + "_0|", structure)

    inputs = root.find("inputs")
    if inputs is not None:
        walk(inputs)
    for d in root.iter("data"):
        spec.outputs.append({"name": d.get("name"), "format": d.get("format"), "kind": "data",
                             "description": d.get("label") or d.get("name")})
    tests = []
    for t in root.iter("test"):
        tests.append({"params": {p.get("name"): p.get("value") for p in t.findall("param")},
                      "outputs": {o.get("name"): o.get("file") for o in t.findall("output")}})
    spec.status = {"galaxy_tests": tests}
    if root.find("code") is not None:
        unsupported.append(f"<code file={root.find('code').get('file')}> python hook not imported")
    spec.unsupported = unsupported
    return spec


def coverage(acd_spec: ToolSpec, galaxy_spec: ToolSpec) -> dict:
    """Which ACD parameters a Galaxy wrapper exposes (matched by name used in the command template)."""
    tmpl = galaxy_spec.command.get("template", "")
    acd_names = [p.name for p in acd_spec.params]
    exposed = [n for n in acd_names if f"-{n} " in tmpl + " "]
    return {"tool": acd_spec.name, "acd_params": len(acd_names), "galaxy_params": len(galaxy_spec.params),
            "acd_exposed_by_galaxy": exposed, "acd_not_exposed": [n for n in acd_names if n not in exposed],
            "galaxy_only_flags": sorted({tok[1:] for tok in tmpl.split() if tok.startswith("-")} - set(acd_names))}
