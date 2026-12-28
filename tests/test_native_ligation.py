"""native.ligation: compatible-end rules, product enumeration and the side reactions.

Two independent engines are used as oracles, only here in the tests: Bio.Restriction (Biopython 1.85) for the
ends the digest leaves, and pydna 5.5.7 ``restriction_ligation_assembly`` for the circular products. The tool
itself imports nothing but the standard library.

The product comparison is rotation- and strand-free: a circular molecule has no first base, and either strand
may be written as the top strand, so two product sequences are the same molecule when one is a rotation of the
other or of its reverse complement.
"""
import json
import sys

import pytest

from localbench import crosscheck

from localbench.native import examples_data as ex
from localbench.native import ligation as lg
from localbench.native import restriction as rx
from localbench.native.base import ToolError

ENZ = ["EcoRI", "HindIII"]


# --- helpers -------------------------------------------------------------------------------------------------
def clean(n: int, seed: int) -> str:
    """DNA with no recognition site of any enzyme in the table, so a test builds exactly the sites it wants."""
    return ex._clean_body(n, seed)


def same_circle(a: str, b: str) -> bool:
    if len(a) != len(b) or not a:
        return False
    return a in (b + b) or rx.revcomp(a) in (b + b)


def pydna_products(vector: str, insert: str, enzymes=ENZ, circular=True, allow_blunt=False) -> list[str]:
    pytest.importorskip("pydna")
    from Bio.Restriction import RestrictionBatch
    from pydna.assembly2 import restriction_ligation_assembly
    from pydna.dseqrecord import Dseqrecord
    frags = [Dseqrecord(vector, circular=circular), Dseqrecord(insert, circular=False)]
    asm = restriction_ligation_assembly(frags, RestrictionBatch(enzymes), allow_blunt=allow_blunt,
                                        circular_only=True)
    return [str(a.seq) for a in asm]


def end(enzyme: str, span: str, overhang: int) -> dict:
    kind = "blunt" if overhang == 0 else ("5' overhang" if overhang > 0 else "3' overhang")
    return {"enzyme": enzyme, "overhang": overhang, "overhang_seq": span, "end": kind}


# --- the compatible-end rule ---------------------------------------------------------------------------------
def test_identical_sticky_ends_anneal():
    fit = lg.compatible(end("EcoRI", "AATT", 4), end("EcoRI", "AATT", 4))
    assert fit["ok"] and "AATT" in fit["reason"]


@pytest.mark.parametrize("a,b,span", [("EcoRI", "MfeI", "AATT"), ("BamHI", "BglII", "GATC"),
                                      ("SalI", "XhoI", "TCGA"), ("NheI", "XbaI", "CTAG")])
def test_different_enzymes_with_the_same_overhang_are_compatible(a, b, span):
    """The classic compatible-end pairs: ligating them destroys both sites, which the planner reports elsewhere."""
    assert lg.compatible(end(a, span, 4), end(b, span, 4))["ok"]


def test_overhangs_that_do_not_anneal_are_refused():
    fit = lg.compatible(end("EcoRI", "AATT", 4), end("BamHI", "GATC", 4))
    assert not fit["ok"] and "AATT" in fit["reason"] and "GATC" in fit["reason"]


def test_a_five_prime_overhang_never_pairs_with_a_three_prime_overhang():
    """Same four bases, opposite protruding strand: chemically they cannot anneal."""
    fit = lg.compatible(end("EcoRI", "AATT", 4), end("fake", "AATT", -4))
    assert not fit["ok"] and "different end type" in fit["reason"]


def test_an_uncut_molecule_end_cannot_be_ligated():
    fit = lg.compatible(end("EcoRI", "AATT", 4), lg._end(None))
    assert not fit["ok"] and "uncut" in fit["reason"]


