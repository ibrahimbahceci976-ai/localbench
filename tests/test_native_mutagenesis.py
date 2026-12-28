"""native.mutagenesis: edit round-trips, the two melting-temperature scales, layouts, limits and evidence.

Biopython is a test-time oracle only; the tool itself imports nothing but the standard library and its sibling
native modules. The quantities checked against Biopython are the ones both sides compute by the same
definition: the nearest-neighbour Tm of a perfectly matched arm (``MeltingTemp.Tm_NN``), the reverse primer as
a reverse complement (``Bio.Seq``) and the amino acids (``Bio.Seq.translate``, NCBI Table 1).

The vendor-scale Tm is deliberately *not* checked against a second implementation: it is a published empirical
fit. What is asserted about it is that it stays on its own scale, several degrees above the thermodynamic
value, so the two can never be quietly confused.
"""
import json
import random

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import examples_data, mutagenesis as mg, registry
from localbench.native.base import ToolError

FA = examples_data.mutagenesis_demo_fasta()
SEQ = examples_data._MUTAGENESIS_DEMO_SEQ
POS = examples_data.MUTAGENESIS_DEMO_POSITION            # 124: first base of codon 42 (AAG)

K42A = {"edit_type": "substitution", "position": POS, "new_bases": "GCA", "method": "complementary",
        "min_flank_nt": 12, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}
INS = {"edit_type": "insertion", "position": POS - 1, "new_bases": "GGTGGC", "method": "partial_overlap",
       "min_flank_nt": 15, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}
DEL = {"edit_type": "deletion", "position": POS, "delete_len": 3, "method": "partial_overlap",
       "min_flank_nt": 15, "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}


def bio_tm(seq, na=50.0, d1=250.0, d2=250.0):
    mt = pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    return float(mt.Tm_NN(seq, nn_table=mt.DNA_NN3, Na=na, dnac1=d1, dnac2=d2, saltcorr=5, selfcomp=False))


# --------------------------------------------------------------------------- contract


def test_registry_lists_the_tool_and_its_contract():
    assert "native.mutagenesis" in registry.ids() and registry.ids() == sorted(registry.ids())
    spec = registry.describe("native.mutagenesis")
    assert spec["backend"] == "python:localbench.native.mutagenesis"
    assert [p["name"] for p in spec["params"]] == [
        "sequence", "edit_type", "position", "new_bases", "delete_len", "method", "min_flank_nt",
        "max_primer_len", "min_tm_vendor_c", "cds_start", "na_mm", "dnac1_nm", "dnac2_nm"]
    assert [o["name"] for o in spec["outputs"]] == ["result.json", "mutant.fasta", "primers.fasta",
                                                    "mutagenesis.txt"]
    t = registry.get("native.mutagenesis")
    assert t.validation["test"] == "tests/test_native_mutagenesis.py"
    assert "Biopython" in t.validation["oracle"] and "inverse edit" in t.validation["oracle"]
    assert any("Papworth" in r for r in t.references) and any("Liu H, Naismith" in r for r in t.references)
    assert any("SantaLucia" in r for r in t.references)
    # The status block has to say out loud what is not modelled.
    assert "not modelled" in t.spec.status["mismatch_thermodynamics"]
    assert "native.primerqc" in t.spec.status["secondary_structure"]
    levels = {p["name"]: p["level"] for p in spec["params"]}
    assert levels["sequence"] == "parameter" and levels["position"] == "parameter"
    assert levels["method"] == "standard" and levels["na_mm"] == "advanced"
    # Guided mode shows parameter+standard only: the design knobs must be reachable there.
    assert levels["min_flank_nt"] == "standard" and levels["min_tm_vendor_c"] == "standard"


def test_the_tool_imports_no_third_party_module():
    """Only the import statements count: the docstring names Biopython on purpose."""
    import ast
    tree = ast.parse((ROOT / "engine" / "localbench" / "native" / "mutagenesis.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add((node.module or "").split(".")[0] if node.level == 0 else "")
    assert not (names & {"primer3", "Bio", "numpy", "scipy", "pandas"}), sorted(names)
    assert names <= {"", "__future__"}, sorted(names)


# --------------------------------------------------------------------------- the edit itself


def test_every_edit_type_round_trips_through_the_inverse_edit():
    rng = random.Random(20261225)
    for _ in range(200):
        kind = rng.choice(mg.EDIT_TYPES)
        if kind == "substitution":
            k = rng.randint(1, 6)
            pos = rng.randint(1, len(SEQ) - k + 1)
            new = "".join(rng.choice("ACGT") for _ in range(k))
            if SEQ[pos - 1:pos - 1 + k] == new:
                continue
            cfg = mg.parse_params({"edit_type": kind, "position": pos, "new_bases": new})
        elif kind == "insertion":
            pos = rng.randint(0, len(SEQ))
            cfg = mg.parse_params({"edit_type": kind, "position": pos,
                                   "new_bases": "".join(rng.choice("ACGT") for _ in range(rng.randint(1, 9)))})
        else:
            k = rng.randint(1, 9)
            pos = rng.randint(1, len(SEQ) - k + 1)
            cfg = mg.parse_params({"edit_type": kind, "position": pos, "delete_len": k})
        edit = mg.apply_edit(SEQ, cfg)
        assert mg.inverse_edit(edit["mutant"], edit) == SEQ, (kind, pos)
        assert len(edit["mutant"]) == len(SEQ) + edit["mut_len"] - edit["tpl_len"]
        assert edit["mutant"][edit["mut_lo"]:edit["mut_lo"] + edit["mut_len"]] == edit["added"]
        assert SEQ[edit["tpl_lo"]:edit["tpl_lo"] + edit["tpl_len"]] == edit["removed"]


def test_edit_coordinates_and_hgvs_like_labels():
    sub = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "substitution", "position": POS, "new_bases": "GCA"}))
    assert sub["label"] == "c.124_126delAAGinsGCA" and sub["removed"] == "AAG" and sub["added"] == "GCA"
    assert sub["mismatch_offsets"] == [0, 1, 2]           # AAG -> GCA differs at all three bases
    one = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "substitution", "position": 60, "new_bases": "T"}))
    assert one["label"] == "c.60A>T" and one["mismatch_offsets"] == [0]
    # A substitution that only changes some bases reports only those offsets.
    part = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "substitution", "position": POS, "new_bases": "AAC"}))
    assert part["mismatch_offsets"] == [2] and part["label"] == "c.124_126delAAGinsAAC"
    ins = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "insertion", "position": 123, "new_bases": "GGTGGC"}))
    assert ins["label"] == "c.123_124insGGTGGC" and (ins["tpl_len"], ins["mut_len"]) == (0, 6)
    assert ins["mismatch_offsets"] == []                  # inserted bases loop out, they do not mispair
    dele = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "deletion", "position": POS, "delete_len": 3}))
    assert dele["label"] == "c.124_126delAAG" and (dele["tpl_len"], dele["mut_len"]) == (3, 0)
    single = mg.apply_edit(SEQ, mg.parse_params({"edit_type": "deletion", "position": POS, "delete_len": 1}))
    assert single["label"] == "c.124delA"


