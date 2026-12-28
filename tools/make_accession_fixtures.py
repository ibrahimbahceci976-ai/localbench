"""Write the synthetic record fixtures used by ``tests/test_native_accession.py``.

The records are generated, not hand-written, for one reason: a UniProt flat file carries a CRC64
checksum of its own sequence, and a hand-typed checksum would be wrong. They come from
``localbench.native.examples_data`` so the panel's example and the test fixture are literally the same bytes.

Everything here is synthetic: the sequences are made up, the organism is a synthetic construct, and the
accession numbers are format-valid placeholders (they follow the published identifier rules so the
classifier can be tested; no claim is made about any real database entry carrying the same number).

Run:  .venv/Scripts/python -X utf8 tools/make_accession_fixtures.py
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench.native import examples_data  # noqa: E402

OUT = ROOT / "tests" / "fixtures"


def main() -> int:
    files = {"accession_uniprot.txt": examples_data.accession_uniprot_record(),
             "accession_genbank.gb": examples_data.accession_genbank_records(),
             "accession_records.fasta": examples_data.accession_fasta_records()}
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"{OUT / name}: {len(text)} characters")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