def test_blunt_ligation_follows_the_switch():
    off = lg.compatible(end("SmaI", "", 0), end("EcoRV", "", 0), allow_blunt=False)
    on = lg.compatible(end("SmaI", "", 0), end("EcoRV", "", 0), allow_blunt=True)
    assert not off["ok"] and "switched off" in off["reason"]
    assert on["ok"] and "non-directional" in on["reason"]


# --- flipping a fragment -------------------------------------------------------------------------------------
def fragment(seq: str, enzymes=ENZ, circular=False, index: int = 0) -> dict:
    return lg.fragment_records("insert", seq, enzymes, circular)[0][index]


def test_flip_is_its_own_inverse():
    f = fragment(ex.insert_sequence(), index=1)
    back = lg.flip(lg.flip(f))
    assert back["sequence"] == f["sequence"] and back["orientation"] == f["orientation"]
    assert back["left"] == f["left"] and back["right"] == f["right"]


def test_flip_moves_the_overhang_to_the_other_side_not_just_reverse_complements():
    """The top-strand interval carries a 5' overhang at its left end only; reading the other strand moves it.

    A plain reverse complement would leave the overhang at the wrong end and build a product whose junctions do
    not regenerate the site - the bug this test pins down.
    """
    f = fragment(ex.insert_sequence(), index=1)              # EcoRI ... HindIII, 690 bp
    assert f["sequence"].startswith("AATT") and f["left"]["enzyme"] == "EcoRI"
    flipped = lg.flip(f)
    assert flipped["sequence"].startswith("AGCT")            # the old HindIII end leads now
    assert flipped["sequence"] != rx.revcomp(f["sequence"])
    assert flipped["left"]["enzyme"] == "HindIII" and flipped["right"]["enzyme"] == "EcoRI"
    assert flipped["length"] == f["length"] == len(flipped["sequence"])


def test_flip_handles_a_three_prime_overhang():
    """PstI leaves a 3' overhang, which the convention keeps at the right end of the interval instead."""
    seq = clean(200, 31) + "CTGCAG" + clean(200, 32) + "CTGCAG" + clean(200, 33)
    f = fragment(seq, enzymes=["PstI"], index=1)
    assert f["left"]["overhang"] == -4 and f["sequence"].endswith("CTGCA")
    flipped = lg.flip(f)
    assert flipped["sequence"].endswith("CTGCA") and flipped["length"] == f["length"]
    assert lg.compatible(flipped["right"], f["left"])["ok"]


# --- the synthetic cloning example ---------------------------------------------------------------------------
def test_the_example_vector_and_insert_carry_exactly_the_two_intended_sites():
    vector, insert = ex.cloning_vector_sequence(), ex.insert_sequence()
    assert len(vector) == ex.VECTOR_LENGTH and len(insert) == ex.INSERT_LENGTH
    for name in ex.CLEAN_ENZYMES:
        want = 1 if name in ("EcoRI", "HindIII") else 0
        assert len(rx.find_sites(vector, name, True)) == want, f"vector: {name}"
        assert len(rx.find_sites(insert, name, False)) == want, f"insert: {name}"
    assert rx.find_sites(vector, "EcoRI", True)[0]["start"] == ex.VECTOR_MCS
    assert [h["start"] for h in rx.find_sites(insert, "EcoRI", False)] == [ex.INSERT_SITES[0][0]]


def test_the_example_plans_the_expected_directional_product():
    res = lg.plan(ex.cloning_vector_sequence(), ex.insert_sequence(), ENZ, True, False)
    assert res["n_products"] == 2 and res["recommended"] == "P1"
    best = res["products"][0]
    assert (best["length"], best["backbone_bp"], best["insert_bp"]) == (3024, 2334, 690)
    assert best["directional"] and best["orientation"] == "+" and not best["blunt"]
    j1, j2 = best["junctions"]
    assert (j1["overhang_seq"], j2["overhang_seq"]) == ("AATT", "AGCT")
    assert j1["regenerates"] == ["EcoRI"] and j2["regenerates"] == ["HindIII"]
    assert len(best["sequence"]) == best["length"]


