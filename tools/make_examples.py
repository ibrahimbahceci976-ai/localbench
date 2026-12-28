"""Create examples/ (demo data sets for the academic review) and record the ACTUAL results of each file.

Every expected value in examples/EXPECTED.json comes from running the file through the LocalBench engine
(EMBOSS 6.6.0 reference backend) or through EMBOSS revseq/transeq; nothing is typed in by hand.
Run: .venv/Scripts/python.exe -I tools/make_examples.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "validation"))
from localbench import parsers  # noqa: E402
from localbench.jobs import JobManager  # noqa: E402
from ui_transforms_xcheck import emboss_run  # noqa: E402

EX = ROOT / "examples"
INP = ROOT / "validation" / "emboss" / "inputs"
LYS_H = (INP / "lysozyme_human.fasta").read_text()
LYS_C = (INP / "lysozyme_chicken.fasta").read_text()
UBQ = ">UBIQ_HUMAN Ubiquitin (Homo sapiens), mature 76 aa\nMQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG\n"
# synthetic ORF shipped with the UI (app.js DEMO_DNA) - NOT biological data
DEMO = ("ATGGCTAGCAAAGGAGAAGAACTGTTTACCGGTGTTGTGCCGATTCTGGTGGAACTGGATGGCGATGTGAACGGTCATAAATTTAGCGTGCGT"
        "GGCGAAGGTGAAGGCGATGCGACCAACGGTAAACTGACCCTGAAATTTATCTGCACCACCGGTAAACTGCCGGTGCCGTGGCCGACCCTGGTGACC"
        "ACCCTGACCTATGGCGTGCAGTGCTTTAGCCGTTATCCGGATCATATGAAACGCCATGATTTCTTTAAAAGCGCGATGCCGGAAGGCTATGTGTAA")
MUT_POS = [30, 90, 150, 210]          # 1-based positions with a transition (A<->G, C<->T) in the variant
TS = {"A": "G", "G": "A", "C": "T", "T": "C"}
MUT = "".join(TS[b] if i + 1 in MUT_POS else b for i, b in enumerate(DEMO))


def fa(name, seq, desc=""):
    lines = [f">{name}{' ' + desc if desc else ''}"] + [seq[i:i + 60] for i in range(0, len(seq), 60)]
    return "\n".join(lines) + "\n"


FILES = {
    "protein/01_lizozim_insan.fasta": LYS_H,
    "protein/02_lizozim_tavuk.fasta": LYS_C,
    "protein/03_ubikuitin_insan.fasta": UBQ,
    "protein/04_coklu_protein.fasta": LYS_H + LYS_C + UBQ,
    "dna/01_demo_orf_yapay.fasta": fa("DEMO_ORF", DEMO, "yapay test dizisi - biyolojik veri DEGIL"),
    "dna/02_demo_orf_varyant_yapay.fasta": fa("DEMO_ORF_VAR", MUT, f"yapay; {MUT_POS} pozisyonlarinda transisyon"),
    "dna/03_demo_orf_rna_yapay.fasta": fa("DEMO_ORF_RNA", DEMO.replace("T", "U"), "ayni dizinin RNA yazimi"),
    "dna/04_iupac_belirsiz_yapay.fasta": fa("DEMO_IUPAC", DEMO[:60].replace("A", "R", 2).replace("C", "Y", 2) + "NNN" + DEMO[63:120],
                                            "IUPAC belirsiz bazlar (R, Y, N) iceren yapay dizi"),
    "hatali/01_gecersiz_karakter.fasta": ">gecersiz\nMKV-LA?GIW\n",
    "hatali/02_bos_kayit.fasta": ">bos_kayit\n",
    "hatali/03_ic_stop_kodonu.fasta": ">ic_stop\nMKVLA*AGIWSTR\n",
    "hatali/04_belirsiz_aminoasit.fasta": ">belirsiz\nMKBZXJAVLLGKR\n",
    "hatali/05_pepinfo_icin_kisa.fasta": ">kisa\nMKVLA\n",
}

RUNS = [  # (id, tool, inputs, params)
    ("lizozim_pepstats", "emboss.pepstats", {"sequence": "protein/01_lizozim_insan.fasta"}, {}),
    ("ubikuitin_pepstats", "emboss.pepstats", {"sequence": "protein/03_ubikuitin_insan.fasta"}, {}),
    ("lizozim_iep", "emboss.iep", {"sequence": "protein/01_lizozim_insan.fasta"}, {}),
    ("lizozim_pepinfo", "emboss.pepinfo", {"sequence": "protein/01_lizozim_insan.fasta"}, {}),
    ("lizozim_needle", "emboss.needle", {"asequence": "protein/01_lizozim_insan.fasta",
                                         "bsequence": "protein/02_lizozim_tavuk.fasta"}, {}),
    ("lizozim_water", "emboss.water", {"asequence": "protein/01_lizozim_insan.fasta",
                                       "bsequence": "protein/02_lizozim_tavuk.fasta"}, {}),
    ("coklu_pepstats", "emboss.pepstats", {"sequence": "protein/04_coklu_protein.fasta"}, {}),
    ("dna_needle", "emboss.needle", {"asequence": "dna/01_demo_orf_yapay.fasta",
                                     "bsequence": "dna/02_demo_orf_varyant_yapay.fasta"}, {}),
    ("hata_gecersiz", "emboss.pepstats", {"sequence": "hatali/01_gecersiz_karakter.fasta"}, {}),
    ("hata_bos", "emboss.pepstats", {"sequence": "hatali/02_bos_kayit.fasta"}, {}),
    ("uyari_ic_stop", "emboss.pepstats", {"sequence": "hatali/03_ic_stop_kodonu.fasta"}, {}),
    ("uyari_belirsiz", "emboss.pepstats", {"sequence": "hatali/04_belirsiz_aminoasit.fasta"}, {}),
    ("hata_pepinfo_kisa", "emboss.pepinfo", {"sequence": "hatali/05_pepinfo_icin_kisa.fasta"}, {}),
    ("hata_dna_protein_hizalama", "emboss.needle", {"asequence": "protein/01_lizozim_insan.fasta",
                                                    "bsequence": "dna/01_demo_orf_yapay.fasta"}, {}),
    ("uyari_dna_pepstats", "emboss.pepstats", {"sequence": "dna/01_demo_orf_yapay.fasta"}, {}),
]


def summary(tool, job):
    text = (ROOT / job["out_dir"] / next(o for o in job["outputs"] if o.startswith("outfile"))).read_text("latin-1")
    r = parsers.PARSERS[tool.split(".")[1]](text)
    if tool.endswith("pepstats"):
        return [{k: x[k] for k in ("sequence", "molecular_weight", "residues", "charge", "isoelectric_point",
                                   "a280_reduced", "a280_cystine")} for x in r]
    if tool.endswith("iep"):
        return [{"sequence": x["sequence"], "isoelectric_point": x["isoelectric_point"]} for x in r]
    if tool.endswith(("needle", "water")):
        return [{k: x[k] for k in ("matrix", "length", "identity_pct", "similarity_pct", "gaps_pct", "score")} for x in r]
    return {"sections": [s["title"] for s in r["sections"]]}


def main():
    for rel, text in FILES.items():
        p = EX / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="ascii", newline="\n")
    jm = JobManager(workers=1)
    out = {"generated_by": "tools/make_examples.py", "engine": "EMBOSS 6.6.0 reference backend", "runs": {}}
    for rid, tool, inputs, params in RUNS:
        ins = {k: (EX / v).read_text() for k, v in inputs.items()}
        rec = {"tool": tool, "inputs": inputs, "params": params}
        try:
            job = jm.wait(jm.submit(tool, params, ins)["id"])
            rec.update(status=job["status"], warnings=job["warnings"])
            if job["status"] == "done":
                rec["result"] = summary(tool, job)
            else:
                rec["error"] = job.get("error")
        except ValueError as e:
            rec.update(status="rejected", error=str(e))
        out["runs"][rid] = rec
        print(rid, rec["status"])
    # DNA transforms: EMBOSS revseq / transeq (same programs the UI's seqtools.js is cross-checked against)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        w = pathlib.Path(t)
        out["dna_transforms"] = {
            "demo_orf_length_nt": len(DEMO),
            "transeq_frame1": emboss_run("transeq", DEMO, w, []),
            "revseq": emboss_run("revseq", DEMO, w, []),
            "variant_positions": MUT_POS,
            "transeq_variant_frame1": emboss_run("transeq", MUT, w, []),
        }
    (EX / "EXPECTED.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
