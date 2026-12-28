"""Freeze the validation set for ``native.accession`` into
``references/golden/native/accession_records.json``.

Two halves, two different kinds of oracle:

* **Identifier classification.** The expectations are written out by hand from the identifier rules the
  databases publish (NCBI accession prefixes, the UniProt accession regular expression, the RCSB
  identifier format). They are *not* read back out of the engine, which would be circular. The script
  compares them with what ``localbench.native.accession.classify`` says and refuses to write the file if
  anything disagrees — so the golden file can only ever record agreement that was actually observed.
* **Record parsing.** The expectations come from Biopython 1.85 ``Bio.SeqIO`` (``genbank``, ``swiss``,
  ``fasta``) and ``Bio.SeqUtils.CheckSum.crc64`` reading the very same bytes. A field this engine takes
  off the wrong line, or a checksum it computes with the wrong polynomial, shows up as a disagreement
  here before it can reach a user.

All fixtures are synthetic (see ``tools/make_accession_fixtures.py``): no database content is copied.

Run:  .venv/Scripts/python -X utf8 tools/make_accession_golden.py
"""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench.native import accession  # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "accession_records.json"
FIXTURES = ROOT / "tests" / "fixtures"

# (identifier, expected database keys in order, expected base, expected version, why)
CLASSIFICATION = [
    ("NM_000546.6", ["refseq-nucleotide"], "NM_000546", "6",
     "RefSeq mRNA: NM_ + six digits, version in the accession"),
    ("NC_000017.11", ["refseq-nucleotide"], "NC_000017", "11", "RefSeq complete genomic molecule"),
    ("XM_011517126.2", ["refseq-nucleotide"], "XM_011517126", "2",
     "RefSeq predicted mRNA: XM_ + nine digits"),
    ("NP_000537.3", ["refseq-protein"], "NP_000537", "3", "RefSeq protein: NP_ + six digits"),
    ("WP_000123456.1", ["refseq-protein"], "WP_000123456", "1",
     "RefSeq non-redundant protein: WP_ + nine digits"),
    ("L09137", ["insdc-nucleotide"], "L09137", "",
     "INSDC one letter + five digits, no version given"),
    ("AF086833.2", ["insdc-nucleotide"], "AF086833", "2", "INSDC two letters + six digits"),
    ("AB123456789", [], "AB123456789", "",
     "two letters + nine digits is not an allocated INSDC form"),
    ("AAAB01000001", ["insdc-nucleotide"], "AAAB01000001", "",
     "WGS contig: four letters + two-digit assembly version + six digits"),
    ("AAA12345", ["insdc-protein"], "AAA12345", "",
     "INSDC protein (GenPept): three letters + five digits"),
    ("P04637", ["uniprot", "insdc-nucleotide"], "P04637", "",
     "genuinely ambiguous: a valid UniProtKB accession and a valid 1+5 INSDC nucleotide accession"),
    ("Q9Y6K9", ["uniprot"], "Q9Y6K9", "", "UniProtKB accession, [OPQ] form"),
    ("A0A023GPI8", ["uniprot"], "A0A023GPI8", "", "UniProtKB accession, ten-character TrEMBL form"),
    ("P04637-2", ["uniprot"], "P04637-2", "", "UniProtKB isoform suffix stays on the accession"),
    ("P53_HUMAN", ["uniprot-name"], "P53_HUMAN", "", "UniProtKB entry name, not an accession"),
    ("sp|P04637|P53_HUMAN", ["uniprot"], "P04637", "",
     "the sp| prefix vouches for UniProt, so the 1+5 INSDC reading is dropped"),
    ("gb|AF086833.2|", ["insdc-nucleotide"], "AF086833", "2", "FASTA gb| prefix stripped"),
    ("1TUP", ["pdb"], "1TUP", "", "PDB identifier: digit 1-9 then three alphanumerics"),
    ("1tup", ["pdb"], "1tup", "", "PDB identifiers are case-insensitive"),
    ("XSYN", [], "XSYN", "", "a PDB identifier cannot start with a letter"),
    ("PDB_00001TUP", ["pdb-extended"], "PDB_00001TUP", "", "extended PDB identifier"),
    ("NM_12345", ["uniprot-name"], "NM_12345", "",
     "too few digits for RefSeq; it only fits the entry-name shape"),
    ("", [], "", "", "empty string"),
    ("not-an-accession", [], "not-an-accession", "", "free text"),
    ("12345", [], "12345", "", "digits alone belong to no namespace here"),
]

FIXTURE_FORMATS = [("accession_uniprot.txt", "uniprot-text", "swiss"),
                   ("accession_genbank.gb", "genbank", "genbank"),
                   ("accession_records.fasta", "fasta", "fasta")]