def test_every_junction_window_contains_the_rebuilt_site():
    """Both products, both orientations: the window either side of a junction must read the whole site again."""
    res = lg.plan(ex.cloning_vector_sequence(), ex.insert_sequence(), ENZ, True, False)
    for p in res["products"]:
        for j in p["junctions"]:
            site = rx.ENZYMES[j["regenerates"][0]]["site"]
            assert site in j["window"].replace("|", ""), (p["id"], j["window"])


def test_products_match_pydna_on_the_example():
    vector, insert = ex.cloning_vector_sequence(), ex.insert_sequence()
    mine = [p["sequence"] for p in lg.plan(vector, insert, ENZ, True, False)["products"]]
    theirs = pydna_products(vector, insert)
    assert sorted(len(s) for s in mine) == sorted(len(s) for s in theirs)
    for s in mine:
        assert any(same_circle(s, t) for t in theirs), f"{len(s)} bp product not found by pydna"


def test_a_mixed_five_and_three_prime_digest_matches_pydna():
    """EcoRI (5') plus PstI (3') on both molecules exercises the other branch of the flip convention."""
    vector = clean(600, 41) + "GAATTC" + clean(40, 42) + "CTGCAG" + clean(600, 43)
    insert = clean(30, 44) + "GAATTC" + clean(300, 45) + "CTGCAG" + clean(30, 46)
    enzymes = ["EcoRI", "PstI"]
    mine = [p["sequence"] for p in lg.plan(vector, insert, enzymes, True, False)["products"]]
    theirs = pydna_products(vector, insert, enzymes)
    assert mine and len(mine) == len(theirs)
    for s in mine:
        assert any(same_circle(s, t) for t in theirs), f"{len(s)} bp product not found by pydna"


def test_fragment_ends_agree_with_bio_restriction():
    """The ends the planner ligates come from the same cuts Biopython reports."""
    from Bio.Restriction import RestrictionBatch
    from Bio.Seq import Seq
    vector = ex.cloning_vector_sequence()
    frags, summary = lg.fragment_records("vector", vector, ENZ, True)
    theirs = sorted(c for name in ENZ for c in RestrictionBatch([name]).get(name).search(Seq(vector), linear=False))
    assert sorted(summary["cuts"]) == theirs
    assert sum(f["length"] for f in frags) == len(vector)
    assert [f["length"] for f in sorted(frags, key=lambda f: -f["length"])] == [2334, 66]
    ends = {(f["left"]["enzyme"], f["right"]["enzyme"]) for f in frags}
    assert ends == {("EcoRI", "HindIII"), ("HindIII", "EcoRI")}


# --- side reactions ------------------------------------------------------------------------------------------
def test_single_enzyme_cloning_is_not_directional():
    vector = clean(500, 51) + "GAATTC" + clean(40, 52) + "GAATTC" + clean(500, 53)
    insert = clean(20, 54) + "GAATTC" + clean(300, 55) + "GAATTC" + clean(20, 56)
    res = lg.plan(vector, insert, ["EcoRI"], True, False)
    assert res["n_products"] >= 2
    assert any(not p["directional"] for p in res["products"])
    kinds = {r["kind"] for r in res["risks"]}
    assert "non-directional" in kinds and "insert self-circle / tandem" in kinds
    risk = next(r for r in res["risks"] if r["kind"] == "non-directional")
    assert "screened for orientation" in risk["detail"]


def test_vector_religation_is_reported_and_phosphatase_suppresses_it():
    vector = clean(500, 61) + "GAATTC" + clean(40, 62) + "GAATTC" + clean(500, 63)
    insert = clean(20, 64) + "GAATTC" + clean(300, 65) + "GAATTC" + clean(20, 66)
    on = lg.plan(vector, insert, ["EcoRI"], True, False, dephosphorylated=False)
    off = lg.plan(vector, insert, ["EcoRI"], True, False, dephosphorylated=True)
    r_on = next(r for r in on["risks"] if r["kind"] == "vector religation")
    r_off = next(r for r in off["risks"] if r["kind"] == "vector religation")
    assert r_on["active"] and r_on["suppressed_by"] is None
    assert not r_off["active"] and "phosphatase" in r_off["suppressed_by"]
    assert all(r["possible"] for r in on["religation"])


