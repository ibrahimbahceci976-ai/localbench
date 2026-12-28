"""native.superpose against PyMOL 3.1.0 (executed oracle, references/golden/native/superpose_pymol.json)
plus analytic properties that need no oracle."""
import json
import math
import random

import pytest

from localbench.fsutil import ROOT
from localbench.native import examples_data, superpose as sp
from localbench.native.base import ToolError
from localbench.native.linalg import jacobi_eigh

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "superpose_pymol.json").read_text(encoding="utf-8"))
CASES = GOLDEN["coordinate_cases"]


def test_golden_comes_from_pymol_with_default_iterative_fit():
    assert GOLDEN["oracle"] == "PyMOL open-source 3.1.0"
    assert len(GOLDEN["oracle_binary_sha256"]) == 64
    assert GOLDEN["settings"]["fit_kabsch"] == "0"
    assert len(CASES) >= 100


ALIGN = [c for c in CASES if "pymol_align" in c]


def _check(case, py, cutoff):
    P, Q = case["mobile"], case["target"]
    if py["no_atoms_left"] or py["rmsd"] is None:
        with pytest.raises(ToolError) as e:
            sp.superpose(P, Q, cutoff, case["cycles"])
        assert e.value.code == "numerical"
        return
    r = sp.superpose(P, Q, cutoff, case["cycles"])
    tol = case["tol_A"]
    assert r["rmsd"] == pytest.approx(py["rmsd"], abs=tol)
    assert r["n_final"] == py["n_final"]
    got = [(x["rejected"], x["cycle"], round(x["rmsd_before"], 2)) for x in r["rejections"]]
    want = [(x["rejected"], x["cycle"], x["rmsd_before_2dp"]) for x in py["rejections"]]
    assert [g[:2] for g in got] == [w[:2] for w in want]
    for g, w in zip(got, want):
        assert g[2] == pytest.approx(w[2], abs=0.0051)
    # the transform itself: our moved mobile vs PyMOL's moved mobile, every atom
    if r["shape_mobile"]["class"] in ("point", "collinear"):
        return             # rotation about the degenerate axis is arbitrary: only the RMSD is defined
    moved = [sp.apply(r["rotation"], r["translation"], p) for p in P]
    assert max(math.dist(a, b) for a, b in zip(moved, py["mobile_after"])) <= 10 * tol


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_matches_pymol_fit(case):
    # PyMOL 3.1.0 cmd.fit truncates the cutoff to an integer (ExecutiveFit(..., int cutoff, ...)); LocalBench keeps the
    # float like cmd.align, so the fit oracle is compared at PyMOL's effective cutoff.
    _check(case, case["pymol"], case["pymol"]["effective_cutoff"])


@pytest.mark.parametrize("case", ALIGN, ids=[c["name"] for c in ALIGN])
def test_matches_pymol_align_with_fractional_cutoff(case):
    a = case["pymol_align"]
    assert a["effective_cutoff"] == case["cutoff"] != int(case["cutoff"])
    if a["rmsd"] is not None:
        assert a["n_initial"] == len(case["mobile"])       # the sequence alignment paired every atom
    _check(case, a, case["cutoff"])


@pytest.mark.parametrize("case", GOLDEN["structure_cases"], ids=[c["name"] for c in GOLDEN["structure_cases"]])
def test_structure_files_match_pymol(case):
    ex = examples_data.structure_examples()
    params = dict(case["params"])
    if "effective_cutoff" in case["pymol"]:
        params["cutoff"] = case["pymol"]["effective_cutoff"]
    r = sp.superpose_structures(ex[case["mobile"]], ex[case["target"]], **params)
    assert r["rmsd"] == pytest.approx(case["pymol"]["rmsd"], abs=case["tol_A"])
    assert r["n_atoms"] == case["pymol"]["n_final"]


# ---------------------------------------------------------------- analytic properties (no oracle needed)
def _cloud(rnd, n):
    return [tuple(rnd.uniform(-10, 10) for _ in range(3)) for _ in range(n)]


def test_rotation_is_proper_and_orthonormal_even_for_reflections():
    rnd = random.Random(1)
    P = _cloud(rnd, 40)
    Q = [(-x, y, z) for x, y, z in P]                  # mirror image: no proper rotation superposes it
    R = sp.fit(P, Q)["rotation"]
    det = (R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1]) - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
           + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0]))
    assert det == pytest.approx(1.0, abs=1e-12)
    for a in range(3):
        for b in range(3):
            assert sum(R[a][k] * R[b][k] for k in range(3)) == pytest.approx(float(a == b), abs=1e-12)


def test_exact_recovery_and_symmetry():
    rnd = random.Random(2)
    P = _cloud(rnd, 25)
    Q = [tuple(x + rnd.gauss(0, 0.4) for x in p) for p in P]
    assert sp.fit(P, Q)["rmsd"] == pytest.approx(sp.fit(Q, P)["rmsd"], abs=1e-12)
    assert sp.fit(P, P)["rmsd"] == pytest.approx(0.0, abs=1e-12)
    assert sp.fit(P, Q)["rmsd"] <= sp.rmsd_no_fit(P, Q) + 1e-12


