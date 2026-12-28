"""Generate references/golden/native/superpose_pymol.json by EXECUTING PyMOL open-source 3.1.0.

Run once, outside the product (PyMOL is not a LocalBench dependency):
    python -I validation/native/make_golden_superpose.py <pymol_rt_dir>
<pymol_rt_dir> holds pymol_rt.py (REA-Research/validation/pymol), which loads the unmodified _cmd.pyd headless
from an isolated runtime. Cases are deterministic (seeded); coordinates are rounded to 4 decimals before they
are given to PyMOL, and the golden stores exactly those numbers, so LocalBench reads identical input.

Recorded per case: RMSD returned by cmd.fit, final/initial atom counts and rejection log parsed from PyMOL's
own feedback, and the mobile coordinates after PyMOL moved them (validates the transform, not only the RMSD).
"""
import hashlib
import json
import math
import os
import pathlib
import random
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, sys.argv[1])
from pymol_rt import cmd, pymol                     # noqa: E402  (real PyMOL)
from chempy import models, Atom                     # noqa: E402

sys.path.insert(0, str(ROOT / "engine"))
from localbench.native import examples_data                # noqa: E402

r4 = lambda v: round(v, 4)  # noqa: E731


AA = ["ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE", "LEU", "LYS", "MET", "PHE", "PRO",
      "SER", "THR", "TRP", "TYR", "VAL"]


def load(name, coords):
    m = models.Indexed()
    for i, c in enumerate(coords, 1):
        a = Atom(); a.name = "CA"; a.resn = AA[(i * 7) % 20]; a.resi = str(i); a.resi_number = i
        a.chain = "A"; a.symbol = "C"; a.coord = list(c); m.add_atom(a)
    cmd.delete(name); cmd.load_model(m, name)


class Capture:
    """FD-level capture: PyMOL feedback is written by C code, not via sys.stdout."""
    def __enter__(self):
        sys.stdout.flush()
        self.f = tempfile.TemporaryFile(mode="w+b")
        self.saved = os.dup(1)
        os.dup2(self.f.fileno(), 1)
        return self

    def __exit__(self, *a):
        sys.stdout.flush()
        os.dup2(self.saved, 1)
        os.close(self.saved)
        self.f.seek(0)
        self.text = self.f.read().decode("utf-8", "replace")
        self.f.close()


def pymol_fit(mob_sel, tgt_sel, cutoff, cycles):
    with Capture() as c:
        try:
            rms = cmd.fit(mob_sel, tgt_sel, cutoff=cutoff, cycles=cycles, quiet=0)
            err = None
        except Exception as e:  # noqa: BLE001
            rms, err = None, str(e)
    t = c.text
    m = re.findall(r"RMSD =\s+([\d.]+) \((\d+) to (\d+) atoms\)", t)
    rej = [{"rejected": int(a), "cycle": int(b), "rmsd_before_2dp": float(r)}
           for a, b, r in re.findall(r"(\d+) atoms rejected during cycle (\d+) \(RMSD=([\d.]+)\)", t)]
    return {"command": "fit", "effective_cutoff": float(int(cutoff)),
            "rmsd": rms, "n_final": int(m[-1][1]) if m else None, "rejections": rej,
            "kabsch_fallback_warning": "falling back on iteration" in t,
            "no_atoms_left": "no atoms left" in t, "error": err}


def pymol_align(mob_sel, tgt_sel, cutoff, cycles):
    """cmd.align passes cutoff as float to ExecutiveRMS (cmd.fit truncates it to int: ExecutiveFit(int cutoff))."""
    err = None
    with Capture() as c:
        try:
            r = cmd.align(mob_sel, tgt_sel, cutoff=cutoff, cycles=cycles, quiet=0, transform=1)
        except Exception as e:  # noqa: BLE001
            r, err = (None,) * 5, str(e) or type(e).__name__
    rej = [{"rejected": int(a), "cycle": int(b), "rmsd_before_2dp": float(x)}
           for a, b, x in re.findall(r"(\d+) atoms rejected during cycle (\d+) \(RMSD=([\d.]+)\)", c.text)]
    return {"command": "align", "effective_cutoff": float(cutoff), "rmsd": r[0], "n_final": r[1], "cycles": r[2],
            "rmsd_initial": r[3], "n_initial": r[4], "rejections": rej, "no_atoms_left": "no atoms left" in c.text,
            "error": err, "feedback_tail": c.text[-300:] if err else None}


