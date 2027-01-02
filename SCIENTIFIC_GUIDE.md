# LocalBench — Scientific Guide

This document explains each tool's biological basis, computational logic, algorithm, counterpart in the
source code, parameters, example input and how the result is to be interpreted.

**An important distinction:** the calculations in Sections 2–6 are done by **EMBOSS 6.6.0** (integrated
code that we did not write). Section 1 (input checking) and Section 7 (DNA transformations) are
**LocalBench's own code**. Section 8 is SequenceLab, a separate application. Which one it is, is stated at
the start of every section.

All example values are taken from the file `examples/EXPECTED.json` (the result of a real run).

---

## 1. Input checking and sequence-type recognition — *LocalBench (our own code)*

**Source:** `engine/localbench/seqio.py` (the server), `applications/web/static/seqtools.js` (the
browser), `engine/localbench/jobs.py` (`configure`).

**Biological basis:** Protein sequences are written with the 20 standard amino-acid letters; in addition,
ambiguity codes (B = D/N, Z = E/Q, J = I/L, X = unknown), selenocysteine (U), pyrrolysine (O) and stop
(`*`) may be used. Nucleotide sequences are written with A, C, G, T (U in RNA) and the IUPAC ambiguity
codes (R = A/G, Y = C/T, S, W, K, M, B, D, H, V, N). The two alphabets overlap to a large extent: A, C, G
and T are at the same time the letters of alanine, cysteine, glycine and threonine. That is why "GATTACA"
is both DNA and a valid peptide.

**Rules:**

| Rule | Logic |
|---|---|
| Cleaning | Spaces and digits (GenBank line numbers) are removed and the letters are upper-cased; a FASTA header starts with `>` |
| Alphabet | In protein input every character outside `ACDEFGHIKLMNPQRSTVWYBZJXUO*` is **rejected** (e.g. `-`, `.`, `?`, the Turkish `İ`) |
| DNA/RNA recognition | A sequence is accepted as a nucleotide if it is ≥ 20 letters, all letters are IUPAC nucleotide codes **and** the A/C/G/T/U/N ratio is ≥ 90 %. In the browser the same 90 % rule is used without the length limit |
| An internal stop | A `*` that is not at the end → a warning (EMBOSS counts it as a residue) |
| An ambiguous residue | The count of B/Z/J/X > 0 → a warning (values that depend on those residues are approximate) |
| Window | In pepinfo a window > the sequence length → **rejection** |
| The hydropathy alphabet | In pepinfo a letter outside the 20 standard amino acids (B, Z, J, X, U, O, an internal `*`) → **rejection**; the EMBOSS tables do not contain those letters |
| An EMBOSS error | If EMBOSS prints `Error:` (even with exit code 0) the job counts as **failed** |
| The alignment type | One side a nucleotide, the other a protein → **rejection**; both sides nucleotides → the EDNAFULL note |

**Interpretation:** A warning means the calculation was performed but the result has to be read with care;
a rejection means the calculation would be scientifically meaningless.

---

## 2. pepstats — the physico-chemical properties of a protein — *EMBOSS*

**Source:** `emboss/pepstats.c`, `nucleus/embprop.c`, `nucleus/embiep.c`; data: `Eamino.dat`,
`Emolwt.dat`, `Epk.dat`.

**Biological basis:** The molecular weight (MW) determines the value expected in gel electrophoresis and
mass spectrometry; the charge and the isoelectric point (pI) determine ion-exchange chromatography and
solubility; the extinction coefficient at 280 nm (ε) determines the measurement of protein concentration
by UV.

**Calculation:**

* **MW** = Σ residue mass + the N-terminal mass + the C-terminal mass (`embPropCalcMolwtMod`,
  `return sum + nmass + cmass`). The residue masses are taken from the `Emolwt.dat` table, either average
  (the default) or monoisotopic (`-mono`).
* **ε280 (reduced)** = Σ residue contribution (the ExtCoeff column of `Eamino.dat`; W and Y contribute).
  **ε280 (with cystine bridges)** adds a contribution per bridge on the assumption that the cysteines
  form disulphide bridges.
  *Validation:* human lysozyme C has 5 W, 6 Y, 8 C → 5×5500 + 6×1490 = **36440**; adding 4 bridges × 125
  = 500 gives **36940**. These values are identical to the EMBOSS output.
