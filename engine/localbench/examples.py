"""Example data sets, described once in ``examples/manifest.json``.

Adding an example is a two-step job with no code change: put the file under ``examples/`` and add one
record to the manifest. The launcher, the protocol packs (``localbench.protocols``) and ``/api/examples`` all
read this one catalogue, so a new file shows up everywhere at once.

A record is interface metadata plus the input files of one runnable configuration::

    {"id": "lysozyme_pair", "label": "...", "kind": "protein",
     "inputs": {"asequence": "protein/01_lizozim_insan.fasta",
                "bsequence": "protein/02_lizozim_tavuk.fasta"},
     "source": "...", "synthetic": false, "starter": false, "scenario": false, "note": "..."}

``inputs`` keys are the tool input names used by ``POST /api/jobs``, so a record can be handed to the
job engine unchanged. ``scenario`` marks the deliberately broken or mismatched inputs that exist to
show how the application refuses them; those are never offered as a starting point in the interface
and are skipped when a protocol runs on a sequence the user brings.

Record counts and residue counts are measured from the files here, never typed into the manifest.
"""
from __future__ import annotations

import pathlib

from . import seqio
from .fsutil import ROOT, read_json, rel

DIR = ROOT / "examples"
MANIFEST = DIR / "manifest.json"
SCHEMA = "localbench.examples"
KINDS = ("protein", "dna", "mixed")       # "mixed" exists only for deliberate mismatch scenarios
RECORD_KEYS = {"id", "label", "kind", "inputs", "source", "synthetic", "starter", "scenario", "note"}


class ExampleError(RuntimeError):
    """The manifest and the files on disk disagree; always a packaging error, never user input."""


def _file(relpath: str) -> pathlib.Path:
    # the manifest is committed data, but an example may still only ever come from examples/
    if not isinstance(relpath, str) or not relpath:
        raise ExampleError(f"{rel(MANIFEST)}: input path must be a non-empty string")
    p = (DIR / relpath).resolve()
    if DIR.resolve() not in p.parents:
        raise ExampleError(f"{rel(MANIFEST)}: '{relpath}' is outside {rel(DIR)}")
    if not p.is_file():
        raise ExampleError(f"{rel(MANIFEST)}: example file '{relpath}' is missing")
    return p


def _stats(text: str) -> dict:
    """Measured size of one input file (never read from the manifest)."""
    try:
        recs = seqio.parse_fasta(text)
    except ValueError:                     # a scenario file is unparseable on purpose (empty record, …)
        return {"records": None, "residues": None}
    return {"records": len(recs), "residues": sum(len(s) for _, s in recs)}


def load() -> dict:
    """Every example as ``{id: record}`` with the input texts read in. Raises ExampleError if broken."""
    data = read_json(MANIFEST)
    if not data:
        raise ExampleError(f"{rel(MANIFEST)} is missing or empty")
    if data.get("schema") != SCHEMA:
        raise ExampleError(f"{rel(MANIFEST)}: schema must be '{SCHEMA}'")
    out: dict[str, dict] = {}
    for rec in data.get("examples") or []:
        unknown = set(rec) - RECORD_KEYS
        if unknown:
            raise ExampleError(f"{rel(MANIFEST)}: unknown key(s) {', '.join(sorted(unknown))}")
        eid, label, kind = rec.get("id"), rec.get("label"), rec.get("kind")
        if not eid or not label:
            raise ExampleError(f"{rel(MANIFEST)}: every record needs an id and a label")
        if eid in out:
            raise ExampleError(f"{rel(MANIFEST)}: duplicate id '{eid}'")
        if kind not in KINDS:
            raise ExampleError(f"{rel(MANIFEST)}: '{eid}' has kind '{kind}'; expected one of {', '.join(KINDS)}")
        inputs = rec.get("inputs") or {}
        if not inputs:
            raise ExampleError(f"{rel(MANIFEST)}: '{eid}' has no inputs")
        texts, stats = {}, {}
        for name, relpath in inputs.items():
            texts[name] = _file(relpath).read_text(encoding="utf-8")
            stats[name] = _stats(texts[name])
        scenario = bool(rec.get("scenario"))
        if rec.get("starter") and scenario:
            raise ExampleError(f"{rel(MANIFEST)}: '{eid}' is a scenario and cannot be a starter")
        out[eid] = {"id": eid, "label": label, "kind": kind, "source": rec.get("source", ""),
                    "synthetic": bool(rec.get("synthetic")), "starter": bool(rec.get("starter")),
                    "scenario": scenario, "note": rec.get("note", ""),
                    "files": dict(inputs), "inputs": texts, "stats": stats}
    if not out:
        raise ExampleError(f"{rel(MANIFEST)}: no examples")
    return out


def get(example_id: str) -> dict:
    """One record. Raises KeyError for an unknown id (the server answers 404)."""
    return load()[example_id]


def by_files(load_result: dict | None = None) -> dict:
    """``{(("sequence", "protein/01_….fasta"), …): id}`` so a run can be traced back to its example."""
    return {tuple(sorted(r["files"].items())): eid for eid, r in (load_result or load()).items()}