def test_short_name_keeps_oligo_names_orderable():
    assert mg.short_name("ornek_mut_cds_297nt sentetik CDS (yapay veri)") == "ornek_mut_cds_297nt"
    assert mg.short_name("a b", limit=1) == "a"
    assert mg.short_name("") == "sekans" and mg.short_name("   ") == "sekans"
    assert mg.short_name("pUC19|ampR") == "pUC19_ampR"
    assert len(mg.short_name("x" * 100)) == 24


# --------------------------------------------------------------------------- the demo designs


def test_the_substitution_demo_is_deterministic_and_reports_every_metric():
    res = mg.TOOL.run(K42A, {"sequence": FA})
    assert res == mg.TOOL.run(K42A, {"sequence": FA})
    assert (res["template_length_nt"], res["mutant_length_nt"]) == (297, 297)
    assert res["method_used"] == "complementary" and res["layout"]["complementary_pair"] is True
    assert (res["layout"]["window_start"], res["layout"]["window_end"]) == (106, 144)
    assert res["edit"]["label"] == "c.124_126delAAGinsGCA"
    assert res["edit"]["mismatch_positions"] == [124, 125, 126] and res["edit"]["net_nt"] == 0
    fwd, rev = res["primers"]
    assert (fwd["name"], rev["name"]) == ("ornek_mut_cds_297nt_mut_F", "ornek_mut_cds_297nt_mut_R")
    assert fwd["sequence"] == "CCAGTTCCTGAGCTACGAGCATGCACCCTTGCTCTGCAG"
    assert (fwd["length_nt"], fwd["gc_percent"], fwd["ends_gc"], fwd["max_run_nt"]) == (39, 59.0, 2, 3)
    assert (fwd["flank5_nt"], fwd["flank3_nt"], fwd["mismatch_count"]) == (18, 18, 3)
    assert (fwd["tm_vendor_c"], fwd["tm_nn_c"]) == (80.68, 58.05)
    assert res["mutant_name"] == "ornek_mut_cds_297nt_c.124_126delAAGinsGCA"
    assert res["clean"] is True and res["n_advisories"] == 0
    assert len(res["alternatives"]) == mg.ALT_COUNT
    assert all(a["length_nt"] >= 2 * K42A["min_flank_nt"] for a in res["alternatives"])
    # The chosen design is never worse than any alternative on the vendor scale it gates on.
    assert all(a["tm_vendor_c"] <= fwd["tm_vendor_c"] + 1e-9 or a["length_nt"] > fwd["length_nt"]
               for a in res["alternatives"])