* **Charge and pI:** the same algorithm as iep (Section 3).
* **Inclusion-body probability** (the Wilkinson–Harrison model; `pepstats.c` lines 171–182):
  CV = λ₁·(N+G+P+S)/n + λ₂·|(R+K−D−E)/n − 0.03|, λ₁ = 15.43, λ₂ = −29.56, CV′ = 1.71;
  probability = 0.4934 + 0.276·|CV−CV′| − 0.0392·(CV−CV′)². If CV − CV′ ≥ 0, "Improbability" is printed.
* **Composition:** for every letter the count, the mol % and the DayhoffStat (mol % / the Dayhoff natural
  frequency).

**Parameters:** `termini` (add the terminal groups, on by default), `mono` (monoisotopic mass, off), the
data files `aadata`, `mwdata`, `pkdata`.

**Example:** `examples/protein/01_lizozim_insan.fasta` → MW 16537.02 Da, 148 residues, charge +9.5,
pI 9.3229. Ubiquitin (76 aa) → 8564.84 Da; ExPASy ProtParam gives the same value.

**Interpretation:** Lysozyme is a basic protein (pI ≈ 9.3; consistent with its binding to the negatively
charged structures of the bacterial cell wall). The precursor sequence contains a signal peptide; the MW
of the mature protein is lower. Which form was entered has to be written into the interpretation.

---

## 3. iep — the charge curve and the isoelectric point — *EMBOSS*

**Source:** `emboss/iep.c`, `nucleus/embiep.c` (`embIepPhConverge`, `embIepGetCharge`); data: `Epk.dat`.

**Biological basis:** Every ionisable group takes up or gives off a proton depending on the pH. The pH at
which the protein's net charge is zero is the isoelectric point (pI). At that pH the solubility is
lowest; in isoelectric focusing the protein stops at that point.

**Calculation (Henderson–Hasselbalch):** For acidic groups (the C-terminus, D, E, C, Y) the charge is
−1/(1+10^(pKa−pH)), for basic groups (the N-terminus, K, R, H) +1/(1+10^(pH−pKa)); the net charge is their
sum. The EMBOSS 6.6.0 `Epk.dat` pKa values: N-terminus 7.5 · C-terminus 3.6 · C 8.5 · D 3.9 · E 4.1 ·
H 6.5 · K 10.8 · R 12.5 · Y 10.1.

**Algorithm (pI):** Bisection. The charge is calculated at pH 1 and pH 14; if the signs are the same
there is no pI (0 is returned). Otherwise the charge is computed at the middle pH and, if it is positive,
the lower bound moves to the middle, if negative, the upper bound does; this continues until the interval
is smaller than 0.0001 (`embiep.c` 600–640). The charge curve is also written out as a table in `step`
increments.

**Parameters:** `step` (0.5; 0.01–1.0), `amino`/`carboxyl` (the number of terminal groups, 1), `termini`,
`lysinemodified` (the number of modified lysines), `disulphides` (the number of bridges to be subtracted
from the charge).

**Example:** human lysozyme → pI 9.3229.

**Interpretation:** The pI estimate depends on the pKa table. Different programs use different tables;
for example there is a documented pKa change between EMBOSS 5.0 and 6.6.0 (`VALIDATION_REPORT.md` §3).
The decimal places do not mean experimental accuracy.

---

## 4. pepinfo — residue classes and the hydropathy profile — *EMBOSS (+ a LocalBench correction)*

**Source:** `emboss/pepinfo.c`; data: `Eaa_properties.dat`, `Eaa_hydropathy.dat`. The placeholder
correction: `applications/web/exports.py` (`_drop_window_padding`, our own code).

**Biological basis:** Clusters of hydrophobic residues point to transmembrane regions and to the
protein's inner core, hydrophilic clusters to the surface and to antigenic regions. Because single-residue
values are noisy, a sliding-window average is used.

**Calculation:**

