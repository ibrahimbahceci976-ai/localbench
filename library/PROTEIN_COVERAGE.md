# Protein tools — coverage and gaps (2026-12-06)

## Present (working, tested)
| Function | Implementation | Engine | Independent second reference |
|---|---|---|---|
| Physicochemical profile (MW, composition, charge, pI, A280, inclusion body) | `emboss.pepstats` | EMBOSS 6.6.0 | MW + residue count: Biopython 1.85 (tolerance 0.1 % / exact) |
| Isoelectric point and charge curve | `emboss.iep` | EMBOSS | **Deliberately none**: the pK sets differ (EMBOSS Epk.dat ↔ Biopython/ExPASy); the difference is not an error |
| Hydropathy profile, residue classes | `emboss.pepinfo` | EMBOSS | none |
| Pairwise global / local alignment | `emboss.needle`, `emboss.water` | EMBOSS | Score: Biopython PairwiseAligner (EBLOSUM62↔BLOSUM62, EDNAFULL↔NUC.4.4), absolute tolerance 0.05 |
| Reverse complement, translation (client side) | `seqtools.js` | JS | EMBOSS revseq/transeq (131/131, present) |
| **New:** PDB/mmCIF viewing | Mol* 5.13.1 (lazy) | — | — (viewing only, no prediction) |
| **New:** Extracting chain sequences from a structure | `structure.py` | stdlib | — |
| **New:** Declared confidence measure (ModelCIF pLDDT) | `structure.py` | stdlib | — ; a PDB B-factor is never shown as confidence |

## Gaps — priority order by function
1. **Multiple alignment + visualisation** (MSA). The most frequent need. Candidates: MAFFT (BSD) / Clustal Omega (GPL-2 — a distribution decision is required); for the view, an extension of the existing alignment view.
2. **Structure ↔ sequence mapping**: selection in the workbench ↔ highlight in Mol*, `label_seq_id`/`auth_seq_id` mapping. The groundwork (chain sequences, source label) is in place.
3. **Domain/motif annotation**: EMBOSS `fuzzpro` first (pattern based, no data licence problem); `patmatmotifs` requires PROSITE data — the PROSITE terms of use may restrict commercial use, so it **must not be added before that is checked**. InterPro/Pfam: data download + licence review.
4. **Simple predictions from sequence** (ready to build in EMBOSS): `garnier` (GOR secondary structure — low accuracy, and must be labelled as such), `hmoment`, `charge`, `octanol`, `pepcoil`, `epestfind`, `antigenic`, `digest` (protease cleavage). Each must be added on its own, with its own golden output and, where possible, a second reference.
5. **Local similarity search** (BLAST+ — public domain/US Gov; the database is large, so optional).

Rule: no more than one new engine is added at a time; every tool enters the registry together with its golden
output and the limitations stated on its evidence card.
