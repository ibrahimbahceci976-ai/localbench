"""Read-only PDB / mmCIF metadata reader for the structure viewer (P2). Standard library only.

LocalBench does not predict structures. This module only reports what a file says:
identity, method, resolution, chains and their sequences, and *confidence metrics only when the file declares
them*. In mmCIF that means ModelCIF ``_ma_qa_metric`` / ``_ma_qa_metric_local`` (e.g. pLDDT). The PDB format
has no field that declares what the B-factor column means, so B-factors are always reported as B-factors;
a TITLE that mentions AlphaFold is reported as a hint, never turned into a confidence value.
"""
from __future__ import annotations

import re
import shlex

THREE = {"ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C", "GLN": "Q", "GLU": "E", "GLY": "G", "HIS": "H",
         "ILE": "I", "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P", "SER": "S", "THR": "T", "TRP": "W",
         "TYR": "Y", "VAL": "V", "SEC": "U", "PYL": "O", "MSE": "M", "ASX": "B", "GLX": "Z", "UNK": "X",
         "DA": "A", "DC": "C", "DG": "G", "DT": "T", "DU": "U", "A": "A", "C": "C", "G": "G", "U": "U", "T": "T"}
NUC_CODES = {"DA", "DC", "DG", "DT", "DU", "A", "C", "G", "U", "T"}
MAX_ATOMS = 2_000_000


def _seq_of(resnames: list) -> tuple[str, str]:
    seq = "".join(THREE.get(r, "X") for r in resnames)
    kind = "nucleotide" if resnames and all(r in NUC_CODES for r in resnames) else "protein"
    return seq, kind


def _summ(values: list) -> dict:
    if not values:
        return {}
    return {"n": len(values), "min": round(min(values), 2), "max": round(max(values), 2),
            "mean": round(sum(values) / len(values), 2)}


# ---------------------------------------------------------------- PDB
def read_pdb(text: str, warnings: list, report: dict) -> dict:
    info = {"format": "pdb", "id": "", "title": "", "method": "", "resolution_A": None, "models": 0, "chains": [],
            "b_factor": {}, "confidence": None, "hints": []}
    seqres: dict[str, list] = {}
    atom_res: dict[str, list] = {}
    last: dict[str, tuple] = {}
    bvals, natoms, model = [], 0, 0
    other = set()
    for line in text.split("\n"):
        rec = line[:6]
        if rec == "HEADER":
            info["id"] = line[62:66].strip()
        elif rec == "TITLE ":
            info["title"] = (info["title"] + " " + line[10:].strip()).strip()
        elif rec == "EXPDTA":
            info["method"] = line[10:].strip()
        elif rec == "REMARK" and line[7:10].strip() == "2" and "RESOLUTION." in line:
            m = re.search(r"RESOLUTION\.\s+([\d.]+)", line)
            info["resolution_A"] = float(m.group(1)) if m else None
        elif rec == "SEQRES":
            seqres.setdefault(line[11].strip() or "_", []).extend(line[19:].split())
        elif rec == "MODEL ":
            model += 1
        elif rec in ("ATOM  ", "HETATM"):
            natoms += 1
            if natoms > MAX_ATOMS:
                raise ValueError(f"more than {MAX_ATOMS} atoms")
            if model > 1:
                continue
            ch = line[21].strip() or "_"
            key = (line[22:27], line[17:20].strip())
            if rec == "ATOM  " and last.get(ch) != key:
                atom_res.setdefault(ch, []).append(key[1])
                last[ch] = key
            try:
                bvals.append(float(line[60:66]))
            except ValueError:
                pass
        elif rec.strip() and rec.strip() not in ("END", "TER", "ENDMDL", "REMARK", "CRYST1", "COMPND", "SOURCE",
                                                 "KEYWDS", "AUTHOR", "REVDAT", "JRNL", "CONECT", "MASTER",
                                                 "ORIGX1", "ORIGX2", "ORIGX3", "SCALE1", "SCALE2", "SCALE3"):
            other.add(rec.strip())
    info["models"] = max(model, 1)
    for ch in sorted(set(seqres) | set(atom_res)):
        names = seqres.get(ch) or atom_res.get(ch, [])
        seq, kind = _seq_of(names)
        info["chains"].append({"chain": ch, "kind": kind, "sequence": seq,
                               "source": "SEQRES" if ch in seqres else "ATOM records (observed residues only)",
                               "observed_residues": len(atom_res.get(ch, []))})
    info["atoms"] = natoms
    info["b_factor"] = _summ(bvals)
    if re.search(r"ALPHAFOLD", info["title"], re.I):
        info["hints"].append("TITLE mentions AlphaFold. In AlphaFold DB files the B-factor column usually holds "
                             "pLDDT, but the PDB format does not declare this; values are shown as B-factors. "
                             "Use the mmCIF (ModelCIF) file to get declared confidence metrics.")
    report["preserved"] += ["HEADER id, TITLE, EXPDTA, resolution (REMARK 2)", "chains and sequences (SEQRES or ATOM)",
                            "B-factor summary (first model)"]
    report["unsupported"].append("coordinates are passed to the viewer unchanged; LocalBench does not interpret them")
    if model > 1:
        report["unsupported"].append(f"models 2..{model}: sequences/B-factors read from model 1 only")
    if other:
        report["unknown"].append("record types not interpreted: " + ", ".join(sorted(other)[:20]))
    return info


