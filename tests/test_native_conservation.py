"""native.conservation against Jalview 2.11.5.3 (executed oracle, references/golden/native/conservation_jalview.json)."""
import json

import pytest

from localbench.fsutil import ROOT
from localbench.native import conservation as cv
from localbench.native.base import ToolError
from localbench.native.examples_data import ALIGNMENT

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "conservation_jalview.json").read_text(encoding="utf-8"))
RESEARCH_TEN = ["identical", "hydrophobic-mix", "charged-mix", "gaps-below-cut", "gaps-above-cut", "lowercase",
                "ragged-lengths", "nonstandard-X-B", "many-seqs-thresh", "dot-gaps"]


def test_golden_provenance():
    assert GOLDEN["oracle"] == "Jalview 2.11.5.3" and len(GOLDEN["oracle_jar_sha256"]) == 64
    assert len(GOLDEN["cases"]) >= 100


def test_the_ten_research_cases_are_preserved():
    names = [c["name"] for c in GOLDEN["cases"]]
    assert all(n in names for n in RESEARCH_TEN)


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["name"] for c in GOLDEN["cases"]])
def test_matches_jalview(case):
    assert cv.consensus_symbols(case["sequences"], case["max_gap_pct"]) == case["jalview"]


def test_property_table_is_the_ten_amas_properties():
    assert cv.PROPERTY_NAMES == ["hydrophobic", "polar", "small", "positive", "negative", "charged", "aromatic",
                                 "aliphatic", "tiny", "proline"]
    for table in cv.PROPERTIES.values():
        assert table["-"] == 1 and set(table) >= set("ACDEFGHIKLMNPQRSTVWY")
    # spot checks from Taylor (1986) / Livingstone & Barton (1993)
    assert cv.PROPERTIES["aromatic"]["W"] == 1 and cv.PROPERTIES["aliphatic"]["I"] == 1
    assert cv.PROPERTIES["positive"]["K"] == 1 and cv.PROPERTIES["negative"]["K"] == 0
    assert cv.PROPERTIES["proline"]["P"] == 1 and sum(cv.PROPERTIES["proline"][a] for a in "ACDEFGHIKLMNQRSTVWY") == 0


def test_column_details_are_consistent_with_symbols():
    cols = cv.column_scores([l for l in ALIGNMENT.splitlines() if not l.startswith(">")])
    for c in cols:
        if c["symbol"] == "-":
            assert c["score"] is None and c["conserved_properties"] == {}
        else:
            assert c["score"] == len(c["conserved_properties"])
            assert c["symbol"] == (str(c["score"]) if c["score"] < 10 else ("*" if c["identical"] else "+"))
    assert cols[0]["symbol"] == "*" and cols[0]["identical"]           # M in every sequence


def test_gap_threshold_is_strict():
    # 1 gap of 4 = 25 %: scored only when max_gap_pct > 25
    assert cv.consensus_symbols(["A-", "AK", "AK", "AK"], 25)[1] == "-"
    assert cv.consensus_symbols(["A-", "AK", "AK", "AK"], 26)[1] != "-"


def test_tool_prepare_run_and_table():
    t = cv.TOOL
    inputs, warn = t.prepare({}, {"alignment": ALIGNMENT})
    res = t.run({"max_gap_pct": 25}, inputs)
    assert res["n_sequences"] == 5 and res["n_columns"] == 16 and len(res["symbols"]) == 16
    head, rows = t.table(res)
    assert len(rows) == 16 and head[:3] == ["column", "symbol", "score"]
    assert {r["name"] for r in t.evidence_results(res)} >= {"consensus_symbols", "mean_score"}


@pytest.mark.parametrize("text,code", [
    ("", "invalid_input"),
    ("MKV\n", "invalid_input"),                       # not FASTA
    (">a\nMK1V\n>b\n\n", "invalid_input"),             # empty record
    (">a\nMK#V\n", "invalid_input"),                  # invalid character
])
def test_bad_alignments(text, code):
    with pytest.raises(ToolError) as e:
        cv.TOOL.prepare({}, {"alignment": text})
    assert e.value.code == code and e.value.field == "alignment"


def test_warnings_for_ragged_and_ambiguous():
    _, w = cv.parse_alignment(">a\nMKB\n>b\nMK\n")
    assert any("different lengths" in x for x in w) and any("ambiguous" in x for x in w)