def rot(axis, ang):
    n = math.sqrt(sum(x * x for x in axis)); x, y, z = (a / n for a in axis)
    c, s = math.cos(ang), math.sin(ang); C = 1 - c
    return [[c+x*x*C, x*y*C-z*s, x*z*C+y*s], [y*x*C+z*s, c+y*y*C, y*z*C-x*s], [z*x*C-y*s, z*y*C+x*s, c+z*z*C]]


def move(R, t, p):
    return tuple(sum(R[a][b] * p[b] for b in range(3)) + t[a] for a in range(3))


def coord_cases():
    rnd = random.Random(20261206)
    cases = []

    def add(name, P, Q, cutoff=2.0, cycles=5, tol=1e-4):
        cases.append({"name": name, "mobile": [[r4(x) for x in p] for p in P],
                      "target": [[r4(x) for x in q] for q in Q], "cutoff": cutoff, "cycles": cycles, "tol_A": tol})

    def cloud(n, span=10.0):
        return [(rnd.uniform(-span, span), rnd.uniform(-span, span), rnd.uniform(-span, span)) for _ in range(n)]

    def rigid(P, noise=0.0):
        R = rot((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)), rnd.uniform(0, math.pi))
        t = (rnd.uniform(-20, 20), rnd.uniform(-20, 20), rnd.uniform(-20, 20))
        return [tuple(x + rnd.gauss(0, noise) for x in move(R, t, p)) for p in P]

    # 1. the four research cases (same RNG as REA-Research rms_refine_blind.py)
    r42 = random.Random(42)
    P = [(r42.uniform(-10, 10), r42.uniform(-10, 10), r42.uniform(-10, 10)) for _ in range(50)]
    R = rot((0.0, 0.6, 0.8), 1.1); t = (3.0, -2.0, 5.0)
    Q = [move(R, t, p) for p in P]
    Qn = [tuple(x + r42.gauss(0, 0.3) for x in q) for q in Q]
    Qo = list(Qn)
    for i in range(5):
        Qo[i] = tuple(x + 8.0 for x in Qo[i])
    add("research: exact rigid copy", P, Q)
    add("research: gaussian noise 0.3A", P, Qn)
    add("research: noise + 5 outliers (+8A)", P, Qo)
    add("research: cycles=0", P, Qo, cycles=0)
    # 2. sizes x noise
    for n in (3, 10, 50, 200, 1000):
        for noise in (0.0, 0.1, 1.0):
            P = cloud(n)
            add(f"rigid n={n} noise={noise}", P, rigid(P, noise))
    # 3. outlier counts x cutoffs x cycles
    for k in (1, 5, 20, 40):
        P = cloud(100)
        Q = rigid(P, 0.2)
        for i in rnd.sample(range(100), k):
            Q[i] = tuple(x + rnd.uniform(4, 12) * rnd.choice((-1, 1)) for x in Q[i])
        for cutoff in (1.0, 1.5, 2.0, 3.0):
            for cycles in (1, 2, 5, 10):
                add(f"outliers k={k} cutoff={cutoff} cycles={cycles}", P, Q, cutoff, cycles)
    # 4. graded outliers -> rejections spread over several cycles
    P = cloud(120)
    Q = rigid(P, 0.15)
    for i in range(30):
        Q[i] = tuple(x + 0.25 * (i + 1) for x in Q[i])
    for cutoff in (1.2, 1.5, 2.0):
        add(f"graded outliers cutoff={cutoff} cycles=20", P, Q, cutoff, 20)
    # 5. degenerate geometry
    line = [(1.5 * i, 0.0, 0.0) for i in range(20)]
    plane = [(rnd.uniform(-8, 8), rnd.uniform(-8, 8), 0.0) for _ in range(30)]
    for name, S in (("collinear 20", line), ("planar 30", plane), ("triangle", [(0, 0, 0), (3, 0, 0), (0, 4, 0)]),
                    ("two points", [(0, 0, 0), (5, 0, 0)]), ("single point", [(1.0, 2.0, 3.0)])):
        for rname, RR in (("rot 1.1", rot((0, 0.6, 0.8), 1.1)), ("rot pi", rot((1, 0, 0), math.pi))):
            Q = [tuple(x + rnd.gauss(0, 0.05) for x in move(RR, (3.0, -2.0, 5.0), p)) for p in S]
            add(f"degenerate {name} {rname}", S, Q, cycles=0)
            add(f"degenerate {name} {rname} cycles=5", S, Q, cycles=5)
    # 6. numerically awkward: far from origin, tiny structure, exact copy (rmsd 0 stops refinement)
    P = cloud(60)
    add("far from origin (+1000A)", P, [tuple(x + 1000.0 for x in q) for q in rigid(P, 0.3)], tol=5e-3)
    P = cloud(40, span=0.05)
    add("tiny structure (0.1A span)", P, rigid(P, 0.001))
    P = cloud(30)
    add("identical coordinates", P, P)
    add("cutoff 0 (no refinement)", P, rigid(P, 0.5), cutoff=0.0)
    # 7. aggressive cutoff: PyMOL ends with no atoms left
    P = cloud(25)
    add("cutoff 0.01 (all rejected)", P, rigid(P, 0.5), cutoff=0.01, cycles=5)
    return cases