def test_the_excised_vector_fragment_is_reported_as_a_competing_reaction():
    res = lg.plan(ex.cloning_vector_sequence(), ex.insert_sequence(), ENZ, True, False)
    reassembly = [r for r in res["risks"] if r["kind"] == "vector reassembly"]
    assert reassembly and all("gel-purify" in r["detail"] for r in reassembly)
    assert res["reassembly"]["V2"] and res["reassembly"]["V2"][0]["fragment"] == "V1"


def test_a_double_digest_with_two_different_overhangs_has_no_religation_risk():
    res = lg.plan(ex.cloning_vector_sequence(), ex.insert_sequence(), ENZ, True, False)
    assert not any(r["possible"] for r in res["religation"])


# --- blunt ends ----------------------------------------------------------------------------------------------
def test_blunt_cloning_is_off_by_default_and_explained():
    vector = clean(500, 71) + "GATATC" + clean(500, 72)
    insert = clean(20, 73) + "CCCGGG" + clean(300, 74) + "CCCGGG" + clean(20, 75)
    enzymes = ["EcoRV", "SmaI"]
    off = lg.TOOL.run({"enzymes": ",".join(enzymes)}, {"vector": vector, "insert": insert})
    assert off["n_products"] == 0
    assert any("blunt ligation is switched off" in w for w in off["warnings"])
    on = lg.TOOL.run({"enzymes": ",".join(enzymes), "allow_blunt": True}, {"vector": vector, "insert": insert})
    assert on["n_products"] >= 1 and all(p["blunt"] for p in on["products"])
    assert any("non-directional" in w for w in on["warnings"])


def test_blunt_products_match_pydna():
    vector = clean(500, 71) + "GATATC" + clean(500, 72)
    insert = clean(20, 73) + "CCCGGG" + clean(300, 74) + "CCCGGG" + clean(20, 75)
    enzymes = ["EcoRV", "SmaI"]
    mine = [p["sequence"] for p in lg.plan(vector, insert, enzymes, True, False, allow_blunt=True)["products"]]
    theirs = pydna_products(vector, insert, enzymes, allow_blunt=True)
    assert mine
    for s in mine:
        assert any(same_circle(s, t) for t in theirs), f"{len(s)} bp blunt product not found by pydna"


# --- no product ----------------------------------------------------------------------------------------------
def test_an_uncut_insert_is_explained_not_silently_empty():
    vector = ex.cloning_vector_sequence()
    insert = clean(400, 81)
    res = lg.TOOL.run({"enzymes": "EcoRI,HindIII"}, {"vector": vector, "insert": insert})
    assert res["n_products"] == 0
    assert any("insert is not cut by any of the selected enzymes" in w for w in res["warnings"])


def test_incompatible_overhangs_are_explained():
    vector = clean(500, 91) + "GAATTC" + clean(40, 92) + "GAATTC" + clean(500, 93)
    insert = clean(20, 94) + "GGATCC" + clean(300, 95) + "GGATCC" + clean(20, 96)
    res = lg.TOOL.run({"enzymes": "EcoRI,BamHI"}, {"vector": vector, "insert": insert})
    assert res["n_products"] == 0
    explanation = " ".join(res["warnings"])
    assert "no pair of ends anneals" in explanation and "AATT" in explanation and "GATC" in explanation


# --- the pydna cross-check itself ----------------------------------------------------------------------------
def example_job() -> tuple[dict, dict, dict]:
    params = {"enzymes": "EcoRI,HindIII"}
    inputs = {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()}
    prepared, _ = lg.TOOL.prepare(params, inputs)
    return params, prepared, lg.TOOL.run(params, inputs)


