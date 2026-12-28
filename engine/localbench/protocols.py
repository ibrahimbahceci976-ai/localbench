"""Protocol packs: an ordered list of real runs over the ONE job engine.

A pack is committed data (``library/protocols/*.json``) written by ``tools/make_protocol_pack.py`` from
``examples/EXPECTED.json``, so every expected value in it was produced by the engine itself and nothing
is typed in by hand. One mechanism serves two purposes:

* **pack input** — each step runs on its own example and the result is compared with the expectation,
  which is what makes the pack a self-check of the application;
* **own input** — the same steps, the same tools and the same job engine run on a sequence the user
  brings; there is nothing to compare against, so expectations are void and the run is a plain report.

A step::

    {"id": "lizozim_pepstats", "tool": "emboss.pepstats", "example": "lysozyme_human", "params": {},
     "kind": "protein", "scenario": false, "substitute": "sequence",
     "expect": {"status": "done", "warnings": [], "result": [{…}]}}

``scenario`` steps exist to show that the application refuses or flags bad input; they only make sense
with their own example, so ``plan()`` leaves them out of a run on the user's own sequence.
"""
from __future__ import annotations

import json

from . import examples as ex
from .fsutil import ROOT, read_json, rel

DIR = ROOT / "library" / "protocols"
SCHEMA = "localbench.protocol"
# Relative tolerance. The engine reproduces its own recorded numbers, so this only absorbs float
# repr differences; a real change in a scientific value must fail the step.
TOLERANCE = 1e-6
PACK_TYPES = {"run", "wetlab"}
STEP_KEYS = {"id", "tool", "example", "params", "kind", "scenario", "substitute", "expect"}
WETLAB_STEP_KEYS = {"id", "title", "instruction", "duration_min", "temp_c", "tip", "safety", "checklist", "rea_tool"}
WETLAB_TOOLS = {"cloning", "calc", "map", "workbench", "protocol", "inventory"}
SKIP_SCENARIO = "scenario"
SKIP_KIND = "kind"
SKIP_DUPLICATE = "duplicate-tool"
# Shown wherever an example's label would be shown, when the sequence came from the user instead.
OWN_TEXT_LABEL = "kendi diziniz (yapıştırılan metin)"


class ProtocolError(RuntimeError):
    """A pack on disk is malformed; always a packaging error, never user input."""


def ids() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.json")) if DIR.is_dir() else []


def load(pid: str) -> dict:
    """One pack, validated. Raises KeyError for an unknown id so the server can answer 404."""
    if not pid or not pid.replace("-", "").replace("_", "").isalnum():
        raise KeyError(pid)
    path = DIR / f"{pid}.json"
    data = read_json(path)
    if not data:
        raise KeyError(pid)
    if data.get("schema") != SCHEMA:
        raise ProtocolError(f"{rel(path)}: schema must be '{SCHEMA}'")
    for key in ("id", "title", "steps"):
        if not data.get(key):
            raise ProtocolError(f"{rel(path)}: '{key}' is required")
    if data["id"] != pid:
        raise ProtocolError(f"{rel(path)}: id '{data['id']}' does not match the file name")
    pack_type = data.get("pack_type", "run")
    if pack_type not in PACK_TYPES:
        raise ProtocolError(f"{rel(path)}: pack_type must be one of {sorted(PACK_TYPES)}")
    data["pack_type"] = pack_type
    seen = set()
    if pack_type == "wetlab":
        for req in ("description", "category", "disclaimer"):
            if not isinstance(data.get(req), str) or not data[req].strip():
                raise ProtocolError(f"{rel(path)}: wetlab pack requires non-empty '{req}'")
        sources = data.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ProtocolError(f"{rel(path)}: wetlab pack requires at least one citation in 'sources'")
        for idx, src_item in enumerate(sources):
            if not isinstance(src_item, dict) or not src_item.get("title") or not src_item.get("citation"):
                raise ProtocolError(f"{rel(path)}: sources[{idx}] requires 'title' and 'citation'")
        for tbl_idx, tbl in enumerate(data.get("tables") or []):
            if (not isinstance(tbl, dict) or not tbl.get("title")
                    or not isinstance(tbl.get("columns"), list) or not isinstance(tbl.get("rows"), list)):
                raise ProtocolError(f"{rel(path)}: tables[{tbl_idx}] requires 'title', 'columns' and 'rows'")
        for st in data["steps"]:
            if not isinstance(st, dict):
                raise ProtocolError(f"{rel(path)}: every step must be an object")
            unknown = set(st) - WETLAB_STEP_KEYS
            if unknown:
                raise ProtocolError(f"{rel(path)}: step '{st.get('id')}' has unknown key(s) "
                                    f"{', '.join(sorted(unknown))}")
            for key in ("id", "title", "instruction"):
                if not isinstance(st.get(key), str) or not st[key].strip():
                    raise ProtocolError(f"{rel(path)}: wetlab step requires non-empty '{key}'")
            if st["id"] in seen:
                raise ProtocolError(f"{rel(path)}: duplicate step id '{st['id']}'")
            seen.add(st["id"])
            if "checklist" in st and (not isinstance(st["checklist"], list)
                                      or not all(isinstance(x, str) and x.strip() for x in st["checklist"])):
                raise ProtocolError(f"{rel(path)}: step '{st['id']}' checklist must be a list of strings")
            if "rea_tool" in st and st["rea_tool"] not in WETLAB_TOOLS:
                raise ProtocolError(f"{rel(path)}: step '{st['id']}' unknown rea_tool '{st['rea_tool']}'")
        return data

    for st in data["steps"]:
        unknown = set(st) - STEP_KEYS
        if unknown:
            raise ProtocolError(f"{rel(path)}: step '{st.get('id')}' has unknown key(s) "
                                f"{', '.join(sorted(unknown))}")
        for key in ("id", "tool", "example", "expect"):
            if not st.get(key):
                raise ProtocolError(f"{rel(path)}: every step needs '{key}'")
        if st["id"] in seen:
            raise ProtocolError(f"{rel(path)}: duplicate step id '{st['id']}'")
        seen.add(st["id"])
        if not isinstance(st.get("params"), dict):
            raise ProtocolError(f"{rel(path)}: step '{st['id']}' params must be an object")
        if not st["expect"].get("status"):
            raise ProtocolError(f"{rel(path)}: step '{st['id']}' has no expected status")
    data.setdefault("tolerance", TOLERANCE)
    return data


