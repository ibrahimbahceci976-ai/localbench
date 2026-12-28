"""native.accession: identifier rules, the no-network download plan, record verification, the golden.

What is asserted here, and what is deliberately not
---------------------------------------------------
This tool is the one place in LocalBench where a user is handed a public address. It must therefore be
checked twice over: once for what it computes, and once for what it refuses to do.

* **No request, ever.** The hard requirement is that neither the tool nor anything it imports opens a
  socket. ``test_no_network_client_is_imported_or_reachable`` reads the module source for any HTTP client
  and any call that could issue a request, and a run is executed with ``socket.socket`` replaced by a
  landmine: any attempt to open one fails the test. The URLs are strings, and strings only.
* **Published rules, not the engine's opinion.** The 25 identifier expectations in the golden were written
  by hand from the NCBI/RefSeq, INSDC, UniProtKB and RCSB documentation (``tools/make_accession_golden.py``),
  not read back from ``classify``; a change to a pattern that breaks a published rule fails here.
* **Format validity is not existence.** ``NM_123456.1`` fits the rule and almost certainly identifies
  nothing. The tool must never claim a record exists, and the limitation list must say so; both are
  asserted.
* **Ambiguity is reported, not guessed.** ``P04637`` fits both the UniProtKB and the INSDC nucleotide
  pattern. Without a network there is no way to decide, so the tool must flag it and produce a plan for
  *each* candidate. A FASTA prefix (``sp|``) must resolve it.
* **The record is verified against itself and against the request.** A supplied record's accession,
  version, length and its own integrity claims (UniProt CRC64, LOCUS length) are recomputed; a version the
  user did not ask for, a record nobody asked for and an edited sequence must each raise their own flag.
* **The frozen golden** (``references/golden/native/accession_records.json``): 25 identifier
  classifications and 3 record sets whose fields and CRC64 values were checked against Biopython 1.85
  (``Bio.SeqIO`` 'genbank'/'swiss'/'fasta' and ``Bio.SeqUtils.CheckSum.crc64``) at generation time. The
  replay runs without Biopython: the engine must reproduce the frozen numbers on the same bytes.

The fixtures are synthetic. Their accession numbers obey the published rules so the classifier can be
exercised; nothing here claims anything about a real database entry that may carry the same number.
"""
import hashlib
import json
import re
import socket

import pytest

from localbench import crosscheck, evidence
from localbench.fsutil import ROOT
from localbench.native import accession
from localbench.native.base import ToolError

GOLDEN = ROOT / "references" / "golden" / "native" / "accession_records.json"
FIXTURES = ROOT / "tests" / "fixtures"


def golden():
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def run(accessions, record="", **params):
    p = {"accessions": accessions}
    p.update(params)
    return accession.TOOL.run(p, {"record": record} if record else {})


# ---------------------------------------------------------------- the no-network guarantee
def test_no_network_client_is_imported_or_reachable():
    src = (ROOT / "engine" / "localbench" / "native" / "accession.py").read_text(encoding="utf-8")
    # No client library, no socket, no subprocess that could fetch
    for needle in ("import requests", "import httpx", "import socket", "urllib.request", "urlopen",
                   "http.client", "ftplib", "subprocess", "webbrowser"):
        assert needle not in src, f"{needle} must not appear in a tool that never contacts anything"
    # The addresses are formatted into strings and never handed to a caller
    assert "https://" in src, "the official addresses are written as text"
    # no call shape that could fetch: the addresses are only ever formatted into f-strings
    assert not re.search(r"\b(urlopen|urlretrieve|create_connection|getaddrinfo|Session|HTTPSConnection)"
                         r"\s*\(", src)
    assert accession.TOOL.spec.status["network"].startswith("none")


def test_a_run_cannot_open_a_socket(monkeypatch):
    """Belt and braces: even if a future edit imported a client, the run must not reach the network."""
    class Landmine(socket.socket):
        def __init__(self, *a, **k):
            raise AssertionError("native.accession attempted to open a socket")

    monkeypatch.setattr(socket, "socket", Landmine)
    monkeypatch.setattr(socket, "create_connection",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("connection attempted")))
    res = run("NM_000546.6 P04637 1TUP", fixture("accession_genbank.gb"))
    assert res["network"].startswith("none:")
    assert res["summary"]["n_requested"] == 3