def classification_cases(problems: list) -> list:
    out = []
    for ident, want_dbs, want_base, want_version, why in CLASSIFICATION:
        try:
            got = accession.classify(ident)
        except Exception as e:                                   # noqa: BLE001
            problems.append(f"{ident!r}: classify raised {e!r}")
            continue
        got_dbs = [c["key"] for c in got["candidates"]]
        if got_dbs != want_dbs:
            problems.append(f"{ident!r}: expected {want_dbs}, engine says {got_dbs}")
        if got["base"] != want_base:
            problems.append(f"{ident!r}: expected base {want_base!r}, engine says {got['base']!r}")
        if got["version"] != want_version:
            problems.append(f"{ident!r}: expected version {want_version!r}, engine says "
                            f"{got['version']!r}")
        if got["valid"] != bool(want_dbs):
            problems.append(f"{ident!r}: expected valid={bool(want_dbs)}, engine says {got['valid']}")
        out.append({"identifier": ident, "databases": want_dbs, "base": want_base,
                    "version": want_version, "ambiguous": len(want_dbs) > 1, "rule": why})
    return out


def record_cases(problems: list) -> list:
    from Bio import SeqIO
    from Bio.SeqUtils.CheckSum import crc64 as bio_crc64

    out = []
    for name, fmt, bio_fmt in FIXTURE_FORMATS:
        path = FIXTURES / name
        if not path.exists():
            problems.append(f"{name}: fixture missing; run tools/make_accession_fixtures.py first")
            continue
        text = path.read_text(encoding="utf-8")
        kind, records, notes, errors = accession.parse_record(text)
        if errors:
            problems.append(f"{name}: engine reported errors {errors}")
            continue
        if kind != fmt:
            problems.append(f"{name}: engine calls the format {kind!r}, expected {fmt!r}")
        bio = list(SeqIO.parse(io.StringIO(text), bio_fmt))
        if len(bio) != len(records):
            problems.append(f"{name}: {len(records)} record(s) here, {len(bio)} in Biopython")
            continue
        entries = []
        for mine, theirs in zip(records, bio):
            want_crc = bio_crc64(str(theirs.seq)).replace("CRC-", "")
            got_crc = accession.crc64(mine["sequence"]) if mine["sequence"] else ""
            if mine["sequence"].upper() != str(theirs.seq).upper():
                problems.append(f"{name}/{mine['accession']}: sequence differs from Biopython")
            if got_crc and got_crc != want_crc:
                problems.append(f"{name}/{mine['accession']}: CRC64 {got_crc} vs Biopython {want_crc}")
            if mine["declared_crc64"] and mine["declared_crc64"] != got_crc:
                problems.append(f"{name}/{mine['accession']}: the file declares CRC64 "
                                f"{mine['declared_crc64']}, the letters give {got_crc}")
            entries.append({"accession": mine["accession"], "accessions": mine["accessions"],
                            "version": mine["version"], "name": mine["name"],
                            "description": mine["description"], "organism": mine["organism"],
                            "molecule": mine["molecule"], "length": len(mine["sequence"]),
                            "declared_length": mine["declared_length"],
                            "declared_crc64": mine["declared_crc64"], "crc64": got_crc,
                            "biopython_id": theirs.id, "biopython_length": len(theirs.seq),
                            "biopython_crc64": want_crc,
                            "sequence_sha256": hashlib.sha256(
                                mine["sequence"].encode("ascii", "replace")).hexdigest()
                            if mine["sequence"] else ""})
        out.append({"fixture": name, "format": fmt, "biopython_format": bio_fmt,
                    "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                    "characters": len(text), "notes": notes, "records": entries})
    return out


def main() -> int:
    import Bio

    problems: list = []
    cls = classification_cases(problems)
    recs = record_cases(problems)
    payload = {
        "schema": "localbench.accession-golden", "schema_version": "1",
        "tool": "native.accession", "tool_version": accession.TOOL.spec.version,
        "biopython_version": Bio.__version__,
        "oracle": "identifier classification against the published NCBI / UniProt / RCSB rules "
                  "(expectations written by hand in tools/make_accession_golden.py); record fields and "
                  "CRC64 against Biopython Bio.SeqIO and Bio.SeqUtils.CheckSum.crc64 on the same bytes",
        "note": "All fixtures are synthetic (tools/make_accession_fixtures.py). The accession numbers "
                "follow the published identifier rules so the classifier can be exercised; no claim is "
                "made about any real database entry that may carry the same number. No network request "
                "is made by the tool, by this script or by the tests.",
        "classification": cls, "record_sets": recs,
        "disagreements": problems,
    }
    if problems:
        print("DISAGREEMENT - golden file not written:", file=sys.stderr)
        for p in problems:
            print("  -", p, file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=1, ensure_ascii=False, sort_keys=False) + "\n",
                   encoding="utf-8", newline="\n")
    n_records = sum(len(r["records"]) for r in recs)
    print(f"{OUT.relative_to(ROOT)}: {len(cls)} identifiers, {len(recs)} record sets, "
          f"{n_records} records, 0 disagreement(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
