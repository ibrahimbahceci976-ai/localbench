"""Deterministic exports. The scientific export depends only on the job configuration and outputs
(never on job id, interface mode or timestamps), so Guided and Expert runs of the same configuration
export byte-identical files. Provenance (when / which mode) stays in job.json."""
from __future__ import annotations

import csv
import html
import io
import json
import pathlib
import zipfile

from localbench import parsers
from localbench.fsutil import ROOT


def native_payload(job: dict) -> dict:
    """Native tools: result.json is already the deterministic scientific record; other outputs are raw text."""
    d = ROOT / job["out_dir"]
    env = json.loads((d / "result.json").read_text(encoding="utf-8"))
    raw = {n: (d / n).read_text(encoding="utf-8") for n in job.get("outputs", []) if n != "result.json"}
    return {"tool": job["tool"], "engine": f"LocalBench native {env['tool']} {env['version']} ({env['method']})",
            "config": job["config"], "results": env["result"], "graphs": {}, "raw_outputs": raw,
            "notes": [f"Validation: {env['validation'].get('oracle', '')} ({env['validation'].get('golden', '')})."],
            "warnings": env.get("warnings", []), "references": env.get("references", [])}


def scientific_payload(job: dict) -> dict:
    if job.get("backend", "").startswith("python:"):
        return native_payload(job)
    d = ROOT / job["out_dir"]
    tool = job["tool"].split(".", 1)[1]
    outputs, graphs = {}, {}
    for name in job.get("outputs", []):
        text = (d / name).read_text(encoding="latin-1")
        if name.startswith("graph") and name.endswith(".dat"):
            graphs[name] = parsers.graph_dat(text)
        else:
            outputs[name] = parsers.normalise(text)
    notes = ["'# Rundate:' lines are normalised so identical configurations export identically."]
    if tool == "pepinfo" and graphs:
        w = int(job["config"]["params"].get("hwindow", PEPINFO_DEFAULT_WINDOW))
        for g in graphs.values():
            _drop_window_padding(g, w)
        notes.append(f"Hydropathy graphs: EMBOSS pepinfo writes 0.00 at the {w // 2} leading and {w - w // 2 - 1} "
                     f"trailing positions where a window of {w} does not fit (pepinfo.c). Those placeholders are "
                     "removed here; they are not measured values. The raw EMBOSS text keeps them.")
    main = next((v for k, v in outputs.items() if k.startswith("outfile")), "")
    return {
        "tool": job["tool"], "engine": "EMBOSS 6.6.0 reference backend", "config": job["config"],
        "results": parsers.PARSERS[tool](main) if main else None, "graphs": graphs, "raw_outputs": outputs,
        "notes": notes,
    }


PEPINFO_DEFAULT_WINDOW = 9   # pepinfo.acd: hwindow default


def _drop_window_padding(g: dict, w: int) -> None:
    """Keep only positions with a full averaging window: x in [w//2 + 1, w//2 + L - w + 1] (1-based, L points).

    pepinfo.c fills w//2 leading and w - w//2 - 1 trailing positions with 0.00 instead of a value."""
    pts = g["points"]
    lo, hi = w // 2 + 1, w // 2 + len(pts) - w + 1
    g["points"] = [(x, y) for x, y in pts if lo <= x <= hi]
    g["window"] = w
    g["placeholders_removed"] = len(pts) - len(g["points"])


def to_json(job):
    return json.dumps(scientific_payload(job), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def to_csv(job) -> str:
    p = scientific_payload(job)
    tool = job["tool"].split(".", 1)[1]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["# tool", p["tool"], "config_hash", p["config"]["config_hash"]])
    r = p["results"]
    if job.get("backend", "").startswith("python:"):
        from localbench.native import registry as native
        head, rows = native.get(job["tool"]).table(r)
        w.writerow(head)
        w.writerows(rows)
    elif tool == "pepstats":
        w.writerow(["sequence", "molecular_weight", "residues", "charge", "isoelectric_point", "a280_reduced",
                    "a280_cystine", "inclusion_body_improbability"])
        for x in r:
            w.writerow([x[k] for k in ("sequence", "molecular_weight", "residues", "charge", "isoelectric_point",
                                       "a280_reduced", "a280_cystine", "inclusion_body_improbability")])
        w.writerow([])
        w.writerow(["sequence", "residue", "name", "number", "mole_pct", "dayhoff_stat"])
        for x in r:
            for c in x["composition"]:
                w.writerow([x["sequence"], c["code"], c["name"], c["number"], c["mole_pct"], c["dayhoff"]])
    elif tool == "iep":
        w.writerow(["sequence", "isoelectric_point", "ph", "bound", "charge"])
        for x in r:
            for row in x["curve"]:
                w.writerow([x["sequence"], x["isoelectric_point"], row["ph"], row["bound"], row["charge"]])
    elif tool in ("needle", "water"):
        keys = ["seq_a", "seq_b", "matrix", "gap_penalty", "extend_penalty", "length", "identity", "identity_pct",
                "similarity", "similarity_pct", "gaps", "gaps_pct", "score"]
        w.writerow(keys)
        for x in r:
            w.writerow([x[k] for k in keys])
    elif tool == "pepinfo":
        w.writerow(["section", "sequence", "position", "residue", "value"])
        for s in r["sections"]:
            for pos, res, val in s["values"]:
                w.writerow([s["title"], s["sequence"], pos, res, val])
        for name, g in sorted(p["graphs"].items()):
            w.writerow([])
            w.writerow([f"# {name}", g["title"], g["xtitle"], g["ytitle"]])
            for x, y in g["points"]:
                w.writerow([name, "", x, "", y])
    return buf.getvalue()


def to_html(job) -> str:
    p = scientific_payload(job)
    e = html.escape
    raw = "".join(f"<h3>{e(k)}</h3><pre>{e(v)}</pre>" for k, v in sorted(p["raw_outputs"].items()))
    return (f"<!doctype html><html lang='tr'><head><meta charset='utf-8'><title>LocalBench rapor</title>"
            f"<style>body{{font:14px system-ui;margin:24px;color:#1b2230}}pre{{background:#f4f6f9;padding:10px;"
            f"overflow:auto;font-size:12px}}code{{font-size:12px}}</style></head><body>"
            f"<h1>{e(p['tool'])}</h1><p>{e(p['engine'])} · config <code>{e(p['config']['config_hash'])}</code></p>"
            f"<h2>Configuration</h2><pre>{e(json.dumps(p['config'], indent=1, sort_keys=True))}</pre>"
            f"<h2>Parsed results</h2><pre>{e(json.dumps(p['results'], indent=1, sort_keys=True)[:200000])}</pre>"
            f"<h2>Raw outputs</h2>{raw}<p><small>{e(' '.join(p['notes']))}</small></p></body></html>\n")


def to_zip(job) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("result.json", to_json(job)), ("result.csv", to_csv(job)), ("report.html", to_html(job)),
                           ("job_config.json", json.dumps(job["config"], indent=1, sort_keys=True) + "\n")):
            zi = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))   # fixed timestamp -> reproducible zip
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return buf.getvalue()


EXPORTERS = {"json": ("application/json", to_json), "csv": ("text/csv", to_csv), "html": ("text/html", to_html),
             "zip": ("application/zip", to_zip)}
