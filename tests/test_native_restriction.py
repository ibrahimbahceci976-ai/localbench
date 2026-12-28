"""native.restriction against Bio.Restriction (Biopython 1.85) as an executed oracle, plus the gel model.

The oracle is only used here, in the tests: the tool itself imports nothing but the standard library.
"""
import json
import random

import pytest
from Bio.Restriction import RestrictionBatch
from Bio.Seq import Seq

from localbench.fsutil import ROOT
from localbench.native import restriction as rx
from localbench.native.base import ToolError

NAMES = sorted(rx.ENZYMES)
RNG_SEED = 20261222
GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "restriction_biopython.json")
                    .read_text(encoding="utf-8"))


def oracle(seq: str, name: str, circular: bool) -> list[int]:
    enz = RestrictionBatch([name]).get(name)
    return sorted(enz.search(Seq(seq), linear=not circular))


def mine(seq: str, name: str, circular: bool) -> list[int]:
    return sorted(h["cut_top"] + 1 for h in rx.find_sites(seq, name, circular) if h["cuts"])


def concrete_site(name: str, rng: random.Random) -> str:
    return "".join(rng.choice(sorted(rx.IUPAC[c])) for c in rx.ENZYMES[name]["site"])


def random_dna(n: int, rng: random.Random) -> str:
    return "".join(rng.choice("ACGT") for _ in range(n))


def test_golden_provenance_covers_every_enzyme():
    assert GOLDEN["oracle"].startswith("Biopython") and GOLDEN["schema"] == "localbench.restriction-golden"
    assert GOLDEN["enzymes"] == NAMES
    assert len(GOLDEN["cases"]) == len(NAMES) * 6            # 3 sequences x linear/circular per enzyme


def test_matches_the_recorded_biopython_oracle():
    """The frozen oracle: this runs even where Biopython is not installed."""
    for case in GOLDEN["cases"]:
        seq = GOLDEN["sequences"][case["sequence"]]
        got = mine(seq, case["enzyme"], case["circular"])
        assert got == case["cuts"], (case["enzyme"], case["sequence"], case["circular"])


def test_enzyme_table_matches_biopython():
    assert len(NAMES) == 78
    for name in NAMES:
        enz = RestrictionBatch([name]).get(name)
        entry = rx.ENZYMES[name]
        assert str(enz.site).upper() == entry["site"], name
        assert enz.is_palindromic() == rx.is_palindromic(entry), name
        assert entry["type"] in ("II", "IIS")
        assert 0 <= entry["fcut"] and 0 <= entry["rcut"]


def test_cut_positions_match_biopython_on_random_sequences():
    rng = random.Random(RNG_SEED)
    checked = 0
    for name in NAMES:
        site = rx.ENZYMES[name]["site"]
        for circular in (False, True):
            for _ in range(4):
                n = rng.choice([200, 600, 1500])
                seq = random_dna(n, rng)
                for _ in range(3):                      # plant real sites so there is something to find
                    p = rng.randrange(0, n - len(site))
                    seq = seq[:p] + concrete_site(name, rng) + seq[p + len(site):]
                assert mine(seq, name, circular) == oracle(seq, name, circular), (name, circular, seq)
                checked += 1
    assert checked == len(NAMES) * 8


def test_sites_across_the_origin_match_biopython():
    """A site split by the origin must be found on a circular molecule and must not be found on a linear one."""
    rng = random.Random(RNG_SEED + 1)
    for name in NAMES:
        site = rx.ENZYMES[name]["site"]
        L = len(site)
        for shift in range(1, L):
            body = random_dna(120, rng)
            s = concrete_site(name, rng)
            head, tail = s[L - shift:], s[:L - shift]
            seq = head + body[len(head): 120 - len(tail)] + tail
            for circular in (False, True):
                assert mine(seq, name, circular) == oracle(seq, name, circular), (name, shift, circular)


def test_ambiguous_base_semantics_is_a_documented_superset():
    """We match when the subject symbol is certainly allowed by the site code (M matches M); Biopython matches
    character-wise with N-in-site as the only wildcard. Our hits are a superset, never the other way round."""
    rng = random.Random(RNG_SEED + 2)
    lenient = 0
    for name in NAMES:
        site = rx.ENZYMES[name]["site"]
        s = concrete_site(name, rng)
        for amb in "NRYWSKM":
            for i in range(len(site)):
                seq = random_dna(60, rng) + s[:i] + amb + s[i + 1:] + random_dna(60, rng)
                a, b = mine(seq, name, False), oracle(seq, name, False)
                assert set(b) <= set(a), (name, amb, i)
                if a != b:
                    assert site[i] not in "ACGTN", (name, amb, i)   # only where the site code is ambiguous
                    lenient += 1
    assert lenient > 0                                             # the difference is real and exercised
    # the concrete case from the module docstring: AccI GT'MK'AC with an M in the sequence
    seq = "AAAAGTMKACAAAA".replace("K", "G")
    assert mine(seq, "AccI", False) == [7] and oracle(seq, "AccI", False) == []


