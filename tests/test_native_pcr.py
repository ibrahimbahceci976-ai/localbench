"""native.pcr: footprint rule, site coordinates, amplicon building, tails, the circular origin, and the
frozen pydna golden.

What is asserted here, and what is deliberately not:

* The *planted* answers of the synthetic examples (examples_data builds the template from a known window, so
  the truth is known): the 313 bp plain amplicon, the 329 bp tailed amplicon carrying exactly one EcoRI and
  one HindIII site, and the coordinates of both binding sites.
* Agreement with pydna on the one quantity both sides compute the same way: the amplicon sequence for a
  given minimum footprint. The frozen golden (``references/golden/native/pcr_pydna.json``) is replayed here;
  pydna itself is *not* imported by the test, so the comparison stands even where pydna is absent.
* The documented limits are asserted as limits: a 3'-terminal mismatch removes a site, nothing predicts an
  annealing temperature, and primer-primer problems are not checked here.

No test here claims a band will be clean in a real reaction: this tool reports geometry, not efficiency.
"""
import hashlib
import json

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import examples_data, pcr
from localbench.native.base import ToolError

GOLDEN = ROOT / "references" / "golden" / "native" / "pcr_pydna.json"
BASE = {"template_circular": False, "min_anneal": 15, "max_product": 10000}


def run(template, primers, **params):
    cfg = dict(BASE)
    cfg.update(params)
    return pcr.TOOL.run(cfg, {"template": template, "primers": primers})


def fasta(name, seq):
    body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return f">{name}\n{body}\n"


def pair(fwd, rev):
    return f">ileri\n{fwd}\n>geri\n{rev}\n"


@pytest.fixture(scope="module")
def vector():
    return examples_data.cloning_vector_sequence()


# ---------------------------------------------------------------- the planted answers
def test_the_plain_example_gives_exactly_the_planted_amplicon(vector):
    res = run(examples_data.pcr_template_fasta(), examples_data.pcr_primers_fasta(), template_circular=True)
    assert res["n_products"] == 1 and res["intended"] == "P1" and res["clean"] is True
    p = res["products"][0]
    assert p["length"] == 313                                   # PCR_REV_END - PCR_FWD_START + 1
    assert p["sequence"] == vector[examples_data.PCR_FWD_START - 1: examples_data.PCR_REV_END]
    assert p["forward_3prime"] == examples_data.PCR_FWD_START + examples_data.PCR_FOOTPRINT - 1
    assert p["reverse_3prime"] == examples_data.PCR_REV_END - examples_data.PCR_FOOTPRINT + 1
    assert (p["forward_tail"], p["reverse_tail"]) == (0, 0)
    assert p["wraps_origin"] is False and res["n_sites"] == 2
    # the two footprints were picked to have the same Tm: the advisory about a >5 C difference must be absent
    assert p["tm_difference"] is not None and p["tm_difference"] <= 5.0
    assert not any("Tm fark" in a for a in res["advisories"])


def test_the_tailed_example_copies_both_restriction_sites_into_the_product(vector):
    res = run(examples_data.pcr_template_fasta(), examples_data.pcr_tailed_primers_fasta(),
              template_circular=True)
    assert res["n_products"] == 1 and res["clean"] is True
    p = res["products"][0]
    assert p["length"] == 313 + len(examples_data.PCR_FWD_TAIL) + len(examples_data.PCR_REV_TAIL) == 329
    assert (p["forward_tail"], p["reverse_tail"]) == (8, 8)
    assert p["sequence"].startswith(examples_data.PCR_FWD_TAIL)
    assert p["sequence"].endswith(pcr.revcomp(examples_data.PCR_REV_TAIL))
    # the tails are the only EcoRI / HindIII sites in the amplicon: that is what makes the demo cut-and-ligate
    assert p["sequence"].count("GAATTC") == 1 and p["sequence"].count("AAGCTT") == 1
    assert sum(1 for a in res["advisories"] if "kuyruk" in a) == 2