def test_rmsd_is_minimal_against_perturbed_rotations():
    rnd = random.Random(3)
    P = _cloud(rnd, 30)
    Q = [tuple(x + rnd.gauss(0, 0.5) for x in p) for p in P]
    f = sp.fit(P, Q)
    for _ in range(20):
        eps = [rnd.gauss(0, 1e-3) for _ in range(3)]
        dR = [[1, -eps[2], eps[1]], [eps[2], 1, -eps[0]], [-eps[1], eps[0], 1]]
        R = [[sum(dR[a][k] * f["rotation"][k][b] for k in range(3)) for b in range(3)] for a in range(3)]
        moved = [sp.apply(R, f["translation"], p) for p in P]
        assert math.sqrt(sum(math.dist(a, b) ** 2 for a, b in zip(moved, Q)) / len(P)) >= f["rmsd"] - 1e-9


def test_shape_classification():
    assert sp.shape([(1, 2, 3)])["class"] == "point"
    assert sp.shape([(i, 0, 0) for i in range(5)])["class"] == "collinear"
    assert sp.shape([(i, j, 0) for i in range(3) for j in range(3)])["class"] == "planar"
    assert sp.shape(_cloud(random.Random(4), 10))["class"] == "general"


def test_errors_are_typed():
    with pytest.raises(ToolError) as e:
        sp.superpose([], [])
    assert e.value.code == "invalid_input"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, 0)], [(0, 0, 0), (1, 1, 1)])
    assert e.value.code == "invalid_input"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, float("nan"))], [(0, 0, 0)])
    assert e.value.code == "numerical"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, 0)], [(0, 0, 0)], cutoff=-1)
    assert e.value.field == "cutoff"


def test_jacobi_matches_known_spectrum():
    vals, vecs = jacobi_eigh([[2, 1, 0], [1, 2, 0], [0, 0, 5]])
    assert vals == pytest.approx([5, 3, 1], abs=1e-13)
    with pytest.raises(ValueError):
        jacobi_eigh([[float("inf")]])


# ---------------------------------------------------------------- structure handling
def test_pdb_mmcif_equivalence_and_selection():
    ex = examples_data.structure_examples()
    atoms = sp.parse_atoms(ex["helix_a"])
    assert len(atoms) == 120 and {a["name"] for a in atoms} == {"N", "CA", "C", "O"}
    # minimal mmCIF with the same CA coordinates
    ca = [a for a in atoms if a["name"] == "CA"]
    rows = "\n".join(f"ATOM {i} C CA {a['resn']} A {a['resseq']} {x:.3f} {y:.3f} {z:.3f} 1"
                     for i, a in enumerate(ca, 1) for x, y, z in [a["xyz"]])
    cif = ("data_x\nloop_\n_atom_site.group_PDB\n_atom_site.id\n_atom_site.type_symbol\n_atom_site.label_atom_id\n"
           "_atom_site.label_comp_id\n_atom_site.auth_asym_id\n_atom_site.auth_seq_id\n_atom_site.Cartn_x\n"
           "_atom_site.Cartn_y\n_atom_site.Cartn_z\n_atom_site.pdbx_PDB_model_num\n" + rows + "\n")
    r_pdb = sp.superpose_structures(ex["helix_b"], ex["helix_a"])
    r_cif = sp.superpose_structures(ex["helix_b"], cif)
    assert r_cif["rmsd"] == pytest.approx(r_pdb["rmsd"], abs=1e-9)


def test_altloc_and_hetatm_and_mutation_handling():
    base = examples_data.structure_examples()["helix_a"].splitlines()
    ca = next(l for l in base if " CA " in l)
    alt = ca[:16] + "B" + ca[17:30] + f"{99.0:8.3f}" + ca[38:]       # second location, far away
    het = "HETATM 9999 CA    CA A 900       0.000   0.000   0.000  1.00 20.00          CA"
    text = "\n".join(base[:3] + [ca[:16] + "A" + ca[17:], alt] + base[3:] + [het])
    atoms, warn = sp.select(sp.parse_atoms(text), "CA")
    assert len(atoms) == 30 and any("alternate" in w for w in warn)   # calcium ion and altloc B excluded
    mut = "\n".join(l.replace("LEU A   4", "ALA A   4") for l in base)
    r = sp.superpose_structures(mut, "\n".join(base))
    assert r["rmsd"] == pytest.approx(0, abs=1e-9)
    assert any("different names" in w for w in r["warnings"])


def test_superposed_pdb_output_reproduces_rmsd():
    ex = examples_data.structure_examples()
    tool = sp.TOOL
    params = {"atoms": "CA", "cutoff": 2.0, "cycles": 0, "match": "residue_number", "mobile_chain": "",
              "target_chain": "", "include_hetatm": False}
    inputs, _ = tool.prepare(params, {"mobile": ex["helix_b"], "target": ex["helix_a"]})
    res = tool.run(params, inputs)
    moved = tool.files(params, inputs, res)["mobile_superposed.pdb"]
    again = sp.superpose_structures(moved, ex["helix_a"], cycles=0)
    assert again["rmsd_no_fit"] == pytest.approx(res["rmsd"], abs=2e-3)    # PDB keeps 3 decimals


def test_bad_structure_inputs():
    tool = sp.TOOL
    with pytest.raises(ToolError) as e:
        tool.prepare({}, {"mobile": "", "target": "x"})
    assert e.value.field == "mobile"
    with pytest.raises(ToolError):
        tool.prepare({}, {"mobile": "HELLO\n", "target": "HELLO\n"})
    bad = "ATOM      1  CA  ALA A   1      xx.xxx   0.000   0.000  1.00 20.00           C\n"
    with pytest.raises(ToolError) as e:
        sp.parse_atoms(bad)
    assert "line 1" in e.value.message