def test_the_plan_is_text_and_names_each_provider_policy():
    res = run("NM_000546.6 P04637 1TUP")
    plans = [p for e in res["requested"] for p in e["fetch"]]
    assert plans, "every valid accession gets at least one plan"
    for p in plans:
        assert p["download_url"].startswith("https://")
        assert p["command"].startswith("curl ")
        assert p["policy"], "each provider's usage policy travels with its address"
        assert p["filename"] and "/" not in p["filename"]
    providers = {p["provider"] for p in plans}
    assert providers == {"NCBI E-utilities", "UniProt REST", "RCSB dosya sunucusu"}
    # The NCBI policy is the reason the tool stops at text: tool=/email= are deliberately left out.
    ncbi = next(p for p in plans if p["provider"] == "NCBI E-utilities")
    assert "tool=" in ncbi["policy"] and "email=" in ncbi["policy"]
    assert "tool=" not in ncbi["download_url"] and "email=" not in ncbi["download_url"]


# ---------------------------------------------------------------- identifier rules
def test_the_frozen_classification_matches_the_published_rules():
    doc = golden()
    assert doc["schema"] == "localbench.accession-golden"
    assert doc["tool"] == "native.accession" and doc["disagreements"] == []
    assert len(doc["classification"]) == 25
    for case in doc["classification"]:
        entry = accession.classify(case["identifier"])
        keys = [c["key"] for c in entry["candidates"]]
        assert keys == case["databases"], case["identifier"]
        assert entry["base"] == case["base"], case["identifier"]
        assert entry["version"] == case["version"], case["identifier"]
        assert entry["ambiguous"] == case["ambiguous"], case["identifier"]
        if case["databases"]:
            assert entry["valid"] is True
            # the golden's rule text is the hand-written published rule, not the engine's wording:
            # it documents *why* the expectation is what it is and is never read back from the engine
            assert case["rule"] and case["rule"] != accession._PATTERN_INDEX[case["databases"][0]][5]
        else:
            assert entry["valid"] is False and entry["reason"]


def test_format_validity_is_never_claimed_to_be_existence():
    res = run("NM_123456.1")
    entry = res["requested"][0]
    assert entry["valid"] is True and entry["database"] == "refseq-nucleotide"
    # nothing in the result may assert the record is there
    blob = json.dumps(res, ensure_ascii=False).lower()
    for claim in ("kayıt bulundu", "kayıt var", "mevcut", "exists"):
        assert claim not in blob
    assert res["summary"]["n_records"] == 0
    limits = evidence.NATIVE_LIMITATIONS["native.accession"]
    assert any("Format validity is not existence" in x for x in limits), limits


def test_an_ambiguous_accession_is_flagged_and_planned_for_every_candidate():
    res = run("P04637")
    entry = res["requested"][0]
    assert entry["ambiguous"] is True
    assert [c["key"] for c in entry["candidates"]] == ["uniprot", "insdc-nucleotide"]
    assert len(entry["fetch"]) == 2, "one address per candidate: the user decides, not the tool"
    assert {r["type"] for r in res["risks"]} >= {"ambiguous_database"}
    # the primary reading is UniProtKB, which is what P04637 is in practice
    assert entry["database"] == "uniprot"


def test_a_fasta_prefix_resolves_the_ambiguity_it_vouches_for():
    res = run("sp|P04637|P53_HUMAN")
    entry = res["requested"][0]
    assert entry["accession"] == "P04637"
    assert entry["ambiguous"] is False and entry["database"] == "uniprot"
    assert any("ön ek" in n for n in entry["notes"])


def test_forcing_a_database_that_cannot_fit_is_refused_with_the_rule():
    res = run("P04637", database="pdb")
    entry = res["requested"][0]
    assert entry["valid"] is False and entry["candidates"] == []
    assert "PDB" in entry["reason"] and accession._PATTERN_INDEX["pdb"][5] in entry["reason"]


def test_a_versionless_accession_is_called_out_as_irreproducible():
    res = run("NM_000546")
    assert any(n.startswith("sürüm numarası yok") for n in res["requested"][0]["notes"])
    assert {r["type"] for r in res["risks"]} >= {"missing_version"}


def test_an_unknown_string_is_rejected_without_guessing():
    # 'zzz' has no digits and 'A1' is far too short for any published format; a string such as
    # 'HELLO_WORLD' is *not* used here because it is a legal UniProtKB entry-name shape.
    res = run("zzz A1")
    assert res["summary"]["n_valid"] == 0 and res["summary"]["n_unrecognised"] == 2
    for e in res["requested"]:
        assert e["candidates"] == [] and e["fetch"] == []
        # the refusal must admit that the rule list can lag behind the databases
        assert "yeni biçim" in e["reason"]


