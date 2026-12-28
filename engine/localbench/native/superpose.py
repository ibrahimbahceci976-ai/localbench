"""Rigid-body superposition with iterative outlier rejection (independent implementation).

Method
------
* Optimal rotation: Horn's closed-form unit-quaternion solution (Horn 1987, J. Opt. Soc. Am. A 4:629),
  equivalent to Kabsch (1976/1978) but it can never return a reflection and has no matrix inversion,
  so collinear, planar, two-point and 180-degree cases need no special fallback. The 4x4 eigenproblem
  is solved with cyclic Jacobi (``linalg.jacobi_eigh``). RMSD is computed from the transformed
  coordinates, not from the eigenvalue identity, to avoid cancellation for near-perfect fits.
* Outlier rejection: the refinement used by PyMOL's ``fit``/``align`` (``ExecutiveRMS``, PyMOL
  open-source 3.1.0, BSD-style licence): after each fit, pairs with distance/RMSD > cutoff are
  dropped and the remainder refitted, up to ``cycles`` times; the loop stops early when nothing is
  rejected or when cutoff or RMSD falls to 1e-4 or below. Behaviour was established by reverse
  engineering the shipped binary, confirmed against the PyMOL source, and validated by executing
  PyMOL 3.1.0 (``references/golden/native/superpose_pymol.json``). No PyMOL code is included.

Coordinates are read from PDB or mmCIF text (model 1). Calculations use float64; PyMOL stores float32,
so agreement with PyMOL is at the 1e-5 Angstrom level.
"""
from __future__ import annotations

import math
import re

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError
from .linalg import jacobi_eigh

R_SMALL4 = 1e-4            # PyMOL R_SMALL4: refinement stops when cutoff or rmsd <= this
MAX_ATOMS = 500_000
ATOM_SETS = {"CA": {"CA"}, "backbone": {"N", "CA", "C", "O"}}


# ---------------------------------------------------------------- numerical core
def _centroid(pts):
    n = len(pts)
    return [sum(p[k] for p in pts) / n for k in range(3)]


def _check_coords(P, Q):
    if len(P) != len(Q):
        raise ToolError("invalid_input", f"coordinate sets differ in size ({len(P)} vs {len(Q)})")
    if not P:
        raise ToolError("invalid_input", "no atom pairs to superpose")
    for pts in (P, Q):
        for p in pts:
            if len(p) != 3 or not all(math.isfinite(x) for x in p):
                raise ToolError("numerical", "coordinates must be finite 3-vectors")


def quaternion_matrix(q) -> list:
    q0, q1, q2, q3 = q
    return [[q0*q0 + q1*q1 - q2*q2 - q3*q3, 2*(q1*q2 - q0*q3), 2*(q1*q3 + q0*q2)],
            [2*(q1*q2 + q0*q3), q0*q0 - q1*q1 + q2*q2 - q3*q3, 2*(q2*q3 - q0*q1)],
            [2*(q1*q3 - q0*q2), 2*(q2*q3 + q0*q1), q0*q0 - q1*q1 - q2*q2 + q3*q3]]


def apply(R, t, p):
    return [R[a][0] * p[0] + R[a][1] * p[1] + R[a][2] * p[2] + t[a] for a in range(3)]


def fit(P, Q) -> dict:
    """Least-squares rigid superposition of mobile P onto target Q (equal weights).

    Returns {"rotation": R, "translation": t, "rmsd": float, "distances": [...]} with x' = R x + t.
    """
    _check_coords(P, Q)
    n = len(P)
    cp, cq = _centroid(P), _centroid(Q)
    if n == 1:
        R = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    else:
        S = [[0.0] * 3 for _ in range(3)]
        for p, q in zip(P, Q):
            dp = (p[0] - cp[0], p[1] - cp[1], p[2] - cp[2])
            dq = (q[0] - cq[0], q[1] - cq[1], q[2] - cq[2])
            for a in range(3):
                for b in range(3):
                    S[a][b] += dp[a] * dq[b]
        (sxx, sxy, sxz), (syx, syy, syz), (szx, szy, szz) = S
        N = [[sxx + syy + szz, syz - szy, szx - sxz, sxy - syx],
             [syz - szy, sxx - syy - szz, sxy + syx, szx + sxz],
             [szx - sxz, sxy + syx, -sxx + syy - szz, syz + szy],
             [sxy - syx, szx + sxz, syz + szy, -sxx - syy + szz]]
        _, vecs = jacobi_eigh(N)
        q = vecs[0]
        norm = math.sqrt(sum(x * x for x in q))
        R = quaternion_matrix([x / norm for x in q])
    t = [cq[a] - sum(R[a][b] * cp[b] for b in range(3)) for a in range(3)]
    d = [math.dist(apply(R, t, p), q) for p, q in zip(P, Q)]
    rmsd = math.sqrt(sum(x * x for x in d) / n)
    return {"rotation": R, "translation": t, "rmsd": rmsd, "distances": d}


