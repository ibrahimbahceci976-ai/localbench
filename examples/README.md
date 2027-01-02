# Example data sets (for academic evaluation)

Every file in this folder can be pasted into the application or loaded by drag and drop.
The "expected" values below were not written by hand: `tools/make_examples.py` ran the files through the LocalBench
engine (the EMBOSS 6.6.0 reference backend) and saved the result to `EXPECTED.json`. Running the same command again
must produce the same numbers:

```
.venv/Scripts/python.exe -I tools/make_examples.py
```

## Library record: `manifest.json`

`manifest.json` sits next to the files (schema `localbench.examples`). The application reads the example list from
there: the ready-made examples on the launcher screen, the example picker on the Protocol tab and the steps of the
protocol pack all look at the same record. **To add a new example** it is enough to put the file in this folder and
write a record into the manifest; no change in the interface or the server is needed. The fields of a record are:
`id`, `label`, `kind` (`protein`/`dna`/`mixed`), `inputs` (tool input → file path), `source`,
`synthetic`, `starter` (should it appear on the launcher screen), `scenario` (is the input deliberately broken), `note`.

The protocol pack (`library/protocols/referans.json`) is generated from this manifest together with `EXPECTED.json`:

```
.venv/Scripts/python.exe -I tools/make_protocol_pack.py
```

The pack stores the `sha256` digest of the `EXPECTED.json` it was generated from; if the expected values change and
the pack is not regenerated, the tests catch it (`tests/test_protocols.py`).

## 1. Protein (real UniProt sequences)

| File | Source | Suggested tool | Expected result |
|---|---|---|---|
| `protein/01_lizozim_insan.fasta` | UniProt P61626, precursor, 148 aa | pepstats | MW 16537.02 Da · pI 9.3229 · A280 36440 (reduced) / 36940 (cystine) |
| | | iep | pI 9.3229 |
| | | pepinfo (window 9) | 9 residue classes + 3 hydropathy plots; the Kyte-Doolittle value at positions 5–144 (first value 2.1667) |
| `protein/02_lizozim_tavuk.fasta` | UniProt P00698, 147 aa | needle (against the human one) | EBLOSUM62 · length 148 · identity 56.8 % · similarity 75.0 % · gaps 0.7 % · score 476.0 |
| | | water (against the human one) | length 146 · identity 57.5 % · similarity 75.3 % · score 477.0 |
| `protein/03_ubikuitin_insan.fasta` | mature ubiquitin, 76 aa | pepstats | MW 8564.84 Da (the same as ExPASy ProtParam) · pI 7.0114 |
| `protein/04_coklu_protein.fasta` | the three sequences above | pepstats | a separate result for each sequence (human lysozyme, chicken lysozyme 16238.65 Da, ubiquitin) |

## 2. DNA / RNA (synthetic — NOT biological data)

| File | Content | Suggested operation | Expected result |
|---|---|---|---|
| `dna/01_demo_orf_yapay.fasta` | a 285 nt synthetic open reading frame (the demo sequence in the interface) | Convert → translation | 94 aa + `*`, `MASKGEELFTGVVPILVELDGDV…MPEGYV*` (the same as EMBOSS transeq) |
| | | Convert → reverse complement | `TTACACATAGCC…TTTGCTAGCCAT` (the same as EMBOSS revseq) |
| `dna/02_demo_orf_varyant_yapay.fasta` | the same sequence, with transitions at bases 30/90/150/210 | needle (against 01) | EDNAFULL matrix · 285 nt · identity 98.6 % (281/285) · score 1389.0 |
| | | translation | **the same protein** as 01: all four changes are at the third position of the codon (synonymous/silent change) |
| `dna/03_demo_orf_rna_yapay.fasta` | the same sequence written with U | translation | the same protein as 01; it is recognised as RNA |
| `dna/04_iupac_belirsiz_yapay.fasta` | a sequence containing R, Y, N | translation | unambiguous degenerate codons are translated, the rest become `X` |

## 3. Error and warning scenarios (to show that the application refuses correctly)

| File / situation | Tool | Expected behaviour |
|---|---|---|
| `hatali/01_gecersiz_karakter.fasta` | pepstats | **Refused**: the invalid characters are `-?` |
| `hatali/02_bos_kayit.fasta` | pepstats | **Refused**: the sequence is empty |
| `hatali/03_ic_stop_kodonu.fasta` | pepstats | Runs + **warning**: there is an internal `*`, which EMBOSS counts as a residue |
| `hatali/04_belirsiz_aminoasit.fasta` | pepstats | Runs + **warning**: 4 ambiguous residues (B/Z/J/X), the values are approximate |
| `hatali/05_pepinfo_icin_kisa.fasta` (5 aa) | pepinfo, window 9 | **Refused**: the window is longer than the sequence |
| human lysozyme + `dna/01…` | needle | **Refused**: DNA cannot be aligned against protein |
| `dna/01…` | pepstats | Runs + **warning**: the sequence looks like DNA/RNA, protein was expected |

## Primer design examples

Primer design lives in the separate SequenceLab application (**a separate, unpublished repository**); its examples are
in `../sequencelab-validation/examples/` (`ornek1_basit`, `ornek2_hedefli`, `ornek3_dislanan_bolge`).