# ---------------------------------------------------------------- mmCIF
def _cif_tokens(text: str):
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith(";"):
            buf = [line[1:]]
            i += 1
            while i < len(lines) and not lines[i].startswith(";"):
                buf.append(lines[i])
                i += 1
            yield "\n".join(buf).strip()
            i += 1
            continue
        s = line.split("#", 1)[0] if not ("'" in line or '"' in line) else line
        if s.strip():
            try:
                yield from shlex.split(s, posix=True)
            except ValueError:
                yield from s.split()
        i += 1


def parse_cif(text: str) -> dict:
    """Very small mmCIF reader: returns {category: {item: [values]}} for loops and single items."""
    data: dict[str, dict[str, list]] = {}
    toks = list(_cif_tokens(text))
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "loop_":
            names = []
            i += 1
            while i < len(toks) and toks[i].startswith("_"):
                names.append(toks[i])
                i += 1
            vals = []
            while i < len(toks) and not toks[i].startswith("_") and toks[i] != "loop_" and not toks[i].startswith("data_"):
                vals.append(toks[i])
                i += 1
            if names:
                for k, n in enumerate(names):
                    cat, _, item = n[1:].partition(".")
                    data.setdefault(cat, {})[item] = vals[k::len(names)]
            continue
        if t.startswith("_") and "." in t and i + 1 < len(toks):
            cat, _, item = t[1:].partition(".")
            data.setdefault(cat, {})[item] = [toks[i + 1]]
            i += 2
            continue
        i += 1
    return data