def test_the_product_is_built_from_the_primers_as_typed(vector):
    """A tail is part of the product; the top strand starts with the forward primer and ends with the
    reverse complement of the reverse primer. A length-only check would miss a wrong coordinate."""
    fwd_tail, rev_tail = "TTTTGGATCC", "AAAACTCGAG"
    f, r = examples_data._pcr_footprints()
    res = run(examples_data.pcr_template_fasta(), pair(fwd_tail + f, rev_tail + r), template_circular=True)
    p = res["products"][0]
    assert p["sequence"] == (fwd_tail + f
                             + vector[examples_data.PCR_FWD_START - 1 + examples_data.PCR_FOOTPRINT:
                                      examples_data.PCR_REV_END - examples_data.PCR_FOOTPRINT]
                             + pcr.revcomp(rev_tail + r))
    assert p["length"] == 313 + len(fwd_tail) + len(rev_tail) == 333
    # the span may exceed 313 by a base or two: the last base of a tail can match the template by chance and
    # is then read as footprint, which is the honest reading and does not change the product
    assert p["template_span"] >= 313


# ---------------------------------------------------------------- the footprint rule
def test_a_three_prime_terminal_mismatch_removes_the_site(vector):
    f, r = examples_data._pcr_footprints()
    bad = f[:-1] + ("A" if f[-1] != "A" else "C")
    res = run(examples_data.pcr_template_fasta(), pair(bad, r), template_circular=True)
    assert res["n_products"] == 0
    assert [p["sites"] for p in res["primers"]] == [0, 1]
    assert any("no exact 3' footprint" in a for a in res["advisories"])


def test_an_internal_mismatch_shortens_the_footprint_but_keeps_the_site(vector):
    """Only the 3' suffix has to match exactly. A mismatch 16 bases in leaves a 15 nt footprint, which is
    still priming at the default minimum, and the mismatching base is reported as tail, not as a match."""
    f, r = examples_data._pcr_footprints()
    long_f = vector[examples_data.PCR_FWD_START - 6: examples_data.PCR_FWD_START - 1 + 20]      # 25 nt
    mutated = long_f[:9] + ("A" if long_f[9] != "A" else "G") + long_f[10:]
    res = run(examples_data.pcr_template_fasta(), pair(mutated, r), template_circular=True)
    assert res["n_products"] == 1
    p = res["products"][0]
    assert p["forward_footprint"] == 15 and p["forward_tail"] == 10
    assert res["primers"][0]["tail_seq"] == mutated[:10]


def test_min_anneal_is_the_switch_between_a_site_and_no_site(vector):
    f, r = examples_data._pcr_footprints()
    short = f[-12:]                                             # 12 nt: a site at min_anneal 12, not at 15
    assert run(examples_data.pcr_template_fasta(), pair(short, r),
               template_circular=True, min_anneal=12)["n_products"] == 1
    with pytest.raises(ToolError) as e:                         # 15 > 12: refused instead of silently zero
        run(examples_data.pcr_template_fasta(), pair(short, r), template_circular=True, min_anneal=15)
    assert e.value.code == "invalid_parameter" and e.value.field == "min_anneal"


def test_an_ambiguous_template_base_never_creates_a_site():
    """The conservative reading native.restriction uses: N in the template does not match A in the primer."""
    body = examples_data._clean_body(300, 20261301)
    f = body[40:60]
    r = pcr.revcomp(body[200:220])
    plain = run(fasta("duz", body), pair(f, r))
    assert plain["n_products"] == 1
    masked = body[:50] + "N" + body[51:]
    assert run(fasta("maskeli", masked), pair(f, r))["n_products"] == 0


# ---------------------------------------------------------------- strands, coordinates, topology
def test_both_primers_on_the_same_strand_give_no_product_and_say_why():
    body = examples_data._clean_body(400, 20261302)
    res = run(fasta("duz", body), pair(body[40:60], body[200:220]))
    assert res["n_products"] == 0 and res["n_sites"] == 2
    assert any("top strand only" in a for a in res["advisories"])