def step(pack: dict, step_id: str) -> dict:
    """One step of a pack. Raises KeyError for an unknown id."""
    for st in pack["steps"]:
        if st["id"] == step_id:
            return st
    raise KeyError(step_id)


def catalogue() -> list[dict]:
    """Short description of every pack, for the interface and for ``GET /api/protocols``."""
    out = []
    loaded = [load(pid) for pid in ids()]
    loaded.sort(key=lambda p: (0 if p.get("pack_type", "run") == "run" else 1, p["id"]))
    for p in loaded:
        out.append({"id": p["id"], "title": p["title"], "description": p.get("description", ""),
                    "pack_type": p.get("pack_type", "run"),
                    "category": p.get("category", "Doğrulama" if p.get("pack_type", "run") == "run" else "Tezgâh"),
                    "duration_min": p.get("duration_min"),
                    "sources_count": len(p.get("sources") or []),
                    "engine": p.get("engine", ""), "source": p.get("source", ""),
                    "generated_by": p.get("generated_by", ""), "generated": p.get("generated", ""),
                    "steps": len(p["steps"]),
                    "scenario_steps": sum(1 for s in p["steps"] if s.get("scenario"))})
    return out


def plan(pack: dict, kind: str) -> list[dict]:
    """Which steps can run on a sequence the user brings, and why the others cannot.

    Reasons are codes, not sentences: the interface turns them into its own language.
    A tool runs once per plan — the pack repeats tools on different examples on purpose, which would
    only mean running the same configuration on the same input several times here.
    """
    if pack.get("pack_type", "run") == "wetlab":
        return []
    out, seen = [], set()
    for st in pack["steps"]:
        key = (st["tool"], json.dumps(st.get("params") or {}, sort_keys=True))
        if st.get("scenario") or not st.get("substitute"):
            out.append({"step": st["id"], "run": False, "reason": SKIP_SCENARIO})
        elif st.get("kind") != kind:
            out.append({"step": st["id"], "run": False, "reason": f"{SKIP_KIND}:{st.get('kind')}"})
        elif key in seen:
            out.append({"step": st["id"], "run": False, "reason": SKIP_DUPLICATE})
        else:
            seen.add(key)
            out.append({"step": st["id"], "run": True, "reason": None})
    return out