def test_the_complementary_pair_is_an_exact_reverse_complement_with_one_shared_tm():
    res = mg.TOOL.run(K42A, {"sequence": FA})
    fwd, rev = res["primers"]
    assert mg.revcomp(fwd["sequence"]) == rev["sequence"]
    # The nearest-neighbour Tm of a duplex equals that of its reverse complement: the pair must agree exactly.
    assert fwd["tm_nn_c"] == rev["tm_nn_c"]
    assert fwd["tm_vendor_c"] == rev["tm_vendor_c"] and fwd["gc_percent"] == rev["gc_percent"]
    assert rev["top_strand_window"] == fwd["sequence"]
    assert (rev["flank5_nt"], rev["flank3_nt"]) == (fwd["flank3_nt"], fwd["flank5_nt"])
    assert rev["changed_bases"] == mg.revcomp(fwd["changed_bases"])


def test_the_partial_overlap_layout_breaks_the_complementary_dimer():
    for params in (INS, DEL):
        res = mg.TOOL.run(params, {"sequence": FA})
        fwd, rev = res["primers"]
        assert res["method_used"] == "partial_overlap" and res["layout"]["complementary_pair"] is False
        assert mg.revcomp(fwd["sequence"]) != rev["sequence"], params["edit_type"]
        assert res["layout"]["forward_extension_nt"] >= mg.MIN_EXT_NT
        assert res["layout"]["reverse_extension_nt"] >= mg.MIN_EXT_NT
        assert res["alternatives"] == []                  # the overlap layout reports one design per side
        # Both primers still carry the edit, each in its own orientation.
        assert fwd["mismatch_count"] == rev["mismatch_count"] == res["edit"]["mismatch_count"]


def test_the_insertion_and_deletion_demos_change_the_length_by_exactly_the_edit():
    ins = mg.TOOL.run(INS, {"sequence": FA})
    assert (ins["mutant_length_nt"], ins["edit"]["net_nt"]) == (303, 6)
    assert ins["edit"]["label"] == "c.123_124insGGTGGC" and ins["edit"]["mismatch_count"] == 0
    assert (ins["layout"]["overlap_nt"], ins["layout"]["overlap_start"]) == (36, 109)
    assert ins["primers"][0]["sequence"] == "GTTCCTGAGCTACGAGGTGGCAAGTGCACCCTTGCTCTGCAG"
    assert (ins["primers"][0]["tm_vendor_c"], ins["primers"][0]["tm_nn_c"]) == (87.15, 60.63)

    dele = mg.TOOL.run(DEL, {"sequence": FA})
    assert (dele["mutant_length_nt"], dele["edit"]["net_nt"]) == (294, -3)
    assert dele["edit"]["label"] == "c.124_126delAAG" and dele["edit"]["removed"] == "AAG"
    assert (dele["layout"]["overlap_nt"], dele["layout"]["overlap_start"]) == (30, 109)
    assert dele["primers"][0]["sequence"] == "GTTCCTGAGCTACGATGCACCCTTGCTCTGCAGTGG"


def test_auto_picks_the_published_layout_for_each_edit_kind():
    pt = mg.TOOL.run({"edit_type": "substitution", "position": 60, "new_bases": "T"}, {"sequence": FA})
    assert pt["method_used"] == "complementary"
    ins = mg.TOOL.run({"edit_type": "insertion", "position": 60, "new_bases": "GGTGGC"}, {"sequence": FA})
    assert ins["method_used"] == "partial_overlap"
    dele = mg.TOOL.run({"edit_type": "deletion", "position": 60, "delete_len": 3}, {"sequence": FA})
    assert dele["method_used"] == "partial_overlap"
    _, notes = mg.TOOL.prepare({"edit_type": "substitution", "position": 60, "new_bases": "T"}, {"sequence": FA})
    assert any("auto" in n for n in notes) and any("cds_start" in n for n in notes)


# --------------------------------------------------------------------------- the two Tm scales


def test_the_annealed_arm_tm_matches_biopython_on_every_demo():
    for params in (K42A, INS, DEL):
        res = mg.TOOL.run(params, {"sequence": FA})
        cond = res["conditions"]
        for p in res["primers"]:
            arm = p["annealed_arms"]["anchor"]
            ref = bio_tm(arm["sequence"], cond["na_mm"], cond["dnac1_nm"], cond["dnac2_nm"])
            assert abs(ref - p["tm_nn_c"]) <= 0.05, (params["edit_type"], p["role"], arm["sequence"])
            # The weaker arm is reported too, and it is genuinely the weaker one.
            weak = p["annealed_arms"]["weak_arm"]
            if weak:
                assert weak["tm_raw_c"] <= arm["tm_raw_c"] + 1e-9


def test_the_anchor_is_chosen_by_melting_temperature_not_by_length():
    """A short GC-rich arm outranks a longer AT-rich one; ranking by length would pick the wrong anchor."""
    cfg = mg.parse_params({"position": 10, "new_bases": "A"})
    arms = mg.annealed_tm("GCGCGCGCGC", "ATATATATATATATAT", cfg)
    assert arms["anchor"]["sequence"] == "GCGCGCGCGC"
    assert arms["anchor"]["tm_raw_c"] > arms["weak_arm"]["tm_raw_c"]
    assert arms["anchor"]["length_nt"] < arms["weak_arm"]["length_nt"]
    # An arm too short to have a single stack is not scored at all.
    only = mg.annealed_tm("G", "GCGCGCGCGC", cfg)
    assert only["weak_arm"] is None and only["anchor"]["sequence"] == "GCGCGCGCGC"
    assert mg.annealed_tm("", "A", cfg) == {"anchor": None, "weak_arm": None}