def read_mmcif(text: str, warnings: list, report: dict) -> dict:
    c = parse_cif(text)
    g = lambda cat, item: (c.get(cat, {}).get(item) or [""])[0]  # noqa: E731
    info = {"format": "mmcif", "id": g("entry", "id"), "title": g("struct", "title"), "method": g("exptl", "method"),
            "resolution_A": None, "models": 1, "chains": [], "b_factor": {}, "confidence": None, "hints": []}
    try:
        info["resolution_A"] = float(g("refine", "ls_d_res_high"))
    except ValueError:
        pass
    a = c.get("atom_site", {})
    n = len(a.get("id", []))
    if n > MAX_ATOMS:
        raise ValueError(f"more than {MAX_ATOMS} atoms")
    models = a.get("pdbx_PDB_model_num") or ["1"] * n
    info["models"] = len(set(models)) or 1
    asym = a.get("label_asym_id") or a.get("auth_asym_id") or []
    auth = a.get("auth_asym_id") or asym
    comp, seqid, grp = a.get("label_comp_id", []), a.get("label_seq_id", []), a.get("group_PDB", ["ATOM"] * n)
    first = models[0] if models else "1"
    residues: dict[str, list] = {}
    seen = set()
    bvals = []
    for k in range(n):
        if models[k] != first:
            continue
        try:
            bvals.append(float(a["B_iso_or_equiv"][k]))
        except (KeyError, ValueError, IndexError):
            pass
        if grp[k] != "ATOM":
            continue
        key = (asym[k], seqid[k])
        if key not in seen:
            seen.add(key)
            residues.setdefault(asym[k], []).append(comp[k])
    chain_auth = {asym[k]: auth[k] for k in range(len(asym))}
    for ch, names in sorted(residues.items()):
        seq, kind = _seq_of(names)
        info["chains"].append({"chain": ch, "auth_chain": chain_auth.get(ch, ch), "kind": kind, "sequence": seq,
                               "source": "atom_site (observed residues only)", "observed_residues": len(names)})
    info["atoms"] = n
    info["b_factor"] = _summ(bvals)
    # declared confidence metrics (ModelCIF)
    qm = c.get("ma_qa_metric", {})
    loc = c.get("ma_qa_metric_local", {})
    if qm.get("id"):
        metrics = {qm["id"][k]: {"name": qm.get("name", [""] * 99)[k], "type": qm.get("type", [""] * 99)[k],
                                 "mode": qm.get("mode", [""] * 99)[k]} for k in range(len(qm["id"]))}
        local = [m for m in metrics.values() if m["mode"] == "local"]
        vals_by_metric: dict[str, list] = {}
        for k, mid in enumerate(loc.get("metric_id", [])):
            try:
                vals_by_metric.setdefault(mid, []).append(float(loc["metric_value"][k]))
            except (ValueError, KeyError, IndexError):
                pass
        glob = c.get("ma_qa_metric_global", {})
        info["confidence"] = {
            "declared_by": "ModelCIF _ma_qa_metric",
            "metrics": [{**metrics[m], "id": m, "per_residue": _summ(v)} for m, v in vals_by_metric.items() if m in metrics],
            "global": [{**metrics.get(mid, {}), "id": mid, "value": glob["metric_value"][k]}
                       for k, mid in enumerate(glob.get("metric_id", []))],
            "meaning": "pLDDT estimates per-residue local confidence of a predicted model (0–100); it is not an "
                       "experimental B-factor and says nothing about relative domain placement.",
        } if local or glob.get("metric_id") else None
        if not local and not glob.get("metric_id"):
            warnings.append("_ma_qa_metric present without values; no confidence shown")
    report["preserved"] += ["entry id, title, method, resolution", "chains and observed sequences (atom_site, model 1)",
                            "B-factor summary", "ModelCIF confidence metrics (if declared)"]
    report["unsupported"].append("coordinates are passed to the viewer unchanged; other categories not interpreted")
    known = {"atom_site", "entry", "struct", "exptl", "refine", "ma_qa_metric", "ma_qa_metric_local", "ma_qa_metric_global"}
    rest = sorted(set(c) - known)
    if rest:
        report["unknown"].append(f"{len(rest)} mmCIF categories not interpreted (e.g. {', '.join(rest[:6])})")
    return info


def read_structure(text: str, fmt: str, warnings: list, report: dict) -> dict:
    return read_mmcif(text, warnings, report) if fmt == "mmcif" else read_pdb(text, warnings, report)


def chain_records(info: dict) -> list:
    """Chain sequences as ordinary records, so a chain can be opened in the sequence workbench."""
    out = []
    for c in info.get("chains", []):
        if not c["sequence"]:
            continue
        name = f"{info.get('id') or 'structure'}_{c['chain']}"
        out.append({"id": name, "name": name, "description": f"chain {c['chain']} ({c['source']})",
                    "header": name, "sequence": c["sequence"], "circular": False, "features": [], "annotations": {},
                    "type": "protein" if c["kind"] == "protein" else "dna", "length": len(c["sequence"]),
                    "problems": []})
    return out