def test_a_pair_that_faces_away_is_only_a_product_on_a_circle():
    body = examples_data._clean_body(600, 20261303)
    f = body[500:520]                                           # forward site near the end ...
    r = pcr.revcomp(body[100:120])                              # ... reverse site near the start
    linear = run(fasta("duz", body), pair(f, r))
    assert linear["n_products"] == 0
    assert any("switch 'template is circular' on" in a for a in linear["advisories"])
    circ = run(fasta("halka", body), pair(f, r), template_circular=True)
    assert circ["n_products"] == 1
    p = circ["products"][0]
    assert p["wraps_origin"] is True and p["length"] == 20 + (600 - 520) + 100 + 20
    assert p["sequence"] == f + body[520:] + body[:100] + pcr.revcomp(r)
    assert any("başlangıç noktasının üzerinden" in a for a in circ["advisories"])


def test_a_site_that_straddles_the_origin_is_found_once():
    body = examples_data._clean_body(500, 20261304)
    f = body[-10:] + body[:10]                                  # 20 nt across the origin
    r = pcr.revcomp(body[200:220])
    res = run(fasta("halka", body), pair(f, r), template_circular=True)
    sites = [s for s in res["sites"] if s["primer"] == "forward"]
    assert len(sites) == 1 and sites[0]["wraps"] is True and sites[0]["start"] == 491
    # the forward footprint itself crosses the origin: the amplicon is primer + template[10:200] + revcomp
    # (the first ten bases belong to the primer and must not be counted a second time)
    assert res["n_products"] == 1
    p = res["products"][0]
    assert p["length"] == 20 + (200 - 10) + 20 and p["wraps_origin"] is True
    assert p["sequence"] == f + body[10:200] + pcr.revcomp(r)
    assert p["template_span"] == 230


def test_reverse_site_coordinates_are_top_strand_and_one_based():
    body = examples_data._clean_body(300, 20261305)
    r = pcr.revcomp(body[150:170])
    res = run(fasta("duz", body), pair(body[20:40], r))
    rev = [s for s in res["sites"] if s["strand"] == "-"][0]
    assert rev["start"] == 151 and rev["three_prime"] == 151    # 0-based 150 -> 1-based 151
    assert res["products"][0]["length"] == 170 - 20


# ---------------------------------------------------------------- several products, limits
def test_a_primer_that_binds_twice_reports_both_products_and_names_no_intended_one():
    body = examples_data._clean_body(400, 20261306)
    f = body[40:60]
    dup = body[:200] + f + body[200:]                           # the same forward site a second time
    r = pcr.revcomp(dup[330:350])
    res = run(fasta("tekrar", dup), pair(f, r))
    assert res["n_products"] == 2 and res["n_designed_products"] == 2
    assert res["intended"] is None and res["clean"] is False
    assert sorted(p["length"] for p in res["products"]) == [150, 310]
    assert any("2 ayrı yere bağlanıyor" in a for a in res["advisories"])
    assert any("2 amplicon mümkün" in a for a in res["advisories"])


def test_max_product_filters_the_long_amplicon_without_touching_the_short_one():
    body = examples_data._clean_body(1200, 20261307)
    f = body[10:30]
    r = pcr.revcomp(body[1000:1020])
    assert run(fasta("duz", body), pair(f, r))["n_products"] == 1
    tight = run(fasta("duz", body), pair(f, r), max_product=500)
    assert tight["n_products"] == 0 and tight["conditions"]["max_product"] == 500


def test_an_unspecific_primer_is_refused_rather_than_reported():
    unit = "ACGTTGCAAGTCCATGGTCA"
    res_template = fasta("tekrarli", unit * 205)
    with pytest.raises(ToolError) as e:
        run(res_template, pair(unit, pcr.revcomp(unit)))
    assert e.value.code == "resource" and "binding sites" in e.value.message


# ---------------------------------------------------------------- input validation
@pytest.mark.parametrize("primers,field,needle", [
    ("", "primers", "is required"),
    (">tek\nACGTACGTACGTACGTACGT\n", "primers", "needs exactly two"),
    (">a\nACGTACGTACGTACGTACGT\n>b\nACGTACGTACGTACGTACGT\n>c\nACGTACGTACGTACGTACGT\n", "primers",
     "needs exactly two"),
    (">a\n\n>b\nACGTACGTACGTACGTACGT\n", "primers", "is empty"),
    (">a\nACGTZZACGTACGTACGTAC\n>b\nACGTACGTACGTACGTACGT\n", "primers", "invalid characters"),
    (">a\nACGTAC\n>b\nACGTACGTACGTACGTACGT\n", "primers", "at least 8"),
    (">a\n" + "A" * 201 + "\n>b\nACGTACGTACGTACGTACGT\n", "primers", "at most 200"),
])
def test_bad_primer_input_is_refused_with_the_field_named(primers, field, needle):
    with pytest.raises(ToolError) as e:
        run(fasta("t", examples_data._clean_body(300, 20261308)), primers)
    assert e.value.code in ("invalid_input", "resource") and e.value.field == field
    assert needle in e.value.message


