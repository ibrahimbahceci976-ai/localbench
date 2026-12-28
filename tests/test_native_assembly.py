"""native.assembly: Gibson/HiFi ordering, Golden Gate overhang ordering, the risk records, and the frozen
pydna golden.

What is asserted here, and what is deliberately not:

* The *planted* answers of the synthetic examples (examples_data builds the fragments from known arms and
  known BsaI overhangs, so the product is known before the tool runs): the 855 bp Gibson circle, the 1992 bp
  Golden Gate circle, and the order and junctions of both.
* Agreement with pydna on the one quantity both sides compute the same way: which products are possible, as
  rotation- and strand-independent sequences. The frozen golden
  (``references/golden/native/assembly_pydna.json``) is replayed here; pydna is *not* imported by the replay,
  so the comparison also stands where pydna is absent.
* Every risk record is asserted on an input built to carry that risk, and the "no assembly" explanations are
  asserted to name the fragment at fault rather than to shrug.

No test here claims a construct will transform: this tool reports what fits, not what works.
"""
import hashlib
import json

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import assembly, examples_data
from localbench.native import restriction as rx
from localbench.native.base import ToolError

GOLDEN = ROOT / "references" / "golden" / "native" / "assembly_pydna.json"
GIBSON = {"method": "gibson", "product_topology": "circular", "min_overlap": 15,
          "fragments_circular": False, "allow_flip": True}
GG = {"method": "goldengate", "enzyme": "BsaI", "product_topology": "circular",
      "fragments_circular": False, "allow_flip": True}


def run(fragments, **params):
    cfg = dict(GIBSON)
    cfg.update(params)
    return assembly.TOOL.run(cfg, {"fragments": fragments})


def fasta(pairs):
    out = []
    for name, seq in pairs:
        body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
        out.append(f">{name}\n{body}\n")
    return "".join(out)


def ring(bodies, arm_nt, seed0):
    """n fragments whose ends share `arm_nt` bases, so they close exactly one circle in one order."""
    arms = [examples_data._clean_body(arm_nt, seed0 + i) for i in range(len(bodies))]
    return [(f"f{i + 1}", arms[i - 1] + body + arms[i]) for i, body in enumerate(bodies)]


def chain(bodies, arm_nt, seed0):
    """n fragments joined by n-1 arms and *not* closing: the first and last ends are free, so a linear
    product has exactly one order (a ring() pair would also join the other way round and give two)."""
    arms = [examples_data._clean_body(arm_nt, seed0 + i) for i in range(len(bodies) - 1)]
    out = []
    for i, body in enumerate(bodies):
        left = arms[i - 1] if i else ""
        right = arms[i] if i < len(arms) else ""
        out.append((f"f{i + 1}", left + body + right))
    return out


def canon(seq, circular):
    seq = seq.upper()
    if circular:
        both = []
        for s in (seq, rx.revcomp(seq)):
            both += [s[i:] + s[:i] for i in range(len(s))]
        return min(both)
    return min(seq, rx.revcomp(seq))


# ---------------------------------------------------------------- Gibson: the planted answers
def test_the_gibson_example_closes_exactly_one_circle():
    res = run(examples_data.gibson_fragments_fasta())
    assert res["method"] == "gibson" and res["n_fragments"] == 3
    assert res["n_assemblies"] == 1 and res["unique"] is True and res["clean"] is True
    p = res["product"]
    frag_lengths = [len(s) for _, s in examples_data.gibson_fragments()]
    assert p["length"] == sum(frag_lengths) - 3 * examples_data.GIBSON_ARM_NT == 855
    assert p["topology"] == "circular" and len(p["junctions"]) == 3
    assert [o["fragment"] for o in p["order"]] == ["F1", "F2", "F3"]
    assert [o["orientation"] for o in p["order"]] == ["+", "+", "+"]
    assert res["risks"] == [] and res["advisories"] == []
    for j in p["junctions"]:
        assert j["overlap"] == examples_data.GIBSON_ARM_NT and j["copies_in_product"] == 1
        assert j["tm_c"] is not None and 40.0 <= j["gc_percent"] <= 60.0


