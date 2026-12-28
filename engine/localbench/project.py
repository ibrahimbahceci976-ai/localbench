"""Open, portable JSON project record (P1). Standard library only.

One model for DNA, RNA, protein and structure entities, analysis evidence and links between them.
``load(dump(p)) == p`` for every valid project (lossless, including protein data and unknown extension data).

    {
      "schema": "localbench.project", "schema_version": "1.0.0",
      "id", "title", "created", "modified",
      "entities":  [{id, kind, name, description, sequence, circular, features, annotations, origin}],
      "evidence":  [localbench.evidence records],
      "links":     [{from, to, relation}],
      "extensions": {namespace: anything}      # e.g. "opencloning": data LocalBench does not interpret
    }
"""
from __future__ import annotations

import copy
import json
import uuid

from . import evidence as ev
from .fsutil import now_iso

SCHEMA = "localbench.project"
SCHEMA_VERSION = "1.0.0"
KINDS = ("dna", "rna", "protein", "structure")
TOP = {"schema", "schema_version", "id", "title", "created", "modified", "entities", "evidence", "links", "extensions"}
ENTITY_KEYS = {"id", "kind", "name", "description", "sequence", "circular", "features", "annotations", "origin"}
RELATIONS = ("derived_from", "translated_from", "chain_of", "analysed_by", "aligned_with")


def new(title: str = "Untitled project") -> dict:
    t = now_iso()
    return {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "id": "prj-" + uuid.uuid4().hex[:12],
            "title": title, "created": t, "modified": t, "entities": [], "evidence": [], "links": [], "extensions": {}}


def entity_from_record(rec: dict, origin: dict | None = None) -> dict:
    kind = {"dna": "dna", "rna": "rna", "protein": "protein"}.get(rec.get("type"), "dna")
    return {"id": rec.get("id") or rec.get("name") or "seq", "kind": kind, "name": rec.get("name", ""),
            "description": rec.get("description", ""), "sequence": rec["sequence"],
            "circular": bool(rec.get("circular")), "features": copy.deepcopy(rec.get("features", [])),
            "annotations": copy.deepcopy(rec.get("annotations", {})), "origin": origin or {}}


def add_entity(p: dict, ent: dict) -> dict:
    ids = {e["id"] for e in p["entities"]}
    base, n = ent["id"], 1
    while ent["id"] in ids:
        n += 1
        ent["id"] = f"{base}__{n}"
    p["entities"].append(ent)
    p["modified"] = now_iso()
    return ent


def add_evidence(p: dict, record: dict, subject_ids=()) -> None:
    ev.validate(record)
    if record["evidence_id"] not in {e["evidence_id"] for e in p["evidence"]}:
        p["evidence"].append(record)
    for sid in subject_ids:
        p["links"].append({"from": sid, "to": record["evidence_id"], "relation": "analysed_by"})
    p["modified"] = now_iso()


def validate(p: dict) -> None:
    if p.get("schema") != SCHEMA or not str(p.get("schema_version", "")).startswith("1."):
        raise ValueError("not a localbench.project 1.x file")
    extra = set(p) - TOP
    if extra:
        raise ValueError(f"unknown top-level keys {sorted(extra)}; put tool-specific data under 'extensions'")
    ids = set()
    for e in p["entities"]:
        if set(e) - ENTITY_KEYS or not {"id", "kind", "sequence"} <= set(e):
            raise ValueError(f"entity {e.get('id')}: keys must be within {sorted(ENTITY_KEYS)}")
        if e["kind"] not in KINDS:
            raise ValueError(f"entity {e['id']}: kind must be one of {KINDS}")
        if e["id"] in ids:
            raise ValueError(f"duplicate entity id {e['id']}")
        ids.add(e["id"])
    evids = set()
    for r in p["evidence"]:
        ev.validate(r)
        evids.add(r["evidence_id"])
    for link in p["links"]:
        if link.get("relation") not in RELATIONS:
            raise ValueError(f"unknown link relation {link.get('relation')}")
        for end in (link["from"], link["to"]):
            if end not in ids and end not in evids:
                raise ValueError(f"link endpoint {end} does not exist")


def dumps(p: dict) -> str:
    validate(p)
    return json.dumps(p, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def loads(text: str) -> dict:
    p = json.loads(text)
    validate(p)
    return p
