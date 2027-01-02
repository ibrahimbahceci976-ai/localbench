# ADR-004: Accession Registration Desk — No Live Fetching, Format Checking + Plan Text Only

- **Status:** Accepted (implemented, 25 December 2026)
- **Date:** 2026-12-25
- **Package:** P1-8 "Pulling a record by accession"
- **Affected modules:** `engine/localbench/native/accession.py`, `engine/localbench/native/registry.py`,
  `engine/localbench/native/examples_data.py`, `engine/localbench/crosscheck.py`, `engine/localbench/evidence.py`,
  `applications/web/server.py`, `applications/web/static/accession.js`, `app.js`, `app.css`,
  `index.html`, `inventory.js`, `tools/make_accession_fixtures.py`, `tools/make_accession_golden.py`,
  `references/golden/native/accession_records.json`, `tests/test_native_accession.py`,
  `tests/test_accession_panel.py`

## Context

The requested feature was "type an accession number, fetch the record": the NCBI/UniProt download box of
SnapGene and Benchling. This collides head-on with two of LocalBench's fixed rules:

1. **Sequence data never leaves the machine.** LocalBench is fully offline; no tool makes an external
   network call. An accession number is data too: it tells which gene you are investigating. "Only the
   identifier goes out, the sequence does not" is not a defensible boundary.
2. **The NCBI E-utilities usage policy requires identification.** Programmatic access expects the `tool=`
   and `email=` parameters (NCBI 2024, Entrez Programming Utilities Help). That means writing the user's
   e-mail address out of the machine on every request. LocalBench's personal-data boundary does not allow
   it. Leaving the parameters empty also violates the policy; so there is no "download quietly" option.

A third technical fact: live downloading is **not reproducible**. The same accession may return a
different version tomorrow; the result envelope does not give the same output for the same input. That
breaks the project's evidence-chain claim (`localbench.evidence`, golden files, cross-checking) at its
root.

## Decision

The tool does not go to the network. `native.accession` does three things:

1. **Format checking.** Classification according to published identifier rules — RefSeq
   (nucleotide/protein), INSDC (the shared GenBank/ENA/DDBJ space), UniProtKB accession and entry name,
   PDB and the extended `pdb_` identifier. Eight patterns, in the engine only; the browser holds a single
   *candidate suggestion* pattern (`AC_TOKEN`) that passes no judgement. Ambiguous identifiers (e.g.
   `P04637` fits both the UniProt and the INSDC protein rule) are marked ambiguous, not forced into a
   single database.
2. **Plan text.** For each candidate the official download address, the `curl` command, the file name and
   the provider's usage policy are produced **as text**. The panel prints that address both as plain text
   and as a `rel="noopener noreferrer"` link. The one who makes the request is the user who clicks; not
   LocalBench.
3. **Checking the record the user downloaded themselves.** The user downloads the file with their own
   browser and drops it into the panel. The tool parses the file (GenBank, FASTA, UniProt flat file,
   PDB/mmCIF header), compares the accession against the request, reports version mismatch, recomputes
   the file's **own claims** (the CRC64 on the UniProt `SQ` line, the `LOCUS` length) and writes a
   provenance block (SHA-256, byte count, per-record sequence digest).

### Limits (deliberate)

50 accessions, 40 characters per identifier, 8,000,000 characters of record text, 200 records,
2,000,000 nt/aa per record. These are constants in the engine, copied with the same numbers in the panel,
and their equality is verified in the tests.

### What the user is told explicitly

`AC_LIMITS` (in the panel) and `evidence.NATIVE_LIMITATIONS["native.accession"]` (on the evidence card)
carry seven items, the most important being: **format validity does not show that the record exists.**
`NM_999999.1` obeys the rule but does not exist at NCBI. The tool does not say "this identifier is real",
it says "this identifier obeys the spelling rules".

## Alternatives considered

| Option | Why it was rejected |
| --- | --- |
| Live fetching via E-utilities (`tool=`/`email=` filled in) | Writes the user's e-mail out of the machine on every request; breaks the offline rule |
| E-utilities, parameters empty | Violates the NCBI policy; risk of being blocked; still a network call |
| A local NCBI mirror (like the BLAST databases) | A full RefSeq mirror is hundreds of GB; it does not fit in a portable package, out of the final-project scope |
| `fetch` from the browser (let the client download, not the server) | The same data still goes out; the CSP `connect-src 'self'` already blocks it; it would mean crossing the boundary in disguise |
| Not doing it at all | The user still downloads and opens the file by hand; identifier typos and version confusion are among the most frequent cloning errors. The checking part produces real value |

## Consequences

**Positive:** The offline and personal-data boundaries stayed intact. The result is reproducible: there
is no timestamp in the envelope, two runs are byte-identical (tested). The evidence chain was established
with a Biopython oracle (`references/golden/native/accession_records.json`: 25 identifiers, 3 record
sets, 5 records, 0 mismatches), the CRC64 matching `Bio.SeqUtils.CheckSum.crc64` exactly. The
cross-check `crosscheck.accession` runs two controls (`record_fields`, `record_crc64`), and the evidence
card moves to the `cross-checked` state.

**Negative:** The user takes two steps — download, then drop. In competing software this is a single
click. The panel does not hide that; "nothing was downloaded" is written at the top of the plan.

**If it changes:** Should the external-network rule ever be relaxed, `plan_for`/`fetch_plans` already
produces the full URL; a fetching layer would be added on top of it, and the parsing and checking code
would stay exactly as it is. That decision updates this ADR; it does not arrive by itself.

## Verification

- `tests/test_native_accession.py` — 34 tests. Network-free on two paths: a source scan (no
  `urlopen|urlretrieve|create_connection|getaddrinfo|Session|HTTPSConnection`) and a `socket.socket` mine
  during the run. Also the frozen classification of 25 identifiers, replaying the record sets without
  Biopython, a corrupt CRC64, version mismatch (strict/lenient), determinism.
- `tests/test_accession_panel.py` — 22 tests. No `http(s)://` anywhere in the panel source; every `fetch`
  goes to a local `/api/` endpoint; no accession pattern in the browser; engine constants copied exactly;
  XSS escaping; only three preferences in `localStorage` (never the accession list or the record text);
  a double-submit lock; an end-to-end run against a live server (201 → `done` → `cross-checked`).
- Full suite: `pytest -q` → **1308 passed in 219.76s** (25 December 2026).