def test_the_gibson_product_is_the_fragments_joined_once_per_arm():
    """The circle must contain every body once and every arm once: an off-by-one in the overlap trimming
    would still give a plausible length, so the sequence itself is checked."""
    frags = examples_data.gibson_fragments()
    res = run(examples_data.gibson_fragments_fasta())
    seq = res["product"]["sequence"]
    doubled = seq + seq                                     # a circle has no start: search the doubled string
    for _, frag in frags:
        assert frag in doubled
    arm = frags[0][1][:examples_data.GIBSON_ARM_NT]
    assert doubled.count(arm) == 2                          # once per turn of the circle, i.e. exactly once


def test_a_two_fragment_linear_gibson_keeps_both_outer_ends():
    pairs = chain([examples_data._clean_body(200, 20261401),
                   examples_data._clean_body(240, 20261402)], 25, 20261410)
    res = run(fasta(pairs), product_topology="linear", allow_flip=False)
    assert res["n_assemblies"] == 1 and res["unique"] is True
    p = res["product"]
    assert p["topology"] == "linear" and len(p["junctions"]) == 1
    assert p["length"] == len(pairs[0][1]) + len(pairs[1][1]) - 25
    assert p["sequence"].startswith(pairs[0][1][:40]) and p["sequence"].endswith(pairs[1][1][-40:])


def test_an_arm_below_the_minimum_gives_no_assembly_and_names_the_fragment():
    pairs = chain([examples_data._clean_body(200, 20261403),
                   examples_data._clean_body(200, 20261404)], 10, 20261411)
    res = run(fasta(pairs), product_topology="linear", allow_flip=False, min_overlap=15)
    assert res["n_assemblies"] == 0 and res["product"] is None and res["clean"] is False
    assert any("en az 15 bp ortak uç paylaşmıyor" in a for a in res["advisories"])
    assert all(not e["downstream_partners"] for e in res["fragment_ends"])
    # the same fragments do assemble once the minimum is lowered to the arm that is really there
    assert run(fasta(pairs), product_topology="linear", allow_flip=False,
               min_overlap=10)["n_assemblies"] == 1


def test_a_short_arm_is_a_flagged_risk_not_a_refusal():
    pairs = chain([examples_data._clean_body(200, 20261405),
                   examples_data._clean_body(200, 20261406)], 12, 20261412)
    res = run(fasta(pairs), product_topology="linear", allow_flip=False, min_overlap=8)
    assert res["n_assemblies"] == 1 and res["clean"] is False
    short = [r for r in res["risks"] if r["kind"] == "short_overlap"]
    assert len(short) == 1 and short[0]["severity"] == "medium" and short[0]["detail"] == 12
    assert any("12 bp homoloji kolu kısa" in a for a in res["advisories"])


def test_two_junctions_sharing_one_arm_are_reported_as_swappable():
    """Three fragments whose arms are all the same block: the circle closes, but the parts can trade places,
    which is the failure a length check never sees."""
    arm = examples_data._clean_body(25, 20261413)
    bodies = [examples_data._clean_body(n, s) for n, s in ((200, 20261414), (210, 20261415), (220, 20261416))]
    pairs = [(f"f{i + 1}", arm + b + arm) for i, b in enumerate(bodies)]
    res = run(fasta(pairs))
    assert res["n_assemblies"] >= 1
    kinds = {r["kind"] for r in res["risks"]}
    assert "identical_overlaps" in kinds
    assert any(r["severity"] == "high" for r in res["risks"])
    assert any("aynı homoloji kolunu" in a for a in res["advisories"])


def test_an_arm_that_repeats_inside_the_product_is_flagged():
    arm = examples_data._clean_body(25, 20261417)
    body1 = examples_data._clean_body(120, 20261418) + arm + examples_data._clean_body(120, 20261419)
    other = examples_data._clean_body(25, 20261420)
    pairs = [("f1", other + body1 + arm), ("f2", arm + examples_data._clean_body(200, 20261421) + other)]
    res = run(fasta(pairs), allow_flip=False)
    assert res["n_assemblies"] == 1
    rep = [r for r in res["risks"] if r["kind"] == "repeated_overlap"]
    assert rep and rep[0]["severity"] == "high" and rep[0]["detail"] >= 2
    assert any("kez geçiyor" in a for a in res["advisories"])