def rmsd_no_fit(P, Q) -> float:
    _check_coords(P, Q)
    return math.sqrt(sum(math.dist(p, q) ** 2 for p, q in zip(P, Q)) / len(P))


def shape(P) -> dict:
    """Dimensionality of a point set from the spectrum of its covariance (diagnostic only)."""
    n = len(P)
    if n < 2:
        return {"class": "point", "spread": [0.0, 0.0, 0.0]}
    c = _centroid(P)
    C = [[sum((p[a] - c[a]) * (p[b] - c[b]) for p in P) / n for b in range(3)] for a in range(3)]
    ev, _ = jacobi_eigh(C)
    ev = [max(x, 0.0) for x in ev]
    sd = [math.sqrt(x) for x in ev]                  # spread (Angstrom) along principal axes
    rel = 1e-6 * (sd[0] or 1.0)
    rank = sum(1 for x in sd if x > rel)
    return {"class": {0: "point", 1: "collinear", 2: "planar"}.get(rank, "general"),
            "spread": [round(x, 6) for x in sd]}


def superpose(P, Q, cutoff: float = 2.0, cycles: int = 5) -> dict:
    """Fit with PyMOL-compatible iterative outlier rejection.

    cutoff: reject pairs with distance > cutoff * current RMSD (relative, as in PyMOL); cycles: max cycles.
    """
    _check_coords(P, Q)
    if not math.isfinite(cutoff) or cutoff < 0:
        raise ToolError("invalid_parameter", "cutoff must be a finite number >= 0", "cutoff")
    if cycles < 0:
        raise ToolError("invalid_parameter", "cycles must be >= 0", "cycles")
    keep = list(range(len(P)))
    f = fit(P, Q)
    initial = f["rmsd"]
    log, cycles_run = [], 0
    for b in range(1, cycles + 1):
        if not (cutoff > R_SMALL4 and f["rmsd"] > R_SMALL4):
            break
        rms = f["rmsd"]
        nxt = [i for i, d in zip(keep, f["distances"]) if d / rms <= cutoff]
        rejected = sorted(set(keep) - set(nxt))
        if rejected:
            log.append({"cycle": b, "rejected": len(rejected), "rmsd_before": rms, "indices": rejected})
        keep = nxt
        if not keep:
            raise ToolError("numerical", "no atom pairs left after outlier rejection; increase the cutoff", "cutoff")
        f = fit([P[i] for i in keep], [Q[i] for i in keep])
        cycles_run = b
        if not rejected:
            break
    R, t = f["rotation"], f["translation"]
    all_d = [math.dist(apply(R, t, p), q) for p, q in zip(P, Q)]
    kept = set(keep)
    return {"rmsd": f["rmsd"], "rmsd_initial": initial, "rmsd_all_pairs_final_transform":
            math.sqrt(sum(x * x for x in all_d) / len(P)), "n_initial": len(P), "n_final": len(keep),
            "cycles_run": cycles_run, "rejections": log, "rotation": R, "translation": t,
            "kept": [i in kept for i in range(len(P))], "distances": all_d,
            "shape_mobile": shape([P[i] for i in keep]), "rmsd_no_fit": rmsd_no_fit(P, Q)}


# ---------------------------------------------------------------- structure input
def detect_format(text: str) -> str:
    return "mmcif" if re.search(r"^_atom_site\.", text, re.M) else "pdb"