* **Classes:** For every residue the Tiny, Small, Aliphatic, Aromatic, Non-polar, Polar, Charged,
  Positive and Negative membership (0/1) is read from the table.
* **Hydropathy:** For a window of length w, h̄ = (1/w)·Σ h(residue), in three scales: Kyte & Doolittle
  (1982), OHM (Sweet & Eisenberg), Consensus (Eisenberg). The value is written at the middle of the
  window.
* **The placeholder correction (ours):** `pepinfo.c` writes `0.00` at the first ⌊w/2⌋ and the last
  w−⌊w/2⌋−1 positions, where the window does not fit. That is not a measurement but a placeholder.
  LocalBench only displays and exports the range ⌊w/2⌋+1 … ⌊w/2⌋+L−w+1; the raw EMBOSS text is not
  changed.
  *Validation:* lysozyme (L = 148, w = 9) → positions 5–144; the first value = the KD average of the
  first 9 residues (M K A L I V L G L) = 19.5/9 = **2.1667**.

**Parameters:** `hwindow` (9; 1 ≤ w ≤ the sequence length), `generalplot`, `hydropathyplot`.

**Interpretation:** Long regions whose KD average is positive (above ≈ 1.6 with w = 19) are classically
interpreted as transmembrane-helix candidates. But this is an indicator of tendency, not a structure
prediction.

---

## 5. needle — global alignment (Needleman–Wunsch) — *EMBOSS*

**Source:** `emboss/needle.c`, `nucleus/embaln.c` (`embAlignPathCalcWithEndGapPenalties`,
`embAlignWalkNWMatrixUsingCompass`); matrix: `EBLOSUM62` (protein), `EDNAFULL` (nucleotide).

**Biological basis:** Similar sequences usually descend from a common ancestor (homology). A global
alignment aligns the **whole** of two sequences end to end; it is suitable for comparing homologous
proteins of similar length.

**Algorithm:** Dynamic programming in the affine-gap-penalty (Gotoh) form. The gap cost = opening +
(length−1) × extension. Three states are kept in each cell (a match, a gap in a, a gap in b); the best
path is traced back. By default end gaps are not penalised (`endweight` off). Time and memory are O(n·m);
that is why LocalBench applies a limit of 40 million cells.

**Output metrics:** length, identity (the same letter), similarity (a positive score in the matrix), gap
percentage, score.

**Parameters:** `datafile` (the matrix), `gapopen` (10; 0–100), `gapextend` (0.5; 0–10), `endweight`,
`endopen`, `endextend`.

**Example:** human vs chicken lysozyme → length 148, identity 56.8 %, similarity 75.0 %, gaps 0.7 %,
score 476.0. A DNA example: `dna/01` vs `dna/02` → EDNAFULL, 98.6 % identity (281/285), score 1389.0.

**Interpretation:** In protein sequences an identity above ~30 % generally indicates homology; human and
chicken lysozyme belong to the same family. The score depends on the matrix and the gap penalties; scores
obtained with different settings cannot be compared.

---

## 6. water — local alignment (Smith–Waterman) — *EMBOSS*

**Source:** `emboss/water.c`, `nucleus/embaln.c` (`embAlignPathCalcSW`, `embAlignWalkSWMatrix`).

**Biological basis:** It finds only the most similar **sub-region**; it is suitable for proteins that
share a common domain or motif but differ overall.

**Algorithm:** The same recursion as Needleman–Wunsch, except that cell scores never fall below 0. The
alignment starts at the highest-scoring cell and ends when it reaches 0.

**Parameters:** `datafile`, `gapopen` (10), `gapextend` (0.5).

**Example:** human vs chicken lysozyme → length 146, identity 57.5 %, score 477.0 (slightly higher than
the global one, because the mismatching parts at the ends are left out).

---

## 7. DNA transformations — *LocalBench (our own code, in the browser)*

**Source:** `applications/web/static/seqtools.js`; validation:
`validation/ui_transforms_xcheck.py`.