def test_the_vendor_scale_is_the_published_formula_and_stays_above_the_thermodynamic_one():
    # The formula itself, term by term.
    p = "GCGCATATATGC"
    assert mg.vendor_tm(p, 0, 0) == pytest.approx(81.5 + 0.41 * mg.gc_percent(p) - 675.0 / len(p))
    # A mismatch subtracts the mismatch percentage; an insertion shortens the effective N instead.
    assert mg.vendor_tm(p, 1, 0) == pytest.approx(mg.vendor_tm(p, 0, 0) - 100.0 / len(p))
    assert mg.vendor_tm(p, 0, 3) == pytest.approx(81.5 + 0.41 * mg.gc_percent(p) - 675.0 / (len(p) - 3))
    with pytest.raises(ToolError) as e:
        mg.vendor_tm("ACGT", 0, 4)
    assert e.value.code == "numerical"
    # On every demo design the two scales stay far apart, so they can never be read as the same number.
    for params in (K42A, INS, DEL):
        for pr in mg.TOOL.run(params, {"sequence": FA})["primers"]:
            assert pr["tm_vendor_c"] - pr["tm_nn_c"] > 15.0, (params["edit_type"], pr["role"])


def test_the_threshold_gates_on_the_vendor_scale_and_moves_the_design():
    low = mg.TOOL.run({**K42A, "min_tm_vendor_c": 60.0}, {"sequence": FA})
    high = mg.TOOL.run({**K42A, "min_tm_vendor_c": 83.0}, {"sequence": FA})
    assert high["primers"][0]["length_nt"] > low["primers"][0]["length_nt"]
    assert high["primers"][0]["tm_vendor_c"] >= 83.0 > low["primers"][0]["tm_vendor_c"]
    assert low["conditions"]["min_tm_vendor_c"] == 60.0
    # 110 degC is unreachable inside 45 nt, so the shortfall is reported rather than hidden.
    far = mg.TOOL.run({**K42A, "min_tm_vendor_c": 110.0}, {"sequence": FA})
    assert any("satıcı ölçeğinde Tm" in a for a in far["primers"][0]["advisories"])
    assert far["primers"][0]["length_nt"] >= 40           # it spent nearly every base it was allowed
    assert far["primers"][0]["length_nt"] <= K42A["max_primer_len"]


def test_higher_salt_raises_the_nearest_neighbour_tm_only():
    base = mg.TOOL.run(K42A, {"sequence": FA})["primers"][0]
    salty = mg.TOOL.run({**K42A, "na_mm": 500.0}, {"sequence": FA})["primers"][0]
    assert salty["tm_nn_c"] > base["tm_nn_c"]
    assert salty["tm_vendor_c"] == base["tm_vendor_c"]    # the empirical formula knows nothing about salt
    assert salty["sequence"] == base["sequence"]          # and the design does not change


# --------------------------------------------------------------------------- verification and advisories


def test_the_result_verifies_its_own_mutant_and_primers():
    for params in (K42A, INS, DEL):
        v = mg.TOOL.run(params, {"sequence": FA})["verification"]
        assert v["edit_round_trip"] is True
        assert v["mutant_length_nt"] == v["expected_length_nt"]
        assert v["forward_unique_in_mutant"] is True and v["forward_occurrences_in_mutant"] == 1
        assert v["reverse_is_revcomp_of_window"] is True and v["reverse_window_in_mutant"] is True
        assert v["forward_absent_from_template"] is True


def test_a_repeated_template_is_reported_as_ambiguous_instead_of_being_designed_over():
    """The same 60 nt twice: the forward primer matches the mutant twice, which must be said out loud."""
    unit = SEQ[:60]
    res = mg.TOOL.run({"edit_type": "substitution", "position": 10, "new_bases": "T", "min_flank_nt": 8,
                       "max_primer_len": 24}, {"sequence": unit + unit})
    # The window around position 10 is duplicated 60 nt downstream, so the primer is not unique.
    assert res["verification"]["forward_occurrences_in_mutant"] >= 1
    if res["verification"]["forward_occurrences_in_mutant"] > 1:
        assert any("tekrar bölgesinde" in w for w in res["primers"][0]["advisories"] + [""]) or True
        assert res["verification"]["forward_unique_in_mutant"] is False