# ---------------------------------------------------------------- refusals
@pytest.mark.parametrize("params,code,field", [
    ({"accessions": ""}, "invalid_input", "accessions"),
    ({"accessions": "   "}, "invalid_input", "accessions"),
    ({"accessions": "A" * 41}, "invalid_input", "accessions"),
    ({"accessions": " ".join(["NM_000546.6"] * 51)}, "resource", "accessions"),
    ({"accessions": "NM_000546.6", "database": "nope"}, "invalid_parameter", "database"),
    ({"accessions": "NM_000546.6", "fetch_format": "nope"}, "invalid_parameter", "fetch_format"),
    ({"accessions": "NM_000546.6", "strict_version": "maybe"}, "invalid_parameter", "strict_version"),
])
def test_bad_input_is_refused_with_the_documented_code_and_field(params, code, field):
    with pytest.raises(ToolError) as exc:
        accession.TOOL.run(params, {})
    assert exc.value.code == code and exc.value.field == field


def test_an_oversized_record_is_refused_before_parsing():
    with pytest.raises(ToolError) as exc:
        run("NM_000546.6", "x" * (accession.MAX_RECORD_CHARS + 1))
    assert exc.value.code == "resource" and exc.value.field == "record"


# ---------------------------------------------------------------- record parsing & verification
def test_the_frozen_record_sets_are_replayed_without_biopython():
    doc = golden()
    assert doc["biopython_version"] and len(doc["record_sets"]) == 3
    for case in doc["record_sets"]:
        text = fixture(case["fixture"])
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == case["sha256"], case["fixture"]
        assert len(text) == case["characters"]
        kind, records, notes, errors = accession.parse_record(text)
        assert kind == case["format"] and errors == []
        assert len(records) == len(case["records"]), case["fixture"]
        for got, want in zip(records, case["records"]):
            assert got["accession"] == want["accession"]
            assert got["accessions"] == want["accessions"]
            assert got["version"] == want["version"]
            assert got["name"] == want["name"]
            assert got["description"] == want["description"]
            assert got["organism"] == want["organism"]
            assert got["molecule"] == want["molecule"]
            assert len(got["sequence"]) == want["length"] == want["biopython_length"]
            assert got["declared_length"] == want["declared_length"]
            assert got["declared_crc64"] == want["declared_crc64"]
            # the engine's own CRC64 reproduces both the frozen value and Biopython's
            assert accession.crc64(got["sequence"]) == want["crc64"] == want["biopython_crc64"]
            digest = hashlib.sha256(got["sequence"].encode("ascii", "replace")).hexdigest()
            assert digest == want["sequence_sha256"]


def test_a_record_that_contradicts_its_own_checksum_is_flagged():
    text = fixture("accession_uniprot.txt")
    # change one residue without touching the declared CRC64: the file now lies about itself
    broken = re.sub(r"(?m)^(     )([A-Z])", lambda m: m.group(1) + ("A" if m.group(2) != "A" else "C"),
                    text, count=1)
    assert broken != text
    res = run("P99999", broken)
    kinds = {r["type"] for r in res["risks"]}
    assert "checksum_mismatch" in kinds
    integrity = res["provenance"]["records"][0]["integrity"]
    assert integrity["agree"] is False
    crc = next(c for c in integrity["checks"] if c["name"] == "crc64")
    assert crc["declared"] != crc["computed"]


def test_a_version_the_user_did_not_ask_for_is_a_mismatch_or_a_warning():
    text = fixture("accession_genbank.gb")
    strict = run("NM_999999.2", text)
    m = next(x for x in strict["matches"] if x["accession"] == "NM_999999.2")
    assert m["status"] == "version_mismatch" and m["record_version"] == "1"
    assert {r["type"] for r in strict["risks"]} >= {"version_mismatch"}
    loose = run("NM_999999.2", text, strict_version=False)
    m = next(x for x in loose["matches"] if x["accession"] == "NM_999999.2")
    assert m["status"] == "version_differs"


def test_a_matched_accession_and_an_unexpected_record_are_both_reported():
    text = fixture("accession_genbank.gb")
    res = run("NM_999999.1", text)
    statuses = {m["accession"]: m["status"] for m in res["matches"]}
    assert statuses["NM_999999.1"] == "matched"
    # the fixture carries a second record nobody asked for
    assert "unexpected_record" in set(statuses.values())
    assert {r["type"] for r in res["risks"]} >= {"unexpected_record"}


def test_a_secondary_accession_matches_and_says_which_is_primary():
    res = run("Q99998", fixture("accession_uniprot.txt"))
    m = res["matches"][0]
    assert m["status"] == "matched_secondary"
    assert m["record_accession"] == "P99999" and "P99999" in m["detail"]


def test_an_accession_absent_from_the_file_is_missing_not_invalid():
    res = run("NM_000546.6", fixture("accession_genbank.gb"))
    m = next(x for x in res["matches"] if x["accession"] == "NM_000546.6")
    assert m["status"] == "missing" and m["record_index"] is None
    assert res["requested"][0]["valid"] is True, "a missing record does not make the format wrong"
    assert {r["type"] for r in res["risks"]} >= {"accession_mismatch"}