def parse_atoms(text: str) -> list[dict]:
    """ATOM/HETATM records of the first model as dicts (chain, resseq, icode, resn, name, altloc, element, xyz)."""
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    atoms: list[dict] = []
    if detect_format(text) == "mmcif":
        from ..structure import parse_cif
        a = parse_cif(text).get("atom_site", {})
        n = len(a.get("id", []))
        col = lambda *names: next((a[k] for k in names if k in a), ["?"] * n)  # noqa: E731
        model, grp = col("pdbx_PDB_model_num"), col("group_PDB")
        chain, seq = col("auth_asym_id", "label_asym_id"), col("auth_seq_id", "label_seq_id")
        ins, resn = col("pdbx_PDB_ins_code"), col("auth_comp_id", "label_comp_id")
        name, alt = col("auth_atom_id", "label_atom_id"), col("label_alt_id")
        elem, xs, ys, zs = col("type_symbol"), col("Cartn_x"), col("Cartn_y"), col("Cartn_z")
        first = model[0] if n else "1"
        for k in range(n):
            if model[k] != first:
                continue
            try:
                xyz = (float(xs[k]), float(ys[k]), float(zs[k]))
            except ValueError:
                raise ToolError("invalid_input", f"atom_site row {k + 1}: unreadable coordinates") from None
            atoms.append({"record": grp[k], "chain": chain[k], "resseq": seq[k],
                          "icode": "" if ins[k] in "?." else ins[k], "resn": resn[k], "name": name[k].strip('"'),
                          "altloc": "" if alt[k] in "?." else alt[k], "element": elem[k], "xyz": xyz})
    else:
        models = 0
        for ln, line in enumerate(text.split("\n"), 1):
            rec = line[:6]
            if rec == "MODEL ":
                models += 1
                if models > 1:
                    break
            elif rec == "ENDMDL" and models:
                break
            elif rec in ("ATOM  ", "HETATM"):
                try:
                    xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
                except ValueError:
                    raise ToolError("invalid_input", f"PDB line {ln}: unreadable coordinates") from None
                atoms.append({"record": rec.strip(), "chain": line[21:22].strip(), "resseq": line[22:26].strip(),
                              "icode": line[26:27].strip(), "resn": line[17:20].strip(), "name": line[12:16].strip(),
                              "altloc": line[16:17].strip(), "element": line[76:78].strip(), "xyz": xyz})
    if len(atoms) > MAX_ATOMS:
        raise ToolError("resource", f"more than {MAX_ATOMS} atoms in model 1")
    for a in atoms:
        if not all(math.isfinite(x) for x in a["xyz"]):
            raise ToolError("numerical", "structure contains non-finite coordinates")
    return atoms


def select(atoms: list[dict], atom_set: str, chain: str = "", include_hetatm: bool = False) -> tuple[list, list]:
    """Filter atoms; keep the first alternate location of each atom. Returns (selected, warnings)."""
    warnings, out, seen = [], [], set()
    dropped_alt = 0
    for a in atoms:
        if chain and a["chain"] != chain:
            continue
        if a["record"] != "ATOM" and not include_hetatm:
            continue
        el = (a["element"] or a["name"][:1]).upper()
        if atom_set in ATOM_SETS:
            if a["name"] not in ATOM_SETS[atom_set]:
                continue
        elif atom_set == "heavy":
            if el in ("H", "D"):
                continue
        key = (a["chain"], a["resseq"], a["icode"], a["name"])
        if key in seen:
            dropped_alt += 1
            continue
        seen.add(key)
        out.append(a)
    if dropped_alt:
        warnings.append(f"{dropped_alt} alternate-location atom(s) ignored; the first location of each atom is used")
    return out, warnings


def label(a: dict) -> str:
    return f"{a['chain'] or '_'}/{a['resn']}{a['resseq']}{a['icode']}/{a['name']}"


def pair(mob: list, tgt: list, match: str, chains_fixed: bool) -> tuple[list, list, list]:
    """Pair atoms by residue number + atom name (chain too unless both chains were chosen) or by order."""
    warnings = []
    if match == "order":
        if len(mob) != len(tgt):
            raise ToolError("invalid_input", f"pairing by order needs equal atom counts (mobile {len(mob)}, "
                            f"target {len(tgt)})", "match")
        return mob, tgt, warnings
    key = (lambda a: (a["resseq"], a["icode"], a["name"])) if chains_fixed else \
          (lambda a: (a["chain"], a["resseq"], a["icode"], a["name"]))
    tmap = {key(a): a for a in tgt}
    pm, pt, resn_diff = [], [], 0
    for a in mob:
        b = tmap.get(key(a))
        if b is not None:
            pm.append(a)
            pt.append(b)
            resn_diff += a["resn"] != b["resn"]
    if resn_diff:
        warnings.append(f"{resn_diff} paired atom(s) belong to residues with different names (mutations?)")
    unpaired = len(mob) - len(pm), len(tgt) - len(pt)
    if any(unpaired):
        warnings.append(f"unpaired atoms: {unpaired[0]} in mobile, {unpaired[1]} in target")
    return pm, pt, warnings