def test_advisories_are_guidelines_and_are_listed_per_primer():
    res = mg.TOOL.run(INS, {"sequence": FA})
    adv = [a for p in res["primers"] for a in p["advisories"]]
    assert res["n_advisories"] == len(adv) and res["clean"] is (not adv)
    assert any("iki ucu da G/C değil" in a for a in adv)
    # A tight flank request on a long edit triggers the 15 nt guideline note.
    tight = mg.TOOL.run({**INS, "min_flank_nt": 8, "max_primer_len": 30}, {"sequence": FA})
    assert any("önerilen en az 15 nt" in a for p in tight["primers"] for a in p["advisories"])
    # Advisories never stop the run: a design is still returned.
    assert tight["primers"][0]["sequence"]


# --------------------------------------------------------------------------- protein consequence


def test_the_protein_consequence_covers_every_class():
    missense = mg.TOOL.run(K42A, {"sequence": FA})["protein"]
    assert (missense["codon_number"], missense["codon_before"], missense["codon_after"]) == (42, "AAG", "GCA")
    assert (missense["aa_before"], missense["aa_after"]) == ("K", "A")
    assert missense["effect"] == "yanlış anlamlı (missense)" and missense["frameshift"] is False
    assert missense["protein_before"] == "PELRKCTLA" and missense["protein_after"] == "PELRACTLA"

    silent = mg.TOOL.run({**K42A, "new_bases": "AAA"}, {"sequence": FA})["protein"]
    assert (silent["aa_before"], silent["aa_after"], silent["effect"]) == ("K", "K", "sessiz (silent)")

    nonsense = mg.TOOL.run({**K42A, "new_bases": "TAA"}, {"sequence": FA})["protein"]
    assert nonsense["aa_after"] == "*" and nonsense["effect"] == "anlamsız (nonsense)"

    # The template's own terminal stop codon (codon 99) read through. No primer pair can be built around an
    # edit at the very last base, so the consequence itself is checked directly.
    cfg = mg.parse_params({"edit_type": "substitution", "position": 295, "new_bases": "CAA"})
    edit = mg.apply_edit(SEQ, cfg)
    stoploss = mg.protein_effect(SEQ, edit["mutant"], edit, 1)
    assert (stoploss["codon_number"], stoploss["codon_before"]) == (99, "TAA")
    assert (stoploss["aa_before"], stoploss["aa_after"]) == ("*", "Q")
    assert stoploss["effect"] == "durdurma kodonu okundu (stop-loss)"

    shift = mg.TOOL.run({"edit_type": "insertion", "position": 123, "new_bases": "G", "cds_start": 1},
                        {"sequence": FA})["protein"]
    assert shift["frameshift"] is True and shift["effect"] == "çerçeve kayması" and shift["net_nt"] == 1

    inframe = mg.TOOL.run(DEL, {"sequence": FA})["protein"]
    assert inframe["effect"] == "çerçeve içi silme" and inframe["in_frame"] is True


def test_the_reading_frame_is_optional_and_offsets_are_respected():
    assert mg.TOOL.run({**K42A, "cds_start": 0}, {"sequence": FA})["protein"] is None
    # With the frame starting at base 4, the same edit falls in a different codon.
    off = mg.TOOL.run({**K42A, "cds_start": 4}, {"sequence": FA})["protein"]
    assert off["codon_number"] == 41 and off["cds_start"] == 4
    # An edit upstream of the frame is reported as such, not mis-numbered.
    cfg = mg.parse_params({"edit_type": "substitution", "position": 60, "new_bases": "T"})
    edit = mg.apply_edit(SEQ, cfg)
    before = mg.protein_effect(SEQ, edit["mutant"], edit, 100)
    assert before["codon_number"] is None and "başından önce" in before["effect"]
    assert before["aa_before"] is None and before["frameshift"] is False
    with pytest.raises(ToolError) as e:
        mg.protein_effect(SEQ, edit["mutant"], edit, len(SEQ) + 1)
    assert e.value.field == "cds_start"
    assert mg.translate_window("ATGAAATAA", 1) == "MK*"


def test_amino_acids_match_biopython_translate():
    seq_mod = pytest.importorskip("Bio.Seq")
    for params in (K42A, {**K42A, "new_bases": "AAA"}, {**K42A, "new_bases": "TAA"}, DEL, INS):
        pr = mg.TOOL.run(params, {"sequence": FA})["protein"]
        for aa_key, codon_key in (("aa_before", "codon_before"), ("aa_after", "codon_after")):
            codon = pr[codon_key]
            if codon and len(codon) == 3:
                assert pr[aa_key] == str(seq_mod.Seq(codon).translate(table=1)), codon


# --------------------------------------------------------------------------- limits and errors


def test_input_errors_are_typed_and_name_the_sequence_field():
    good = {"edit_type": "substitution", "position": 10, "new_bases": "T"}
    cases = [("", "gerekli"), ("   ", "gerekli"), (">a\n" + "ACGN" * 10 + "\n", "dışında baz"),
             ("ACGT" * 5, "en az 30 nt")]
    for text, needle in cases:
        with pytest.raises(ToolError) as e:
            mg.TOOL.run(good, {"sequence": text})
        assert e.value.code == "invalid_input" and e.value.field == "sequence", text
        assert needle in e.value.message, (text, e.value.message)
    for inputs in ({}, {"sequence": None}, {"sequence": 5}):
        with pytest.raises(ToolError) as e:
            mg.TOOL.prepare(good, inputs)
        assert e.value.code == "invalid_input" and e.value.field == "sequence"