def test_known_digests():
    assert mine("AAAGAATTCAAA", "EcoRI", False) == [5]             # G^AATTC after 4 bases
    assert mine("AAACTGCAGAAA", "PstI", False) == [9]              # CTGCA^G
    assert mine("AAACCCGGGAAA", "SmaI", False) == [7]              # CCC^GGG, blunt
    assert mine("AAAGGTCTCNNNNNAAA".replace("N", "A"), "BsaI", False) == [11]   # GGTCTC(1/5), cuts outside
    assert mine("AAATTTGAGACCAAA", "BsaI", False) == [2]           # bottom-strand site: cuts to its left
    assert mine("TTGAGACCAAA", "BsaI", False) == []                # same site too close to the end: no cut
    for case in ("AAAGGTCTCAAAAAAAA", "AAATTTGAGACCAAA", "TTGAGACCAAA"):
        assert mine(case, "BsaI", False) == oracle(case, "BsaI", False)


def test_fragment_lengths_sum_to_the_molecule():
    rng = random.Random(RNG_SEED + 3)
    for circular in (False, True):
        for _ in range(20):
            seq = random_dna(rng.choice([300, 1200]), rng)
            res = rx.digest(seq, ["EcoRI", "HindIII", "BamHI", "AluI"], circular)
            assert sum(f["length"] for f in res["fragments"]) == len(seq)
            k = res["n_cuts"]
            assert res["n_fragments"] == (max(k, 1) if circular else k + 1)


def test_circular_fragment_wraps_the_origin():
    seq = "GAATTC" + "A" * 40 + "AAGCTT" + "C" * 40          # EcoRI at 1, HindIII at 47
    res = rx.digest(seq, ["EcoRI", "HindIII"], True)
    assert res["cuts"] == [2, 48]
    lengths = sorted(f["length"] for f in res["fragments"])
    assert lengths == [46, 46] and len(seq) == 92
    wrapped = [f for f in res["fragments"] if f["start"] > f["end"]]
    assert len(wrapped) == 1 and wrapped[0]["start"] == 48 and wrapped[0]["end"] == 1


def test_overhangs_and_fragment_ends():
    res = rx.digest("AAAAAGAATTCAAAAACCCGGGAAAAACTGCAGAAAAA", ["EcoRI", "SmaI", "PstI"], False)
    ends = {f["left_end"]["enzyme"]: f["left_end"] for f in res["fragments"] if f["left_end"]["enzyme"]}
    assert ends["EcoRI"]["overhang_seq"] == "AATT" and ends["EcoRI"]["end"] == "5' overhang"
    assert ends["SmaI"]["overhang_seq"] == "" and ends["SmaI"]["end"] == "blunt"
    assert ends["PstI"]["overhang_seq"] == "TGCA" and ends["PstI"]["end"] == "3' overhang"
    first, last = res["fragments"][0], res["fragments"][-1]
    assert first["left_end"]["end"] == "molecule end" and last["right_end"]["end"] == "molecule end"


def test_uncut_molecule_is_one_fragment():
    for circular in (False, True):
        res = rx.digest("A" * 500, ["EcoRI"], circular)
        assert res["n_cuts"] == 0 and res["n_fragments"] == 1
        assert res["fragments"][0]["length"] == 500
        assert res["fragments"][0]["form"] == ("circular" if circular else "linear")


def test_gel_is_log_linear_and_merges_co_migrating_bands():
    frags = [{"length": 5000, "form": "linear"}, {"length": 1000, "form": "linear"},
             {"length": 1005, "form": "linear"}, {"length": 200, "form": "linear"},
             {"length": 8, "form": "linear"}]
    gel = rx.gel_lanes(frags, "1kb", 20)
    assert gel["hidden_fragments"] == [8]
    rfs = [b["rf"] for b in gel["bands"]]
    assert rfs == sorted(rfs)                                   # longer fragment = smaller Rf = runs less far
    merged = [b for b in gel["bands"] if b["co_migrating"]]
    assert len(merged) == 1 and sorted(merged[0]["sizes"]) == [1000, 1005]
    assert merged[0]["label"] in ("1005 + 1000", "1000 + 1005")
    assert max(b["intensity"] for b in gel["bands"]) == 1.0
    assert len(gel["ladder_bands"]) == len(rx.LADDERS["1kb"])
    ladder_rf = [b["rf"] for b in gel["ladder_bands"]]
    assert ladder_rf == sorted(ladder_rf)
    assert rx.gel_lanes(frags, "none", 20)["ladder_sizes"] == []