def test_a_missing_template_is_refused():
    with pytest.raises(ToolError) as e:
        pcr.TOOL.run(dict(BASE), {"primers": pair("ACGTACGTACGTACGTACGT", "ACGTACGTACGTACGTACGT")})
    assert e.value.code == "invalid_input" and e.value.field == "template"


@pytest.mark.parametrize("params,field", [
    ({"min_anneal": 7}, "min_anneal"),
    ({"min_anneal": 61}, "min_anneal"),
    ({"min_anneal": "beş"}, "min_anneal"),
    ({"min_anneal": True}, "min_anneal"),
    ({"max_product": 49}, "max_product"),
    ({"max_product": pcr.MAX_TEMPLATE + 1}, "max_product"),
])
def test_out_of_range_parameters_are_refused(params, field):
    body = examples_data._clean_body(300, 20261309)
    with pytest.raises(ToolError) as e:
        run(fasta("t", body), pair(body[20:40], pcr.revcomp(body[200:220])), **params)
    assert e.value.code == "invalid_parameter" and e.value.field == field


def test_a_template_longer_than_the_cap_is_refused():
    with pytest.raises(ToolError) as e:
        pcr.parse_template(">uzun\n" + "A" * (pcr.MAX_TEMPLATE + 1) + "\n")
    assert e.value.code == "resource" and e.value.field == "template"


def test_bare_lines_are_accepted_as_two_primers():
    body = examples_data._clean_body(300, 20261310)
    res = run(fasta("t", body), f"{body[20:40]}\n{pcr.revcomp(body[200:220])}\n")
    assert res["n_products"] == 1
    assert [p["name"] for p in res["primers"]] == ["forward_primer", "reverse_primer"]


# ---------------------------------------------------------------- tool contract
def test_prepare_normalises_the_inputs_and_warns_about_the_amplicon_cap():
    body = examples_data._clean_body(300, 20261311)
    inputs, warnings = pcr.TOOL.prepare(dict(BASE), {"template": fasta("t", body),
                                                    "primers": pair(body[20:40], pcr.revcomp(body[200:220]))})
    assert inputs["template"].startswith(">t\n") and inputs["primers"].count(">") == 2
    assert any("larger than the template" in w for w in warnings)


def test_the_result_carries_the_documented_keys_files_table_and_evidence(vector):
    params = dict(BASE, template_circular=True)
    inputs = {"template": examples_data.pcr_template_fasta(),
              "primers": examples_data.pcr_tailed_primers_fasta()}
    res = pcr.TOOL.run(params, inputs)
    assert {"template", "primers", "sites", "n_sites", "products", "n_products", "intended",
            "n_designed_products", "conditions", "clean", "advisories", "n_advisories",
            "warnings"} <= set(res)
    assert res["template"]["name"].startswith(examples_data.PCR_TEMPLATE_NAME)
    assert all(s["id"] == f"S{i}" for i, s in enumerate(res["sites"], 1))
    assert any("primer-primer problems" in w for w in res["warnings"])      # the stated limit, every run

    files = pcr.TOOL.files(params, inputs, res)
    assert list(files) == ["products.fasta"]
    assert files["products.fasta"].startswith(">P1 ")
    assert "".join(files["products.fasta"].split("\n")[1:]) == res["products"][0]["sequence"]

    head, rows = pcr.TOOL.table(res)
    assert head[:2] == ["product", "length_bp"] and len(rows) == 1 and rows[0][1] == 329
    names = [e["name"] for e in pcr.TOOL.evidence_results(res)]
    assert names == ["amplicons", "binding_sites", "amplicon_length", "footprint_tm"]
    assert pcr.TOOL.estimate_mem_mb(inputs) > 48.0