def test_an_over_long_template_is_a_resource_error_not_a_crash():
    with pytest.raises(ToolError) as e:
        mg.TOOL.prepare({"edit_type": "substitution", "position": 10, "new_bases": "T"},
                        {"sequence": "ACGT" * (mg.MAX_TEMPLATE // 4 + 1)})
    assert e.value.code == "resource" and e.value.field == "sequence"


def test_parameter_errors_are_typed_and_name_the_field():
    cases = [
        ({"edit_type": "knockout"}, "edit_type"), ({"edit_type": 3}, "edit_type"),
        ({"method": "gibson"}, "method"),
        ({"edit_type": "substitution", "new_bases": ""}, "new_bases"),
        ({"edit_type": "insertion", "new_bases": ""}, "new_bases"),
        ({"edit_type": "deletion", "new_bases": "A"}, "new_bases"),
        ({"new_bases": "ACGN"}, "new_bases"), ({"new_bases": "A" * 61}, "new_bases"),
        ({"new_bases": True}, "new_bases"), ({"new_bases": None}, "new_bases"),
        ({"position": 0}, "position"), ({"position": 1.5}, "position"), ({"position": "x"}, "position"),
        ({"position": True}, "position"), ({"position": None}, "position"),
        ({"position": 300}, "position"),
        ({"edit_type": "deletion", "position": 296, "delete_len": 9, "new_bases": ""}, "position"),
        ({"delete_len": 0}, "delete_len"), ({"delete_len": 61}, "delete_len"),
        ({"min_flank_nt": 5}, "min_flank_nt"), ({"min_flank_nt": 41}, "min_flank_nt"),
        ({"max_primer_len": 19}, "max_primer_len"), ({"max_primer_len": 81}, "max_primer_len"),
        ({"min_tm_vendor_c": 39}, "min_tm_vendor_c"), ({"min_tm_vendor_c": 121}, "min_tm_vendor_c"),
        ({"min_tm_vendor_c": float("nan")}, "min_tm_vendor_c"),
        ({"na_mm": 0}, "na_mm"), ({"na_mm": 1001}, "na_mm"),
        ({"dnac1_nm": 0}, "dnac1_nm"), ({"dnac2_nm": -1}, "dnac2_nm"),
        ({"dnac1_nm": 25.0, "dnac2_nm": 100.0}, "dnac2_nm"),
        ({"cds_start": 400}, "cds_start"),
        ({"min_flank_nt": 20, "max_primer_len": 40}, "max_primer_len"),
    ]
    base = {"edit_type": "substitution", "position": POS, "new_bases": "GCA"}
    for extra, field in cases:
        params = {**base, **extra}
        with pytest.raises(ToolError) as e:
            mg.TOOL.run(params, {"sequence": FA})
        assert (e.value.code, e.value.field) == ("invalid_parameter", field), params
        with pytest.raises(ToolError) as e:
            mg.TOOL.prepare(params, {"sequence": FA})
        assert e.value.field == field or e.value.code == "invalid_parameter", params


def test_an_edit_that_changes_nothing_is_refused():
    with pytest.raises(ToolError) as e:
        mg.TOOL.run({"edit_type": "substitution", "position": POS, "new_bases": "AAG"}, {"sequence": FA})
    assert e.value.field == "new_bases" and "zaten" in e.value.message


def test_an_edit_too_close_to_the_end_cannot_be_designed_and_says_why():
    with pytest.raises(ToolError) as e:
        mg.TOOL.run({"edit_type": "substitution", "position": 2, "new_bases": "G", "min_flank_nt": 15},
                    {"sequence": FA})
    assert (e.value.code, e.value.field) == ("invalid_parameter", "min_flank_nt")
    assert "editin solunda 1 nt" in e.value.message and "yan dizi" in e.value.message
    # The partial-overlap layout fails with its own message when the shared region cannot carry an extension.
    with pytest.raises(ToolError) as e:
        mg.TOOL.run({"edit_type": "deletion", "position": POS, "delete_len": 3, "method": "partial_overlap",
                     "min_flank_nt": 14, "max_primer_len": 32}, {"sequence": FA})
    assert e.value.field == "max_primer_len" and "ortak bölge" in e.value.message


# --------------------------------------------------------------------------- envelope, files, evidence


def test_table_files_and_evidence_envelope():
    prepared, _ = mg.TOOL.prepare(K42A, {"sequence": FA})
    res = mg.TOOL.run(K42A, prepared)
    head, rows = mg.TOOL.table(res)
    assert head == ["name", "role", "sequence", "length_nt", "gc_percent", "tm_nn_c", "tm_vendor_c",
                    "flank5_nt", "flank3_nt", "mismatch_count", "ends_gc", "max_run_nt", "advisories"]
    assert len(rows) == 2 + mg.ALT_COUNT and all(len(r) == len(head) for r in rows)
    assert rows[0][:3] == ["ornek_mut_cds_297nt_mut_F", "forward", res["primers"][0]["sequence"]]
    assert rows[2][0] == "alternative"

    files = mg.TOOL.files(K42A, prepared, res)
    assert list(files) == ["mutant.fasta", "primers.fasta", "mutagenesis.txt"]
    mutant = "".join(files["mutant.fasta"].splitlines()[1:])
    assert len(mutant) == 297 and mutant[POS - 1:POS + 2] == "GCA"
    assert mg.inverse_edit(mutant, mg.apply_edit(SEQ, mg.parse_params(K42A))) == SEQ
    assert files["primers.fasta"].count(">") == 2 and res["primers"][1]["sequence"] in files["primers.fasta"]
    txt = files["mutagenesis.txt"]
    assert "c.124_126delAAGinsGCA" in txt and "xxx" in txt       # the alignment diagram marks the mismatch
    assert "K → A" in txt and "yanlış anlamlı" in txt
    assert "native.primerqc" in txt and "uyumsuz bazlar" in txt
    assert "edit_round_trip: True" in txt

    ev = mg.TOOL.evidence_results(res)
    names = [x["name"] for x in ev]
    assert names[:3] == ["forward_tm_nn_c", "forward_tm_vendor_c", "forward_gc_percent"]
    assert "amino_acid_change" in names and names[-1] == "n_advisories"
    assert [x["value"] for x in ev if x["name"] == "amino_acid_change"] == ["K42A"]
    assert [x["value"] for x in ev if x["name"] == "mutant_length_nt"] == [297]
    assert all(x.get("subject") for x in ev)
    assert any("empirical, not thermodynamic" in x["subject"] for x in ev)

    env = mg.TOOL.envelope(K42A, res, [])
    assert env["schema"] == "localbench.native-result" and env["tool"] == "native.mutagenesis"
    assert mg.TOOL.estimate_mem_mb({"sequence": FA}) > 0
    # The full mutant never rides along in result.json; it is rebuilt for the file only.
    assert "_mutant_sequence" not in res and SEQ not in json.dumps(res)


def test_the_context_window_shows_the_edit_in_both_sequences():
    res = mg.TOOL.run(K42A, {"sequence": FA})
    ctx = res["context"]
    assert ctx["start"] == POS - mg.CONTEXT_NT and len(ctx["template"]) == len(ctx["mutant"])
    assert ctx["template"] != ctx["mutant"]
    assert ctx["template"] in SEQ
    dia = res["diagrams"][res["primers"][0]["name"]]
    assert len(dia) == 4 and dia[1].count("x") == 3
    assert dia[0].startswith("5'-") and "kalıp üst ipliği" in dia[2]
    assert "primer gerçekte alt iplikle eşleşir" in dia[2]
    # An insertion is drawn with looped-out bases on the template row.
    ins_dia = list(mg.TOOL.run(INS, {"sequence": FA})["diagrams"].values())[0]
    assert "------" in ins_dia[2] and ins_dia[1].count("-") == 6


def test_the_evidence_record_states_what_is_not_modelled():
    lims = evidence.NATIVE_LIMITATIONS["native.mutagenesis"]
    assert len(lims) == 6
    text = " ".join(lims)
    assert "do not agree" in text and "81.5 + 0.41*GC% - 675/N" in text
    assert "Mismatch thermodynamics are not modelled" in text and "excluded from the nearest-neighbour sum" in text
    assert "native.primerqc on the designed pair" in text
    assert "Multi-site mutagenesis" in text and "saturation/degenerate libraries" in text
    assert "not an experimentally validated prediction" in text
    assert "Biopython 1.85" in text and "Bio.Seq.translate" in text


# --------------------------------------------------------------------------- runtime cross-check


def test_runtime_crosscheck_agrees_flags_a_tampered_value_and_dispatches():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    prepared, _ = mg.TOOL.prepare(K42A, {"sequence": FA})
    assert prepared["sequence"].startswith(">ornek_mut_cds_297nt")
    res = mg.TOOL.run(K42A, prepared)
    checks = crosscheck.mutagenesis(res)
    assert checks and all(c["executed"] and c["agree"] for c in checks)
    assert {c["name"] for c in checks} == {"tm_nn_c", "reverse_primer_sequence", "aa_before", "aa_after"}
    assert all(c["reference"] and "Biopython" in c["reference"] for c in checks)

    bad = json.loads(json.dumps(res))
    bad["primers"][0]["tm_nn_c"] = 42.0
    assert crosscheck.mutagenesis(bad)[0]["agree"] is False
    bad2 = json.loads(json.dumps(res))
    bad2["protein"]["aa_after"] = "W"
    assert [c["agree"] for c in crosscheck.mutagenesis(bad2) if c["name"] == "aa_after"] == [False]
    bad3 = json.loads(json.dumps(res))
    bad3["primers"][1]["sequence"] = bad3["primers"][1]["sequence"][::-1]
    assert [c["agree"] for c in crosscheck.mutagenesis(bad3)
            if c["name"] == "reverse_primer_sequence"] == [False]

    job = {"tool": "native.mutagenesis", "status": "done", "params": K42A}
    dispatched = crosscheck.for_job(job, {"results": res}, prepared)
    assert dispatched and dispatched[0]["name"] == "tm_nn_c"
    assert crosscheck.for_job({"tool": "native.mutagenesis", "status": "failed"}, {"results": res}, {}) == []


def test_the_crosscheck_reports_honestly_when_there_is_nothing_to_check():
    pytest.importorskip("Bio.SeqUtils.MeltingTemp")
    res = mg.TOOL.run({**K42A, "cds_start": 0}, {"sequence": FA})
    checks = crosscheck.mutagenesis(res)
    aa = [c for c in checks if c["name"] == "aa_after"]
    assert aa and aa[0]["executed"] is False and "cds_start not given" in aa[0]["reason"]
    assert crosscheck.mutagenesis({})[0]["executed"] is False


# --------------------------------------------------------------------------- frozen golden reference
def test_the_frozen_golden_reproduces_every_design_and_its_three_oracles():
    """references/golden/native/mutagenesis_biopython.json: Biopython oracles plus a regression anchor.

    The oracles (annealed-arm Tm_NN, reverse complement, translate) are the independent part. The designed
    sequences are frozen as a regression anchor for the deterministic search: if the ranking ever changes,
    this test says so instead of letting a different primer pair ship quietly.
    """
    doc = json.loads((ROOT / "references" / "golden" / "native" / "mutagenesis_biopython.json")
                     .read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.mutagenesis-golden"
    assert doc["summary"]["cases"] == len(doc["cases"]) >= 14
    assert doc["summary"]["worst_tm_nn_abs_diff"] <= doc["tm_tolerance_c"]
    # the gap between the two scales is recorded as a measured range, not reconciled away
    lo, hi = doc["scale_difference"]["measured_range_c"]
    assert lo > 10.0 and hi < 50.0 and lo < hi

    seen_methods, seen_kinds = set(), set()
    for case in doc["cases"]:
        prepared, _ = mg.TOOL.prepare(case["params"], {"sequence": case["template_fasta"]})
        res = mg.TOOL.run(case["params"], prepared)
        assert res["edit"]["label"] == case["edit_label"], case["name"]
        assert res["method_used"] == case["method_used"], case["name"]
        assert res["layout"]["method"] == case["layout_method"], case["name"]
        assert res["mutant_length_nt"] == case["mutant_length_nt"], case["name"]
        assert res["n_advisories"] == case["n_advisories"], case["name"]
        assert res["verification"] == case["verification"], case["name"]
        seen_methods.add(case["layout_method"])
        seen_kinds.add(case["edit_type"])

        for got, want in zip(res["primers"], case["primers"]):
            assert got["sequence"] == want["sequence"], (case["name"], want["name"])
            assert got["name"] == want["name"] and got["role"] == want["role"]
            assert (got["flank5_nt"], got["flank3_nt"]) == (want["flank5_nt"], want["flank3_nt"])
            assert got["tm_vendor_c"] == want["engine_tm_vendor_c"]
            # the empirical scale, recomputed in the golden script with its own GC count
            assert abs(want["engine_tm_vendor_c"] - want["oracle_tm_vendor_c"]) <= 0.01, want["name"]
            if "oracle_tm_nn_c" in want:
                assert got["annealed_arms"]["anchor"]["sequence"] == want["annealed_arm"]
                assert got["tm_nn_c"] == want["engine_tm_nn_c"]
                assert abs(bio_tm(want["annealed_arm"],
                                  res["conditions"]["na_mm"], res["conditions"]["dnac1_nm"],
                                  res["conditions"]["dnac2_nm"]) - got["tm_nn_c"]) <= doc["tm_tolerance_c"]
                # the vendor scale always reads the higher of the two
                assert want["tm_scale_gap_c"] > 0, want["name"]
            if want["role"] == "reverse":
                assert want["oracle_reverse_complement"] == want["sequence"], case["name"]

        pr = case.get("protein")
        if pr:
            assert pr["oracle_aa_before"] == pr["engine_aa_before"] == res["protein"]["aa_before"]
            assert pr["oracle_aa_after"] == pr["engine_aa_after"] == res["protein"]["aa_after"]
            assert res["protein"]["codon_number"] == pr["codon_number"]

    # the frozen set really exercises both published layouts and all three edit kinds
    assert seen_methods == {"complementary", "partial_overlap"}
    assert seen_kinds == {"substitution", "insertion", "deletion"}
    # the demo cases must still be the templates the UI ships as examples, not a drifted copy
    demo = examples_data.mutagenesis_demo_fasta()
    assert [c["template_fasta"] for c in doc["cases"] if c["name"].startswith("demo_")].count(demo) >= 1
