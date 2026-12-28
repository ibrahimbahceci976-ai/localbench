"""Scoped adapter between LocalBench projects and OpenCloning ``CloningStrategy`` JSON (P1).

Target: OpenCloning_LinkML schema 2.0.1 (MIT, github.com/OpenCloning/OpenCloning_LinkML). Scope of the round trip:

* LocalBench DNA entity  ⇄  ``TextFileSequence`` (GenBank text) + a source with the same id
  (OpenCloning ≥ 0.4: the output of a source is the sequence with the same id).
* OpenCloning ``ManuallyTypedSequence`` → DNA entity (re-exported as TextFileSequence: *changes type*).
* Sources, primers, files and sequence types LocalBench does not interpret (TemplateSequence, assemblies …) are
  kept verbatim under ``project.extensions["opencloning"]`` and written back unchanged.
* Protein / RNA / structure entities and evidence records have no OpenCloning representation: they stay in the
  LocalBench project and are reported as ``lost`` in the export report. The LocalBench project file is the lossless
  container; the OpenCloning JSON is an exchange view.
"""
from __future__ import annotations

import copy
import json

from .. import formats
from .. import project as prj

OC_SCHEMA_VERSION = "2.0.1"


def _report():
    return {"preserved": [], "unsupported": [], "unknown": [], "lost": []}


def export(p: dict) -> tuple[dict, dict]:
    prj.validate(p)
    rep = _report()
    ext = copy.deepcopy(p.get("extensions", {}).get("opencloning", {}))
    id_map: dict = ext.get("id_map", {})
    kept_sources = {s["id"]: s for s in ext.get("sources", [])}
    used = set(id_map.values()) | set(kept_sources) | {s["id"] for s in ext.get("unsupported_sequences", [])}
    next_id = max(used, default=0) + 1
    seqs, sources = [], []
    for e in p["entities"]:
        if e["kind"] != "dna":
            continue
        if e["id"] not in id_map:
            id_map[e["id"]] = next_id
            next_id += 1
        oid = id_map[e["id"]]
        rec = {"name": e["name"] or e["id"], "description": e["description"], "sequence": e["sequence"],
               "circular": e["circular"], "features": e["features"], "annotations": e["annotations"], "type": "dna"}
        gb, _ = formats.write_genbank([rec])
        seqs.append({"id": oid, "type": "TextFileSequence", "sequence_file_format": "genbank",
                     "overhang_crick_3prime": e["annotations"].get("oc_overhang_crick_3prime", 0),
                     "overhang_watson_3prime": e["annotations"].get("oc_overhang_watson_3prime", 0),
                     "file_content": gb})
        sources.append(kept_sources.pop(oid, None) or {"id": oid, "type": "ManuallyTypedSource",
                                                       "output_name": e["name"] or e["id"], "database_id": None,
                                                       "input": []})
    seqs += ext.get("unsupported_sequences", [])
    sources += list(kept_sources.values())
    seqs.sort(key=lambda s: s["id"])
    sources.sort(key=lambda s: s["id"])
    out = {"sequences": seqs, "sources": sources, "primers": ext.get("primers", []),
           "description": ext.get("description", p.get("title")), "files": ext.get("files"),
           "schema_version": OC_SCHEMA_VERSION, "backend_version": ext.get("backend_version"),
           "frontend_version": ext.get("frontend_version")}
    rep["preserved"] += ["DNA entities: name, description, sequence, topology, features (as GenBank text)",
                         "OpenCloning sources/primers/files previously imported (verbatim)"]
    other = [e for e in p["entities"] if e["kind"] != "dna"]
    if other:
        rep["lost"].append(f"{len(other)} non-DNA entit(y/ies) ({', '.join(sorted({e['kind'] for e in other}))}): "
                           "OpenCloning has no protein/RNA/structure model; kept only in the LocalBench project")
    if p["evidence"]:
        rep["lost"].append(f"{len(p['evidence'])} evidence record(s): no OpenCloning field")
    if any(e["kind"] == "dna" and e["features"] and any(not f["location"].get("simple", True) for f in e["features"])
           for e in p["entities"]):
        rep["unsupported"].append("join/order feature locations written verbatim; OpenCloning interprets them itself")
    return out, rep