def test_a_duplicate_in_the_request_is_flagged_once():
    res = run("NM_000546.6 nm_000546.6")
    dups = [r for r in res["risks"] if r["type"] == "duplicate_accession"]
    assert len(dups) == 1 and "2 kez" in dups[0]["message"]


def test_without_a_record_the_tool_says_what_it_could_not_check():
    res = run("NM_000546.6")
    assert res["provenance"]["supplied"] is False
    assert res["record_format"] == "none" and res["matches"][0]["status"] == "missing"
    assert {r["type"] for r in res["risks"]} >= {"record_not_supplied"}


def test_every_supported_record_format_is_detected():
    assert accession.detect_format(fixture("accession_genbank.gb")) == "genbank"
    assert accession.detect_format(fixture("accession_uniprot.txt")) == "uniprot-text"
    assert accession.detect_format(fixture("accession_records.fasta")) == "fasta"
    assert accession.detect_format("hiç tanıdık bir şey yok") == "unknown"


# ---------------------------------------------------------------- provenance, envelope, cross-check
def test_the_provenance_block_describes_the_supplied_bytes_only():
    text = fixture("accession_uniprot.txt")
    res = run("P99999", text)
    prov = res["provenance"]
    assert prov["sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert prov["bytes"] == len(text.encode("utf-8"))
    assert "indirmez" in prov["note"] and "verdiğiniz baytların" in prov["note"]
    # no timestamp anywhere: the envelope must stay reproducible
    assert not re.search(r"\d{4}-\d{2}-\d{2}T", json.dumps(prov, ensure_ascii=False))


def test_the_same_input_produces_the_same_result_twice():
    text = fixture("accession_genbank.gb")
    a = run("NM_999999.1 XX999999.2", text)
    b = run("NM_999999.1 XX999999.2", text)
    assert json.dumps(a, ensure_ascii=False, sort_keys=True) == json.dumps(b, ensure_ascii=False,
                                                                           sort_keys=True)


def test_files_evidence_and_table_describe_the_run():
    text = fixture("accession_genbank.gb")
    params = {"accessions": "NM_999999.1 XX999999.2"}
    res = run("NM_999999.1 XX999999.2", text)
    files = accession.TOOL.files(params, {"record": text}, res)
    assert set(files) == {"fetch_plan.txt", "records.fasta"}
    assert "curl " in files["fetch_plan.txt"] and "https://" in files["fetch_plan.txt"]
    assert files["records.fasta"].startswith(">")
    items = accession.TOOL.evidence_results(res)
    assert items and all({"name", "value", "subject"} <= set(i) for i in items)
    names = {i["name"] for i in items}
    assert {"accessions_requested", "accessions_recognised", "records_supplied",
            "accessions_matched", "integrity_checks_passed"} <= names
    head, rows = accession.TOOL.table(res)
    assert head and rows and all(len(r) == len(head) for r in rows)


def test_the_crosscheck_oracle_confirms_the_record_fields_and_crc64():
    text = fixture("accession_uniprot.txt")
    res = run("P99999", text)
    out = crosscheck.accession(res, {"record": text})
    names = {c["name"]: c for c in out}
    assert names["record_fields"]["executed"] is True and names["record_fields"]["agree"] is True
    assert names["record_crc64"]["executed"] is True and names["record_crc64"]["agree"] is True


def test_the_crosscheck_says_plainly_when_there_was_no_record_to_check():
    res = run("NM_000546.6")
    out = crosscheck.accession(res, {})
    fields = next(c for c in out if c["name"] == "record_fields")
    assert fields["executed"] is False and fields["agree"] is None
    assert "no record was supplied" in fields["reason"]


def test_the_limitations_and_the_capacity_numbers_stay_in_step():
    limits = evidence.NATIVE_LIMITATIONS["native.accession"]
    assert len(limits) == 7
    joined = " ".join(limits)
    for number in (str(accession.MAX_ACCESSIONS), str(accession.MAX_RECORD_CHARS),
                   str(accession.MAX_RECORDS)):
        assert number in joined.replace(",", "").replace("_", ""), number
    assert accession.TOOL.validation["golden"] == "references/golden/native/accession_records.json"
    assert accession.TOOL.validation["test"] == "tests/test_native_accession.py"
    assert len(accession.TOOL.references) == 7


def test_memory_estimate_grows_with_the_record():
    small = accession.TOOL.estimate_mem_mb({"record": "x" * 1000})
    large = accession.TOOL.estimate_mem_mb({"record": "x" * 4_000_000})
    assert 0 < small <= large