def test_allow_flip_is_what_lets_a_reverse_complemented_fragment_join():
    pairs = ring([examples_data._clean_body(200, 20261422),
                  examples_data._clean_body(220, 20261423),
                  examples_data._clean_body(180, 20261424)], 25, 20261425)
    flipped = [pairs[0], (pairs[1][0], rx.revcomp(pairs[1][1])), pairs[2]]
    assert run(fasta(flipped), allow_flip=False)["n_assemblies"] == 0
    res = run(fasta(flipped), allow_flip=True)
    assert res["n_assemblies"] == 1
    assert [o["orientation"] for o in res["product"]["order"]] == ["+", "-", "+"]
    assert res["product"]["length"] == run(fasta(pairs), allow_flip=False)["product"]["length"]


# ---------------------------------------------------------------- Golden Gate: the planted answers
def test_the_golden_gate_example_closes_one_circle_with_the_designed_overhangs():
    res = assembly.TOOL.run(dict(GG), {"fragments": examples_data.goldengate_fragments_fasta()})
    assert res["method"] == "goldengate" and res["n_assemblies"] == 1 and res["unique"] is True
    p = res["product"]
    assert p["length"] == 1992 and p["topology"] == "circular"
    assert p["remaining_sites"] == 0                        # the sites are cut away: a one-pot digest-ligation
    assert sorted(j["overhang_seq"] for j in p["junctions"]) == sorted(examples_data.GG_OVERHANGS)
    assert all(j["ok"] and j["upstream_enzyme"] == "BsaI" for j in p["junctions"])
    assert all(not j["regenerates"] for j in p["junctions"])
    assert res["risks"] == [] and res["clean"] is True
    assert [o["fragment"] for o in p["order"]] == ["F1", "F2", "F3"]
    # the middle piece of each digest (piece 2 of 3) is the part, and the id says which input it came from
    assert [o["part"] for o in p["order"]] == ["F1.2", "F2.2", "F3.2"]


def test_every_golden_gate_input_yields_exactly_one_usable_part():
    res = assembly.TOOL.run(dict(GG), {"fragments": examples_data.goldengate_fragments_fasta()})
    assert [d["sites"] for d in res["digest"]] == [2, 2, 2]
    assert all(d["usable"] and len(d["parts"]) == 1 and d["reason"] == "" for d in res["digest"])
    assert [p["id"] for p in res["parts"]] == ["F1.2", "F2.2", "F3.2"]
    assert all(p["id"].startswith(p["source"] + ".") for p in res["parts"])
    assert all(p["left_end"] == "5' overhang" and p["right_end"] == "5' overhang" for p in res["parts"])
    # the part ids carry the input they came from: without that the junction report names the wrong piece
    assert {p["source"] for p in res["parts"]} == {"F1", "F2", "F3"}
    assert sum(p["length"] for p in res["parts"]) == res["product"]["length"]


def test_an_enzyme_that_does_not_cut_is_explained_per_fragment():
    pairs = ring([examples_data._clean_body(300, 20261426),
                  examples_data._clean_body(300, 20261427),
                  examples_data._clean_body(300, 20261428)], 25, 20261429)
    res = assembly.TOOL.run(dict(GG), {"fragments": fasta(pairs)})
    assert res["n_assemblies"] == 0 and res["product"] is None
    assert all(d["sites"] == 0 and not d["usable"] for d in res["digest"])
    assert all("does not cut" in d["reason"] for d in res["digest"])
    assert sum(1 for a in res["advisories"] if "does not cut" in a) == 3
    assert any("girdiler doğrusal kabul edildi" in a for a in res["advisories"])


def test_a_duplicated_overhang_is_flagged_as_swappable():
    """Two parts offering the same overhang: more than one circle is possible, and the tool says so instead
    of picking one."""
    bodies = [examples_data._clean_body(n, s) for n, s in ((300, 20261430), (300, 20261431),
                                                           (300, 20261432))]
    ohs = ("CGCT", "GGAG", "GGAG")                           # the second and third share an overhang
    pad = examples_data.GG_PAD
    pairs = []
    for i, b in enumerate(bodies):
        left, right = ohs[i], ohs[(i + 1) % 3]
        pairs.append((f"gg{i + 1}", pad + "GGTCTCA" + left + b + right + "TGAGACC" + pad))
    res = assembly.TOOL.run(dict(GG), {"fragments": fasta(pairs)})
    kinds = {r["kind"] for r in res["risks"]}
    assert res["n_assemblies"] >= 1
    assert "duplicate_overhang" in kinds or "not_unique" in kinds
    assert res["clean"] is False and res["advisories"]