def test_the_crosscheck_confirms_every_planned_product():
    pytest.importorskip("pydna")
    params, prepared, res = example_job()
    checks = crosscheck.ligation(res, params, prepared)
    assert [c["subject"] for c in checks] == ["P1 (3024 bp, insert +)", "P2 (756 bp, insert -)"]
    assert all(c["executed"] and c["agree"] for c in checks)
    assert all(c["pydna_products"] == 2 and c["note"] is None for c in checks)


def test_a_single_wrong_base_in_a_product_is_caught():
    """The check must be able to fail: this is the test that catches a bad fragment flip."""
    pytest.importorskip("pydna")
    params, prepared, res = example_job()
    seq = res["products"][0]["sequence"]
    res["products"][0]["sequence"] = seq[:-1] + ("A" if seq[-1] != "A" else "C")    # same length, wrong molecule
    checks = crosscheck.ligation(res, params, prepared)
    assert checks[0]["agree"] is False and checks[1]["agree"] is True


def test_the_crosscheck_is_vacuous_when_nothing_can_be_assembled():
    pytest.importorskip("pydna")
    params = {"enzymes": "EcoRI,HindIII"}
    inputs = {"vector": ex.cloning_vector_fasta(), "insert": clean(400, 111)}
    prepared, _ = lg.TOOL.prepare(params, inputs)
    checks = crosscheck.ligation(lg.TOOL.run(params, inputs), params, prepared)
    assert len(checks) == 1 and checks[0]["agree"] is True and "vacuous" in checks[0]["note"]


def test_without_pydna_the_check_reports_itself_as_not_run(monkeypatch):
    """On a machine without pydna the evidence must say 'reference-only', never silently claim agreement."""
    params, prepared, res = example_job()
    monkeypatch.setitem(sys.modules, "pydna", None)
    checks = crosscheck.ligation(res, params, prepared)
    assert len(checks) == 1 and checks[0]["executed"] is False and checks[0]["agree"] is None
    assert "pydna" in checks[0]["reason"]


# --- the tool envelope ---------------------------------------------------------------------------------------
def test_prepare_echoes_both_molecules_and_warns_on_odd_switches():
    inputs, warnings = lg.TOOL.prepare({"enzymes": "EcoRI,HindIII", "vector_circular": False,
                                        "insert_circular": True},
                                       {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()})
    assert inputs["vector"].startswith(f">{ex.VECTOR_NAME}") and inputs["insert"].startswith(f">{ex.INSERT_NAME}")
    assert any("check the two switches" in w for w in warnings)


@pytest.mark.parametrize("missing", ["vector", "insert"])
def test_a_missing_molecule_is_an_invalid_input(missing):
    inputs = {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()}
    inputs[missing] = "   "
    with pytest.raises(ToolError) as err:
        lg.TOOL.run({"enzymes": "EcoRI"}, inputs)
    assert err.value.code == "invalid_input" and err.value.field == missing


def test_an_unknown_enzyme_names_the_field():
    with pytest.raises(ToolError) as err:
        lg.TOOL.run({"enzymes": "EcoRI,SnapGeneI"},
                    {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()})
    assert err.value.code in ("invalid_parameter", "invalid_input") and "SnapGeneI" in err.value.message


def test_too_many_fragments_is_a_resource_error():
    seq = ("GAATTC" + clean(4, 101)) * 250
    with pytest.raises(ToolError) as err:
        lg.plan(seq, ex.insert_sequence(), ["EcoRI"], True, False)
    assert err.value.code == "resource" and "fragments" in err.value.message


def test_products_fasta_is_written_for_every_product_with_a_sequence():
    params = {"enzymes": "EcoRI,HindIII"}
    inputs = {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()}
    res = lg.TOOL.run(params, inputs)
    files = lg.TOOL.files(params, inputs, res)
    text = files["products.fasta"]
    headers = [ln for ln in text.splitlines() if ln.startswith(">")]
    assert len(headers) == res["n_products"]
    assert "3024 bp circular insert_+ (directional)" in headers[0]
    body = "".join(ln for ln in text.splitlines() if not ln.startswith(">") and ln)
    assert len(body) == sum(p["length"] for p in res["products"])