def resolve_inputs(st: dict, own=None, catalogue_: dict | None = None) -> tuple[dict, dict]:
    """Input texts for one step.

    ``own`` is ``None`` (the step's own example), ``("example", id)`` or ``("text", fasta)``. Inputs the
    user's choice does not cover keep coming from the step's example, so a pair alignment still has its
    second sequence. How much a choice covers differs on purpose:

    * ``("text", …)`` fills the one input named by the step's ``substitute`` field. A pair alignment
      therefore runs the user's sequence against the pack's second sequence.
    * ``("example", id)`` fills every input the picked example has in common with the step's one, so a
      pair example replaces *both* sequences of an alignment - the user picked a pair, they get the pair.

    The second return value records what was used (``substituted`` lists the inputs that were filled),
    so the report and the interface can say which half of a pair came from where.
    """
    cat = catalogue_ if catalogue_ is not None else ex.load()
    entry = cat[st["example"]]                       # KeyError -> unknown example -> 404
    inputs = dict(entry["inputs"])
    source = {"mode": "pack", "example": st["example"], "label": entry["label"],
              "kind": entry["kind"], "substituted": []}
    if own is None:
        return inputs, source
    if not st.get("substitute"):
        # ValueError, not ProtocolError: the pack is fine, the request asked for something it cannot do
        raise ValueError(f"step '{st['id']}' is a scenario step and only runs on its own example")
    mode, value = own
    if mode == "example":
        picked = cat[value]                          # KeyError -> unknown example -> 404
        shared = {n: t for n, t in picked["inputs"].items() if n in inputs}
        if not shared:
            text = picked["inputs"].get("sequence") or next(iter(picked["inputs"].values()))
            shared = {st["substitute"]: text}
        inputs.update(shared)
        source.update(mode="example", example=value, label=picked["label"],
                      kind=picked["kind"], substituted=sorted(shared))
    elif mode == "text":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("empty sequence input")
        inputs[st["substitute"]] = value
        # An empty label and kind made the record read as "source unknown" in the report and the interface
        # (audit of 22 December 2026, small item 4). Say plainly where the sequence came from, and keep the
        # step's own input kind: the user's text was put into exactly that slot.
        source.update(mode="text", example=None, label=OWN_TEXT_LABEL, kind=st.get("kind") or "",
                      substituted=[st["substitute"]])
    else:
        raise ValueError(f"unknown input mode '{mode}'")
    return inputs, source


# ---------------------------------------------------------------- comparison
def _close(expected, actual, tol: float):
    """True/False for two numbers, None when at least one of them is not a number."""
    try:
        e, a = float(expected), float(actual)
    except (TypeError, ValueError):
        return None
    if e != e or a != a:                             # NaN never compares equal
        return False
    return abs(a - e) <= tol * max(1.0, abs(e))


def _row(field: str, expected, actual, tol: float, record: str | None = None) -> dict:
    num = _close(expected, actual, tol)
    row = {"field": field, "expected": expected, "actual": actual,
           "ok": bool(num) if num is not None else expected == actual}
    if num is not None and not row["ok"]:
        row["delta"] = float(actual) - float(expected)
    if record:
        row["record"] = record
    return row


def _titles(actual) -> list | None:
    """Section titles of a scan, whether they arrive as objects (a job) or as plain titles (a pack)."""
    if not isinstance(actual, dict) or not isinstance(actual.get("sections"), list):
        return None
    return [s.get("title") if isinstance(s, dict) else s for s in actual["sections"]]


def _result_rows(expected, actual, tol: float) -> list[dict]:
    if expected is None:
        return []
    if isinstance(expected, dict):                   # pepinfo: the section titles of the scan
        return [_row("sections", expected.get("sections"), _titles(actual), tol)]
    rows = [_row("records", len(expected), len(actual) if isinstance(actual, list) else None, tol)]
    if not isinstance(actual, list) or len(actual) != len(expected):
        return rows
    for i, erec in enumerate(expected):
        arec = actual[i] if isinstance(actual[i], dict) else {}
        label = erec.get("sequence") or f"#{i + 1}"
        for field, value in erec.items():
            rows.append(_row(field, value, arec.get(field), tol, record=label))
    return rows


def compare(expect: dict, actual: dict, tol: float = TOLERANCE) -> dict:
    """Compare one finished step with its expectation.

    ``actual`` is ``{"status", "results", "warnings", "error"}`` as the job engine reports it. Status,
    every recorded scientific value, the rejection message and the warning list all have to match: a
    warning that stopped appearing is a change in behaviour, so it fails the step too.
    """
    rows = [_row("status", expect.get("status"), actual.get("status"), tol)]
    if expect.get("status") in ("rejected", "failed"):
        rows.append(_row("error", expect.get("error"), actual.get("error"), tol))
    else:
        rows += _result_rows(expect.get("result"), actual.get("results"), tol)
    rows.append(_row("warnings", sorted(expect.get("warnings") or []),
                     sorted(actual.get("warnings") or []), tol))
    failed = [r for r in rows if not r["ok"]]
    return {"verdict": "fail" if failed else "pass", "checked": len(rows),
            "failed": [r["field"] for r in failed], "tolerance": tol, "rows": rows}