def main():
    out = {"generator": "validation/native/make_golden_superpose.py", "oracle": "PyMOL open-source 3.1.0",
           "oracle_binary_sha256": hashlib.sha256(pathlib.Path(pymol._cmd.__file__).read_bytes()).hexdigest(),
           "settings": {"fit_kabsch": cmd.get("fit_kabsch"), "fit_iterations": cmd.get("fit_iterations")},
           "coordinate_cases": [], "structure_cases": []}
    for c in coord_cases():
        load("mob", c["mobile"]); load("tgt", c["target"])
        res = pymol_fit("mob", "tgt", c["cutoff"], c["cycles"])
        ok = res["rmsd"] is not None and not res["no_atoms_left"]
        res["mobile_after"] = [[r4(x) for x in p] for p in cmd.get_coords("mob").tolist()] if ok else None
        c["pymol"] = res
        if c["cutoff"] != int(c["cutoff"]) and len(c["mobile"]) >= 3:
            # non-integer cutoff: also run cmd.align, which keeps the float cutoff
            load("mob", c["mobile"]); load("tgt", c["target"])
            a = pymol_align("mob", "tgt", c["cutoff"], c["cycles"])
            a["mobile_after"] = [[r4(x) for x in p] for p in cmd.get_coords("mob").tolist()] if a["rmsd"] is not None else None
            c["pymol_align"] = a
        out["coordinate_cases"].append(c)
    # structure files: pairing by chain / residue number / atom name through PDB text
    ex = examples_data.structure_examples()
    for name, (mob_key, tgt_key, sel, kw) in {
            "helix CA": ("helix_a", "helix_b", "name CA", {"atoms": "CA"}),
            "helix backbone": ("helix_a", "helix_b", "name N+CA+C+O", {"atoms": "backbone"}),
            "helix CA cutoff 1.5 cycles 10": ("helix_a", "helix_b", "name CA", {"atoms": "CA", "cutoff": 1.5, "cycles": 10}),
            "two-chain CA, chain B onto chain A": ("dimer", "dimer", None, {"atoms": "CA", "mobile_chain": "B",
                                                                            "target_chain": "A"}),
    }.items():
        cmd.delete("all")
        cmd.read_pdbstr(ex[mob_key], "mob")
        cmd.read_pdbstr(ex[tgt_key], "tgt")
        if sel is None:      # chain B onto chain A of the same file: PyMOL pairs by identifiers, so use pair_fit
            msel, tsel = "mob and chain B and name CA", "tgt and chain A and name CA"
            with Capture() as c:
                rms = cmd.pair_fit(msel, tsel, quiet=0)
            res = {"rmsd": rms, "n_final": cmd.count_atoms(msel), "rejections": [], "error": None,
                   "note": "pair_fit (atom order) because chain identifiers differ"}
            kw["match"] = "order"
        else:
            res = pymol_fit(f"mob and {sel}", f"tgt and {sel}", kw.get("cutoff", 2.0), kw.get("cycles", 5))
        out["structure_cases"].append({"name": name, "mobile": mob_key, "target": tgt_key, "params": kw,
                                       "pymol": res, "tol_A": 1e-4})
    dst = ROOT / "references" / "golden" / "native" / "superpose_pymol.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(dst, len(out["coordinate_cases"]), "coordinate cases,", len(out["structure_cases"]), "structure cases")


if __name__ == "__main__":
    main()