def test_an_undomesticated_site_splits_the_part_and_no_circle_closes():
    """An extra BsaI site inside a body is cut too: that input yields two half-parts instead of one, no ring
    closes, and the tool says the overhangs do not form a ring instead of inventing an order."""
    inner = "GGTCTCAAAAA"                                   # an undomesticated site inside the part
    bodies = [examples_data._clean_body(n, s) for n, s in ((300, 20261433), (300, 20261434),
                                                           (300, 20261435))]
    bodies[1] = bodies[1][:100] + inner + bodies[1][100 + len(inner):]
    pad = examples_data.GG_PAD
    pairs = []
    for i, b in enumerate(bodies):
        left, right = examples_data.GG_OVERHANGS[i], examples_data.GG_OVERHANGS[(i + 1) % 3]
        pairs.append((f"gg{i + 1}", pad + "GGTCTCA" + left + b + right + "TGAGACC" + pad))
    res = assembly.TOOL.run(dict(GG), {"fragments": fasta(pairs)})
    spoiled = res["digest"][1]
    assert spoiled["sites"] == 3 and len(spoiled["parts"]) == 2         # one part became two half-parts
    assert res["n_assemblies"] == 0 and res["product"] is None and res["clean"] is False
    assert any("çıkıntılar bir halka kurmuyor" in a for a in res["advisories"])


def test_every_risk_kind_has_a_sentence_and_a_severity():
    """``advise`` must be able to speak about every risk the engine can record: a new risk kind without a
    sentence would be silently dropped from the panel and from the report."""
    kinds = sorted(assembly._RISK_TR)
    assert kinds, "no risk sentences registered"
    for kind in kinds:
        text = assembly._RISK_TR[kind]("XXXX")
        assert isinstance(text, str) and text.strip()
    res = {"risks": [{"kind": k, "severity": "high", "detail": "XXXX",
                      "junction": "F1->F2"} for k in kinds],
           "assemblies": [{"length": 1}], "truncated": False}
    lines = assembly.advise(res, dict(GG))
    assert len(lines) == len(kinds) and all(line.startswith("F1->F2: ") for line in lines)


def test_a_palindromic_overhang_is_flagged_as_reversible():
    bodies = [examples_data._clean_body(n, s) for n, s in ((300, 20261436), (300, 20261437))]
    ohs = ("AATT", "GGCC")                                  # both read the same on the other strand
    pad = examples_data.GG_PAD
    pairs = [(f"gg{i + 1}", pad + "GGTCTCA" + ohs[i] + b + ohs[(i + 1) % 2] + "TGAGACC" + pad)
             for i, b in enumerate(bodies)]
    res = assembly.TOOL.run(dict(GG), {"fragments": fasta(pairs)})
    if res["n_assemblies"]:
        assert any(r["kind"] == "palindromic_overhang" for r in res["risks"])
        assert any("kendi tersine tümleyeni" in a for a in res["advisories"])


# ---------------------------------------------------------------- input validation
@pytest.mark.parametrize("text,code,needle", [
    ("", "invalid_input", "is required"),
    ("ACGT" * 20, "invalid_input", "FASTA records"),
    (">bir\n" + "ACGT" * 20 + "\n", "invalid_input", "at least two fragments"),
    (">a\n\n>b\n" + "ACGT" * 20 + "\n", "invalid_input", "is empty"),
    (">a\nACGTZZ" + "ACGT" * 20 + "\n>b\n" + "ACGT" * 20 + "\n", "invalid_input", "invalid characters"),
    (">a\nACGTACGT\n>b\n" + "ACGT" * 20 + "\n", "invalid_input", "at least 20"),
])
def test_bad_fragment_input_is_refused_with_the_field_named(text, code, needle):
    with pytest.raises(ToolError) as e:
        run(text)
    assert e.value.code == code and e.value.field == "fragments" and needle in e.value.message


def test_more_than_twelve_fragments_is_refused():
    pairs = [(f"f{i}", examples_data._clean_body(100, 20261440 + i)) for i in range(assembly.MAX_PARTS + 1)]
    with pytest.raises(ToolError) as e:
        run(fasta(pairs))
    assert e.value.code == "resource" and "at most 12" in e.value.message