def transform_pdb(text: str, R, t) -> str:
    """Rewrite the coordinates of every ATOM/HETATM line (all models) with x' = R x + t."""
    out = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:6] in ("ATOM  ", "HETATM") and len(line) >= 54:
            x = apply(R, t, (float(line[30:38]), float(line[38:46]), float(line[46:54])))
            line = line[:30] + "".join(f"{v:8.3f}" for v in x) + line[54:]
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------- tool
class SuperposeTool(NativeTool):
    method = ("Horn unit-quaternion least-squares superposition (Jacobi eigensolver) with PyMOL-compatible "
              "iterative outlier rejection (distance/RMSD > cutoff)")
    references = ["Horn BKP (1987) Closed-form solution of absolute orientation using unit quaternions. "
                  "J. Opt. Soc. Am. A 4(4):629-642.",
                  "Kabsch W (1976) Acta Cryst. A32:922-923; (1978) Acta Cryst. A34:827-828.",
                  "PyMOL open-source 3.1.0 (Schrodinger; BSD-style licence): behaviour reference for the "
                  "outlier-rejection loop of fit/align; no code included."]
    validation = {"oracle": "PyMOL open-source 3.1.0 _cmd.pyd executed headless",
                  "golden": "references/golden/native/superpose_pymol.json",
                  "test": "tests/test_native_superpose.py"}

    spec = ToolSpec(
        id="native.superpose", name="superpose", version="1.0.0", suite="LocalBench native",
        purpose="Superpose two protein structures (rigid body) and report RMSD with optional outlier rejection",
        backend="python:localbench.native.superpose",
        params=[
            Param("mobile", "structure", label="Mobile structure (moved)", required=True, level="parameter",
                  formats=["pdb", "mmcif"]),
            Param("target", "structure", label="Target structure (fixed)", required=True, level="parameter",
                  formats=["pdb", "mmcif"]),
            Param("atoms", "choice", label="Atoms used for the fit", default="CA", level="standard",
                  choices=[["CA", "C-alpha atoms"], ["backbone", "Backbone N, CA, C, O"],
                           ["heavy", "All non-hydrogen atoms"], ["all", "All atoms"]]),
            Param("mobile_chain", "string", label="Mobile chain (empty = all)", default="", level="standard"),
            Param("target_chain", "string", label="Target chain (empty = all)", default="", level="standard"),
            Param("match", "choice", label="Atom pairing", default="residue_number", level="advanced",
                  choices=[["residue_number", "Same residue number, insertion code and atom name"],
                           ["order", "In file order (equal counts required)"]]),
            Param("cutoff", "float", label="Outlier cutoff (multiples of RMSD)", default=2.0, minimum=0.0,
                  maximum=100.0, level="standard",
                  help="Pairs farther apart than cutoff x RMSD are rejected and the fit repeated (PyMOL default 2.0)"),
            Param("cycles", "integer", label="Outlier rejection cycles", default=5, minimum=0, maximum=100,
                  level="standard", help="0 = plain least-squares fit over all pairs (PyMOL align default 5)"),
            Param("include_hetatm", "boolean", label="Include HETATM records", default=False, level="advanced"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "RMSD, transform, per-pair distances"},
                 {"name": "mobile_superposed.pdb", "format": "pdb",
                  "description": "mobile structure moved onto the target (PDB input only)"}],
        resources={"timeout_s": 120, "max_input_mb": 50, "cpu": "low"},
        groups=["structure"],
        status={"superposition": "validated against PyMOL 3.1.0", "outlier_rejection": "validated against PyMOL 3.1.0"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        out, warnings = {}, []
        for name in ("mobile", "target"):
            text = inputs.get(name)
            if not isinstance(text, str) or not text.strip():
                raise ToolError("invalid_input", f"input '{name}' (PDB or mmCIF text) is required", name)
            if len(text.encode("utf-8", "replace")) > self.spec.resources["max_input_mb"] * 2**20:
                raise ToolError("resource", f"input '{name}' is larger than {self.spec.resources['max_input_mb']} MB", name)
            atoms = parse_atoms(text)
            if not atoms:
                raise ToolError("invalid_input", f"input '{name}' has no ATOM/HETATM coordinates", name)
            out[name] = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
        return out, warnings

    def _pairs(self, params, inputs):
        warnings = []
        sel = {}
        for name in ("mobile", "target"):
            atoms = parse_atoms(inputs[name])
            chain = params.get(f"{name}_chain") or ""
            s, w = select(atoms, params.get("atoms", "CA"), chain, bool(params.get("include_hetatm", False)))
            warnings += [f"{name}: {x}" for x in w]
            if not s:
                raise ToolError("invalid_input", f"no {params.get('atoms', 'CA')} atoms selected in {name}"
                                + (f" chain {chain}" if chain else ""), f"{name}_chain" if chain else "atoms")
            sel[name] = s
        fixed = bool(params.get("mobile_chain")) and bool(params.get("target_chain"))
        pm, pt, w = pair(sel["mobile"], sel["target"], params.get("match", "residue_number"), fixed)
        warnings += w
        if not pm:
            raise ToolError("invalid_input", "no atoms could be paired between mobile and target; "
                            "check chains, atom selection or use pairing by order", "match")
        return pm, pt, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        pm, pt, warnings = self._pairs(params, inputs)
        r = superpose([a["xyz"] for a in pm], [a["xyz"] for a in pt],
                      float(params.get("cutoff", 2.0)), int(params.get("cycles", 5)))
        if r["shape_mobile"]["class"] != "general":
            warnings.append(f"fitted atoms are {r['shape_mobile']['class']}: the rotation about the degenerate "
                            "axis is not determined by the data; RMSD is still the least-squares optimum")
        if len(pm) < 3:
            warnings.append(f"only {len(pm)} atom pair(s): RMSD is not a meaningful similarity measure")
        rnd = lambda v: round(v, 6)  # noqa: E731
        pairs = [{"mobile": label(a), "target": label(b), "distance": rnd(d), "kept": k}
                 for a, b, d, k in zip(pm, pt, r["distances"], r["kept"])]
        return {
            "rmsd": rnd(r["rmsd"]), "n_atoms": r["n_final"], "n_pairs": r["n_initial"],
            "rmsd_initial_fit": rnd(r["rmsd_initial"]), "rmsd_no_fit": rnd(r["rmsd_no_fit"]),
            "rmsd_all_pairs_final_transform": rnd(r["rmsd_all_pairs_final_transform"]),
            "cycles_run": r["cycles_run"],
            "rejections": [{"cycle": x["cycle"], "rejected": x["rejected"], "rmsd_before": rnd(x["rmsd_before"])}
                           for x in r["rejections"]],
            "rotation": [[rnd(v) for v in row] for row in r["rotation"]],
            "translation": [rnd(v) for v in r["translation"]],
            "transform_convention": "x_superposed = rotation @ x_mobile + translation (Angstrom)",
            "fitted_shape": r["shape_mobile"], "pairs": pairs, "warnings": warnings,
        }

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        if detect_format(inputs["mobile"]) != "pdb":
            return {}
        return {"mobile_superposed.pdb": transform_pdb(inputs["mobile"], result["rotation"], result["translation"])}

    def evidence_results(self, result: dict) -> list:
        s = "mobile onto target"
        return [{"name": "rmsd", "value": result["rmsd"], "unit": "Angstrom", "subject": s},
                {"name": "n_atoms", "value": result["n_atoms"], "unit": "atoms", "subject": s},
                {"name": "n_pairs", "value": result["n_pairs"], "unit": "atoms", "subject": s},
                {"name": "rmsd_initial_fit", "value": result["rmsd_initial_fit"], "unit": "Angstrom", "subject": s},
                {"name": "cycles_run", "value": result["cycles_run"], "unit": "cycles", "subject": s}]

    def table(self, result: dict) -> tuple[list, list]:
        return (["mobile_atom", "target_atom", "distance_A", "kept"],
                [[p["mobile"], p["target"], p["distance"], p["kept"]] for p in result["pairs"]])

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + sum(len(v) for v in inputs.values()) * 12 / 2**20


TOOL = SuperposeTool()


def superpose_structures(mobile: str, target: str, **params) -> dict:
    """Convenience API: superpose two PDB/mmCIF texts with tool defaults."""
    p = {x.name: x.default for x in TOOL.spec.params if x.type not in ("structure",)}
    p.update(params)
    TOOL.prepare(p, {"mobile": mobile, "target": target})
    return TOOL.run(p, {"mobile": mobile, "target": target})


__all__ = ["fit", "superpose", "shape", "parse_atoms", "select", "pair", "transform_pdb", "superpose_structures",
           "TOOL", "R_SMALL4"]