| Function | Biological meaning | Algorithm |
|---|---|---|
| `reverseComplement` | Reading the opposite strand 5′→3′ | Reverse the sequence and replace each base with its IUPAC complement (A↔T/U, G↔C, R↔Y, K↔M, B↔V, D↔H; S, W, N are their own) |
| `translate` | mRNA to protein (the standard genetic code, NCBI table 1) | Read the codons in threes; for an ambiguous codon translate every possible expansion and, if they all give the same amino acid, write it, otherwise write `X`; an incomplete final codon is padded with N |
| `detectType` | DNA or protein? | The 90 % rule from Section 1 |
| `composition` | Base/residue frequency | Counting |

**Example:** `dna/01_demo_orf_yapay.fasta` (285 nt) → 94 aa + a stop:
`MASKGEELFTGVVPILVELDGDV…MPEGYV*`. All 4 transitions in the `dna/02` variant are at the third position of
the codon; the translation does not change (a **synonymous mutation**), whereas needle shows 4 mismatches
at the DNA level. This pair was prepared to demonstrate the degeneracy of the genetic code.

**Interpretation and limit:** Only a single reading frame (frame 1) is translated; there is no ORF
search, no alternative genetic code and no intron/exon distinction.

---

## 8. Primer design — *SequenceLab (a separate application, a Python port of Primer3)*

> **Note (the release audit, 26 Dec 2026):** SequenceLab is a **separate and unpublished** repository
> (`../sequencelab-validation`). The figures in this section are taken from the reports there and
> **cannot be verified from this repository**. LocalBench's own validation is in `references/golden/` and
> `tests/`; in LocalBench the primer calculations are measured against the Biopython reference with the
> `native.primer` and `native.primerqc` tools.

**Source:** `../sequencelab-validation/sequencelab/sequencelab.py`; reference: Primer3 2.6.1 (`oligotm`,
`ntdpal`, `ntthal`, `primer3_core`).

**Biological basis:** PCR primers are short oligonucleotides that flank the target region, have similar
melting temperatures (Tm) and do not stick to themselves or to one another.

| Calculation | Method | The counterpart in the source code | Agreement with Primer3 |
|---|---|---|---|
| Tm | Nearest neighbour (SantaLucia 1998 etc.), salt/Mg²⁺/dNTP/DMSO corrections; the long-sequence formula above 36 nt | `oligotm`, `long_seq_tm`, `seqtm` | 2262/2262 exact |
| 3′ end stability | The ΔG of the last 5 bases | `end_oligodg` | 111/111 exact |
| Self-/cross-complementarity | dpal: local and end-anchored alignment scores (at most 1 consecutive gap) | `dpal_local`, `dpal_global_end`, `dpal_local_end` | exact (450/450 fuzz) |
| Hairpin / dimer Tm | A simplified Python model | `hairpin_tm`, `dimer_tm` | **Approximate, wrong in 68 % / 34 % of cases → off by default**; for the exact value, a local `ntthal` |
| Pair selection | A penalty function + sorting + selection | `choose_primer_pairs`, `obj_fn` | The top-5 list exact on 8/8 templates and in 16/16 setting scenarios |

Details: `../sequencelab-validation/reports/COMPARISON_REPORT.md`, `DEFECTS.md`.
Example inputs: `../sequencelab-validation/examples/`.

---

## References

* Rice P., Longden I., Bleasby A. (2000) EMBOSS: The European Molecular Biology Open Software Suite. *Trends Genet.* 16(6):276–277.
* Needleman S.B., Wunsch C.D. (1970) *J. Mol. Biol.* 48:443–453.
* Smith T.F., Waterman M.S. (1981) *J. Mol. Biol.* 147:195–197.
* Gotoh O. (1982) *J. Mol. Biol.* 162:705–708.
* Kyte J., Doolittle R.F. (1982) *J. Mol. Biol.* 157:105–132.
* Henikoff S., Henikoff J.G. (1992) BLOSUM. *PNAS* 89:10915–10919.
* Pace C.N. et al. (1995) Protein extinction coefficients. *Protein Sci.* 4:2411–2423.
* Wilkinson D.L., Harrison R.G. (1991) *Bio/Technology* 9:443–448.
* SantaLucia J. (1998) *PNAS* 95:1460–1465.
* Untergasser A. et al. (2012) Primer3 — new capabilities and interfaces. *Nucleic Acids Res.* 40(15):e115.