def test_the_spec_declares_the_golden_and_the_honest_status():
    spec = pcr.TOOL.spec
    assert spec.id == "native.pcr" and spec.backend == "python:localbench.native.pcr"
    assert {p.name for p in spec.params} == {"template", "primers", "template_circular", "min_anneal",
                                            "max_product", "na_mm", "dnac1_nm", "dnac2_nm"}
    assert (ROOT / pcr.TOOL.validation["golden"]).exists()
    assert "not predicted" in spec.status["annealing_temperature"]
    assert "exact 3' footprint only" in spec.status["binding"]
    assert len(pcr.TOOL.references) >= 3


def test_the_limitations_are_published_with_the_evidence():
    lims = evidence.NATIVE_LIMITATIONS["native.pcr"]
    assert len(lims) == 6
    joined = " ".join(lims).lower()
    for needle in ("mismatch", "no reaction model", "annealing temperature", "primerqc", "degenerate",
                   "pydna"):
        assert needle in joined


# ---------------------------------------------------------------- the frozen golden (no pydna import here)
def _sha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def test_the_frozen_pydna_golden_still_describes_this_engine():
    """Replays every golden case through the engine and compares it with the recorded engine *and* pydna
    answer. pydna is not imported: the recorded oracle numbers are the comparison, which is what makes this
    test meaningful on a machine without pydna."""
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.pcr-golden" and doc["schema_version"] == 1
    assert doc["oracle"]["name"] == "pydna" and doc["summary"]["disagreements"] == []
    assert doc["summary"]["cases"] == len(doc["cases"]) >= 7
    assert doc["summary"]["engine_version"] == pcr.TOOL.spec.version
    for case in doc["cases"]:
        name = case["name"]
        res = pcr.TOOL.run(case["params"], {"template": case["template"], "primers": case["primers"]})
        eng = case["engine"]
        assert res["n_sites"] == eng["n_sites"], name
        assert res["n_products"] == eng["n_products"], name
        assert res["n_designed_products"] == eng["n_designed_products"], name
        assert res["intended"] == eng["intended"] and res["clean"] == eng["clean"], name
        assert sorted(p["length"] for p in res["products"]) == eng["lengths"], name
        assert sorted(_sha(p["sequence"]) for p in res["products"]) == eng["sequence_sha256"], name
        assert sorted([p["forward_footprint"], p["reverse_footprint"]]
                      for p in res["products"]) == eng["footprints"], name
        assert sorted([p["forward_tail"], p["reverse_tail"]] for p in res["products"]) == eng["tails"], name
        assert sorted(p["wraps_origin"] for p in res["products"]) == eng["wraps_origin"], name
        assert sorted([p["tm_forward_footprint"], p["tm_reverse_footprint"]]
                      for p in res["products"]) == eng["footprint_tm_c"], name
        assert res["n_advisories"] == eng["advisory_count"], name
        # ... and the engine still matches what pydna said at release time
        assert case["agreement"]["products_equal"] is True, name
        assert eng["lengths"] == case["oracle"]["lengths"], name
        assert eng["sequence_sha256"] == case["oracle"]["sequence_sha256"], name


def test_the_golden_tolerances_say_what_is_not_compared():
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["tolerances"]["amplicon_sequence"] == "exact"
    assert "different Tm model" in doc["tolerances"]["footprint_tm_c"]
    assert doc["generated_by"] == "tools/make_pcr_golden.py"


# ---------------------------------------------------------------- runtime cross-check
def test_the_runtime_crosscheck_agrees_with_pydna_on_the_tailed_example():
    pytest.importorskip("pydna")
    inputs = {"template": examples_data.pcr_template_fasta(),
              "primers": examples_data.pcr_tailed_primers_fasta()}
    res = pcr.TOOL.run(dict(BASE, template_circular=True), inputs)
    checks = crosscheck.pcr(res, inputs)
    assert checks and all(c["executed"] for c in checks)
    assert all(c["agree"] for c in checks)
    job = {"tool": "native.pcr", "status": "done", "params": dict(BASE, template_circular=True)}
    assert crosscheck.for_job(job, {"results": res}, inputs) == checks