def test_gel_band_intensity_is_mass_proportional():
    gel = rx.gel_lanes([{"length": 4000, "form": "linear"}, {"length": 1000, "form": "linear"}], "1kb", 20)
    heavy = next(b for b in gel["bands"] if b["sizes"] == [4000])
    light = next(b for b in gel["bands"] if b["sizes"] == [1000])
    assert heavy["intensity"] == 1.0 and light["intensity"] == pytest.approx(0.25)


def test_tool_contract_prepare_run_table_evidence():
    t = rx.TOOL
    seq = ">pTest\n" + "GAATTC" + "ACGT" * 60 + "AAGCTT" + "TTTT" * 30 + "\n"
    inputs, warnings = t.prepare({"enzymes": "EcoRI, HindIII"}, {"sequence": seq})
    res = t.run({"enzymes": "EcoRI, HindIII", "circular": True, "ladder": "1kb"}, inputs)
    assert res["name"] == "pTest" and res["circular"] is True
    assert res["n_cuts"] == 2 and res["n_fragments"] == 2
    assert sum(res["fragment_sizes"]) == res["length"]
    head, rows = t.table(res)
    assert head[:5] == ["fragment", "start", "end", "length_bp", "form"] and len(rows) == 2
    names = {e["name"] for e in t.evidence_results(res)}
    assert names == {"cut_positions", "fragments", "fragment_sizes"}
    env = t.envelope({"enzymes": "EcoRI, HindIII"}, res, warnings)
    assert env["tool"] == "native.restriction" and env["schema"] == "localbench.native-result"
    assert "Biopython" in " ".join(t.references) and t.validation["test"] == "tests/test_native_restriction.py"


def test_tool_is_deterministic():
    t = rx.TOOL
    seq = ">x\n" + "".join(random.Random(7).choice("ACGT") for _ in range(2000)) + "\n"
    inputs, _ = t.prepare({"enzymes": "EcoRI,BamHI,BsaI"}, {"sequence": seq})
    a = t.run({"enzymes": "EcoRI,BamHI,BsaI", "circular": True}, inputs)
    b = t.run({"enzymes": "EcoRI,BamHI,BsaI", "circular": True}, inputs)
    assert a == b


def test_warnings_are_reported():
    t = rx.TOOL
    _, w = t.prepare({"enzymes": "EcoRI"}, {"sequence": ">a\nACGTNNNNACGT\n"})
    assert any("ambiguous" in x for x in w)
    _, w = t.prepare({"enzymes": "EcoRI"}, {"sequence": ">a\nACGU\n>b\nACGT\n"})
    assert any("only the first" in x for x in w) and any("U read as T" in x for x in w)
    res = t.run({"enzymes": "BsaI", "circular": False}, {"sequence": ">a\nTTTGGTCTCTT\n"})
    assert any("outside the linear molecule" in x for x in res["warnings"])
    res = t.run({"enzymes": "EcoRI", "circular": True}, {"sequence": ">a\n" + "AC" * 100 + "\n"})
    assert any("uncut circular" in x for x in res["warnings"])


@pytest.mark.parametrize("params,inputs,code,field", [
    ({"enzymes": "EcoRI"}, {"sequence": ""}, "invalid_input", "sequence"),
    ({"enzymes": "EcoRI"}, {"sequence": ">a\nACGT#ACGT\n"}, "invalid_input", "sequence"),
    ({"enzymes": "NoSuchI"}, {"sequence": ">a\nACGTACGT\n"}, "invalid_parameter", "enzymes"),
    ({"enzymes": ""}, {"sequence": ">a\nACGTACGT\n"}, "invalid_parameter", "enzymes"),
    ({"enzymes": ",".join(sorted(rx.ENZYMES)[:21])}, {"sequence": ">a\nACGTACGT\n"}, "invalid_parameter", "enzymes"),
])
def test_bad_inputs(params, inputs, code, field):
    with pytest.raises(ToolError) as e:
        rx.TOOL.prepare(params, inputs)
    assert e.value.code == code and e.value.field == field


def test_enzyme_names_are_case_insensitive_and_deduplicated():
    assert rx.parse_enzymes("ecori, EcoRI , HINDIII") == ["EcoRI", "HindIII"]
    assert rx.parse_enzymes(["BamHI", "bamhi"]) == ["BamHI"]


def test_registered_as_a_native_tool():
    from localbench.native import registry
    assert "native.restriction" in registry.ids()
    spec = registry.describe("native.restriction")
    assert spec["backend"] == "python:localbench.native.restriction"
    assert [p["name"] for p in spec["params"]][:2] == ["sequence", "enzymes"]
    assert spec["interface"]["inputs"] == ["sequence"]