def test_table_and_evidence_describe_the_recommended_product():
    res = lg.TOOL.run({"enzymes": "EcoRI,HindIII"},
                      {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()})
    head, rows = lg.TOOL.table(res)
    assert len(head) == len(rows[0]) and len(rows) == res["n_products"]
    assert rows[0][:3] == ["P1", 3024, "V2"] and rows[0][7] == "yes"
    values = {e["name"]: e["value"] for e in lg.TOOL.evidence_results(res)}
    assert values == {"products": 2, "product_length": 3024, "insert_orientation": "+",
                      "junction_overhangs": "AATT,AGCT"}


def test_the_envelope_is_json_serialisable_and_names_its_oracles():
    params = {"enzymes": "EcoRI,HindIII"}
    res = lg.TOOL.run(params, {"vector": ex.cloning_vector_fasta(), "insert": ex.insert_fasta()})
    env = lg.TOOL.envelope(params, res, res["warnings"])
    json.dumps(env)
    assert env["tool"] == "native.ligation" and env["result"]["n_products"] == 2
    assert "pydna" in lg.TOOL.validation["oracle"] and "Bio.Restriction" in lg.TOOL.validation["oracle"]
    assert lg.TOOL.validation["test"] == "tests/test_native_ligation.py"


# --- PR #6 audit: neoschizomers / overlapping cuts (Important #2) & ambiguous NNNN overhangs (Important #3) ---
@pytest.mark.parametrize("pair", [["AatII", "ZraI", "EcoRI"], ["SmaI", "XmaI", "EcoRI"]])
def test_neoschizomer_pairs_never_produce_zero_bp_flip_or_impossible_2bp_product(pair):
    site = "GACGTC" if "AatII" in pair else "CCCGGG"
    vector = clean(200, 11) + site + clean(200, 12) + "GAATTC" + clean(200, 13)
    insert = clean(150, 14) + site + clean(150, 15) + "GAATTC" + clean(150, 16)
    res = lg.plan(vector, insert, pair, vector_circular=True, insert_circular=False, allow_blunt=True)
    for p in res["products"]:
        assert p["length"] > 20, p
        assert p["insert_bp"] > 0 and p["backbone_bp"] > 0, p
    assert any("overlapping cuts" in w for w in res["warnings"])


def test_flip_raises_explicit_error_on_overlapping_cut_fragment():
    bad = {"id": "V1", "sequence": "GT", "length": 2, "orientation": "+",
           "left": {"enzyme": "ZraI", "overhang": 0, "overhang_seq": "", "end": "blunt"},
           "right": {"enzyme": "AatII", "overhang": -4, "overhang_seq": "ACGT", "end": "3' overhang"}}
    assert lg.has_overlapping_cuts(bad) is True
    with pytest.raises(ValueError, match="overlapping cuts"):
        lg.flip(bad)


def test_ambiguous_iupac_overhangs_like_nnnn_are_not_treated_as_compatible():
    up = {"enzyme": "BsaI", "overhang": 4, "overhang_seq": "NNNN", "end": "5' overhang"}
    down = {"enzyme": "BsaI", "overhang": 4, "overhang_seq": "NNNN", "end": "5' overhang"}
    fit = lg.compatible(up, down, allow_blunt=False)
    assert fit["ok"] is False
    assert "ambiguous" in fit["reason"]

    vector = clean(150, 21) + "GGTCTCANNNN" + clean(150, 22) + "GAATTC" + clean(150, 23)
    insert = clean(100, 24) + "GGTCTCANNNN" + clean(100, 25) + "GAATTC" + clean(100, 26)
    res = lg.plan(vector, insert, ["BsaI", "EcoRI"], vector_circular=True, insert_circular=False)
    assert res["n_products"] == 0