@pytest.mark.parametrize("params,field,needle", [
    ({"method": "golden-gate"}, "method", "must be 'gibson' or 'goldengate'"),
    ({"product_topology": "round"}, "product_topology", "must be 'circular' or 'linear'"),
    ({"min_overlap": 7}, "min_overlap", "between 8 and 200"),
    ({"min_overlap": 201}, "min_overlap", "between 8 and 200"),
    ({"min_overlap": "on beş"}, "min_overlap", "whole number"),
    ({"method": "goldengate", "enzyme": "EcoRI"}, "enzyme", "not a Type IIS enzyme"),
    ({"method": "goldengate", "enzyme": "NotAnEnzyme"}, "enzyme", "unknown enzyme"),
])
def test_bad_parameters_are_refused(params, field, needle):
    with pytest.raises(ToolError) as e:
        run(examples_data.gibson_fragments_fasta(), **params)
    assert e.value.code == "invalid_parameter" and e.value.field == field and needle in e.value.message


def test_a_single_bare_sequence_is_never_an_assembly():
    with pytest.raises(ToolError) as e:
        assembly.parse_fragments(">tek\n" + examples_data._clean_body(300, 20261441) + "\n")
    assert "at least two fragments" in e.value.message


# ---------------------------------------------------------------- tool contract
def test_prepare_warns_about_short_fragments_and_ambiguous_bases():
    body = examples_data._clean_body(200, 20261442)
    arm = examples_data._clean_body(25, 20261443)
    pairs = [("kisa", arm + body[:10] + arm), ("belirsiz", arm + body[:100] + "N" + arm)]
    _, warnings = assembly.TOOL.prepare(dict(GIBSON, min_overlap=40), {"fragments": fasta(pairs)})
    assert any("shorter than two homology arms" in w for w in warnings)
    assert any("ambiguous base" in w and "belirsiz" in w for w in warnings)


def test_the_result_carries_the_documented_keys_files_table_and_evidence():
    inputs = {"fragments": examples_data.gibson_fragments_fasta()}
    res = assembly.TOOL.run(dict(GIBSON), inputs)
    assert {"method", "topology", "fragments", "n_fragments", "assemblies", "n_assemblies", "product",
            "unique", "conditions", "truncated", "risks", "advisories", "n_advisories", "clean",
            "warnings", "fragment_ends"} <= set(res)
    assert "enzyme" not in res["conditions"] and res["conditions"]["min_overlap"] == 15

    files = assembly.TOOL.files(dict(GIBSON), inputs, res)
    assert sorted(files) == ["assembly.fasta", "junctions.txt"]
    assert files["assembly.fasta"].startswith(">A1 gibson 855 bp circular ")
    assert "".join(files["assembly.fasta"].split("\n")[1:]) == res["product"]["sequence"]
    assert "no risk flagged" in files["junctions.txt"]

    head, rows = assembly.TOOL.table(res)
    assert head[:3] == ["assembly", "length_bp", "topology"] and len(rows) == 3     # one row per junction
    assert [e["name"] for e in assembly.TOOL.evidence_results(res)] == \
           ["assemblies", "product_length", "junctions", "risks"]
    assert assembly.TOOL.estimate_mem_mb(inputs) > 64.0


def test_the_golden_gate_result_carries_the_enzyme_specific_keys_and_the_fidelity_warning():
    inputs = {"fragments": examples_data.goldengate_fragments_fasta()}
    res = assembly.TOOL.run(dict(GG), inputs)
    assert {"digest", "parts"} <= set(res) and "fragment_ends" not in res
    assert res["conditions"]["enzyme"] == "BsaI" and "min_overlap" not in res["conditions"]
    assert any("fidelity" in w and "not bundled" in w for w in res["warnings"])
    rep = assembly.TOOL.files(dict(GG), inputs, res)["junctions.txt"]
    assert "overhang" in rep and "BsaI/BsaI" in rep