def import_(data: dict | str, title: str = "OpenCloning import") -> tuple[dict, dict]:
    d = json.loads(data) if isinstance(data, str) else copy.deepcopy(data)
    if not isinstance(d.get("sequences"), list) or not isinstance(d.get("sources"), list):
        raise ValueError("not an OpenCloning CloningStrategy (needs 'sequences' and 'sources' lists)")
    rep = _report()
    p = prj.new(title)
    ext = {"id_map": {}, "sources": d["sources"], "primers": d.get("primers") or [], "files": d.get("files"),
           "description": d.get("description"), "backend_version": d.get("backend_version"),
           "frontend_version": d.get("frontend_version"), "schema_version_in": d.get("schema_version"),
           "unsupported_sequences": []}
    unknown_top = set(d) - {"sequences", "sources", "primers", "description", "files", "schema_version",
                            "backend_version", "frontend_version"}
    if unknown_top:
        rep["unknown"].append("top-level keys dropped: " + ", ".join(sorted(unknown_top)))
        rep["lost"].append("unknown top-level keys")
    by_id = {}
    for s in d["sequences"]:
        t = s.get("type")
        if t == "TextFileSequence" and s.get("sequence_file_format") in ("genbank", "fasta") and s.get("file_content"):
            res = formats.read_file(f"oc_{s['id']}.{ 'gb' if s['sequence_file_format'] == 'genbank' else 'fa'}",
                                    s["file_content"].encode("utf-8"), fmt=s["sequence_file_format"])
            if len(res["records"]) != 1 or res["errors"]:
                ext["unsupported_sequences"].append(s)
                rep["unsupported"].append(f"sequence {s['id']}: could not read ({'; '.join(res['errors']) or 'not one record'})")
                continue
            rec = res["records"][0]
            rec["type"] = "dna"
        elif t == "ManuallyTypedSequence" and s.get("sequence"):
            rec = {"name": f"seq{s['id']}", "description": "", "sequence": formats.clean_sequence(s["sequence"]),
                   "circular": bool(s.get("circular")), "features": [], "annotations": {}, "type": "dna"}
            rep["unsupported"].append(f"sequence {s['id']}: ManuallyTypedSequence is re-exported as TextFileSequence")
        else:
            ext["unsupported_sequences"].append(s)
            rep["unsupported"].append(f"sequence {s['id']} of type {t}: kept verbatim, not interpreted")
            continue
        for k in ("overhang_crick_3prime", "overhang_watson_3prime"):
            if s.get(k):
                rec["annotations"][f"oc_{k}"] = s[k]
        src = next((x for x in d["sources"] if x.get("id") == s["id"]), None)
        if src and src.get("output_name") and rec["name"].startswith("seq"):
            rec["name"] = src["output_name"]
        ent = prj.add_entity(p, prj.entity_from_record(rec, {"format": "opencloning", "opencloning_id": s["id"]}))
        ext["id_map"][ent["id"]] = s["id"]
        by_id[s["id"]] = ent["id"]
    for src in d["sources"]:
        for inp in src.get("input") or []:
            sid = inp.get("sequence") if isinstance(inp, dict) else inp
            if src.get("id") in by_id and sid in by_id:
                p["links"].append({"from": by_id[src["id"]], "to": by_id[sid], "relation": "derived_from"})
    rep["preserved"] += ["TextFileSequence (GenBank/FASTA) and ManuallyTypedSequence as DNA entities",
                         "sources, primers, files: verbatim under extensions.opencloning",
                         "source inputs as 'derived_from' links"]
    if d["sources"]:
        rep["unsupported"].append(f"{len(d['sources'])} source(s): cloning history is kept but not replayed or "
                                  "re-verified by LocalBench")
    p["extensions"]["opencloning"] = ext
    prj.validate(p)
    return p, rep