def test_the_spec_declares_the_golden_and_the_honest_status():
    spec = assembly.TOOL.spec
    assert spec.id == "native.assembly" and spec.backend == "python:localbench.native.assembly"
    assert {p.name for p in spec.params} == {"fragments", "method", "product_topology", "min_overlap",
                                             "enzyme", "fragments_circular", "allow_flip", "na_mm"}
    assert (ROOT / assembly.TOOL.validation["golden"]).exists()
    assert "not bundled" in spec.status["fidelity"] and "not modelled" in spec.status["efficiency"]
    assert "exact terminal match only" in spec.status["homology"]
    # the T4 fidelity paper is cited, and the citation itself says the matrices are not shipped
    assert any("Potapov" in r and "NOT bundled" in r for r in assembly.TOOL.references)


def test_the_limitations_are_published_with_the_evidence():
    lims = evidence.NATIVE_LIMITATIONS["native.assembly"]
    assert len(lims) == 6
    joined = " ".join(lims).lower()
    for needle in ("base for base", "no reaction model", "fidelity", "methylation", "12 fragments", "pydna"):
        assert needle in joined


# ---------------------------------------------------------------- the frozen golden (no pydna import here)
def test_the_frozen_pydna_golden_still_describes_this_engine():
    """Replays every golden case through the engine and compares it with the recorded engine *and* pydna
    answer, including the rotation-independent product hash."""
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["schema"] == "localbench.assembly-golden" and doc["schema_version"] == 1
    assert doc["oracle"]["name"] == "pydna" and doc["summary"]["disagreements"] == []
    assert doc["summary"]["cases"] == len(doc["cases"]) >= 6
    assert doc["summary"]["engine_version"] == assembly.TOOL.spec.version
    methods = {c["params"]["method"] for c in doc["cases"]}
    assert methods == {"gibson", "goldengate"}                  # both planners are pinned, not just one
    for case in doc["cases"]:
        name = case["name"]
        res = assembly.TOOL.run(case["params"], {"fragments": case["fragments"]})
        eng = case["engine"]
        circular = res["topology"] == "circular"
        assert res["n_fragments"] == eng["n_fragments"], name
        assert res["n_assemblies"] == eng["n_assemblies"], name
        assert res["unique"] == eng["unique"] and res["clean"] == eng["clean"], name
        assert sorted(a["length"] for a in res["assemblies"]) == eng["lengths"], name
        assert sorted(hashlib.sha256(canon(a["sequence"], circular).encode("ascii")).hexdigest()
                      for a in res["assemblies"]) == eng["canonical_sha256"], name
        p = res["product"]
        assert [f"{o['name']}({o['orientation']})" for o in (p or {}).get("order", [])] == eng["order"], name
        assert [{"upstream": j["upstream"], "downstream": j["downstream"],
                 "overlap_seq": j.get("overlap_seq"), "overhang_seq": j.get("overhang_seq")}
                for j in (p or {}).get("junctions", [])] == eng["junctions"], name
        assert (p or {}).get("remaining_sites") == eng["remaining_sites"], name
        assert [[r["kind"], r["severity"]] for r in res["risks"]] == eng["risks"], name
        assert res["n_advisories"] == eng["advisory_count"], name
        # ... and the engine still matches what pydna said at release time
        assert case["agreement"]["products_equal"] is True, name
        assert eng["lengths"] == case["oracle"]["lengths"], name
        assert eng["canonical_sha256"] == case["oracle"]["canonical_sha256"], name


def test_the_golden_says_what_is_not_compared():
    doc = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert doc["generated_by"] == "tools/make_assembly_golden.py"
    assert doc["tolerances"]


# ---------------------------------------------------------------- runtime cross-check
@pytest.mark.parametrize("params,fragments", [
    (GIBSON, "gibson"),
    (GG, "goldengate"),
])
def test_the_runtime_crosscheck_agrees_with_pydna_on_both_examples(params, fragments):
    pytest.importorskip("pydna")
    text = (examples_data.gibson_fragments_fasta() if fragments == "gibson"
            else examples_data.goldengate_fragments_fasta())
    inputs = {"fragments": text}
    res = assembly.TOOL.run(dict(params), inputs)
    checks = crosscheck.assembly(res, inputs)
    assert checks and all(c["executed"] for c in checks)
    assert all(c["agree"] for c in checks)
    job = {"tool": "native.assembly", "status": "done", "params": dict(params)}
    assert crosscheck.for_job(job, {"results": res}, inputs) == checks
