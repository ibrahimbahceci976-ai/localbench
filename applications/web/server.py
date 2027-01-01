"""LocalBench local web application (standard library only, binds 127.0.0.1).

Guided and Expert modes are two views over ONE execution API:
  GET  /api/tools                  tool specs (+ guided overlay, status labels)
  GET  /api/examples               example data sets (examples/manifest.json, texts included)
  GET  /api/protocols              protocol packs: ordered runs over this same job API
  GET  /api/protocols/<id>         one pack (+ own_plan: which steps fit a sequence the user brings)
  POST /api/protocols/<id>/steps/<step>   {} | {example} | {text} -> one real job, compared when the
                                   pack's own input was used (library/protocols/*.json)
  POST /api/jobs                   {tool, params, inputs, mode} -> job
  GET  /api/jobs                   recent jobs
  GET  /api/jobs/<id>              job + parsed results + raw outputs + graphs
  POST /api/jobs/<id>/cancel
  GET  /api/jobs/<id>/export/<fmt> json | csv | html | zip  (identical for identical configurations)
  GET  /api/status                 platform / research status
  GET  /api/tools/native           native tool specs (+ method, references, validation, interface contract)
  GET  /api/native/examples        synthetic example inputs for the native tools
  GET  /api/resources              job admission gate (CPU slots, memory budget)
  GET  /api/jobs/<id>/file/<name>  one input/output file recorded in the job (e.g. mobile_superposed.pdb)
  GET  /api/jobs/<id>/evidence     localbench.evidence record (with independent cross-checks where available)
  GET  /api/ai/status              local model layer: endpoint, profile, hardware fit, is a model answering
  POST /api/why                    {job_id, question} -> evidence-locked explanation of a primer job's card;
                                   503 with a reason when no local model answers (the interface degrades)
  POST /api/files/preview          {name, data_b64} -> read-only file preview + field report (file never stored)
  POST /api/projects/validate      {project} -> normalised localbench.project JSON
  POST /api/opencloning/export     {project} -> {opencloning, report}
  POST /api/opencloning/import     {data} -> {project, report}
  GET  /static/vendor/molstar/*    Mol* viewer, only if fetched locally (tools/fetch_molstar.py); loaded lazily
  GET  /static/vendor/seqviz/*     SeqViz map viewer, only if fetched locally (tools/fetch_seqviz.py)
Sequence data never leaves this machine.
"""
from __future__ import annotations

import argparse
import base64
import hmac
import json
import os
import pathlib
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(HERE))

from localbench import crosscheck, evidence, formats, inventory, parsers, protocols, report  # noqa: E402
from localbench import examples as example_sets  # noqa: E402
from localbench import project as projects  # noqa: E402
from localbench.adapters import opencloning  # noqa: E402
from localbench.ai import connector as ai_connector, why as ai_why  # noqa: E402
from localbench.backends import emboss as emboss_backend  # noqa: E402
from localbench.checkpoint import Checkpoints  # noqa: E402
from localbench.jobs import JobManager  # noqa: E402
from localbench.native import examples_data, registry as native  # noqa: E402
from localbench.native.base import ToolError  # noqa: E402
from localbench.registry.catalog import Catalog  # noqa: E402
from localbench.research.abliteration import AbliterationClient  # noqa: E402
import exports  # noqa: E402

CATALOG = Catalog()
JOBS = JobManager(workers=2, catalog=CATALOG)
MAX_BODY = 30_000_000          # base64 file previews (formats.MAX_FILE_BYTES = 20 MB) need more than JSON jobs
DRAIN_MAX = 1_000_000          # of a refused request's body, how much is read and discarded before closing
PROTOCOL_STEP_TIMEOUT = 180     # one protocol step is one ordinary job; jobs carry their own timeout too
# fixed whitelist of UI assets (no path is ever built from the request)
STATIC = {"/static/app.css": ("app.css", "text/css"), "/static/app.js": ("app.js", "text/javascript"),
          "/static/seqtools.js": ("seqtools.js", "text/javascript"), "/static/labkit.js": ("labkit.js", "text/javascript"),
          "/static/nativetools.js": ("nativetools.js", "text/javascript"),
          "/static/protocol.js": ("protocol.js", "text/javascript"),
          "/static/plasmid.js": ("plasmid.js", "text/javascript"),
          "/static/digest.js": ("digest.js", "text/javascript"),
          "/static/orf.js": ("orf.js", "text/javascript"),
          "/static/primer.js": ("primer.js", "text/javascript"),
          "/static/cloning.js": ("cloning.js", "text/javascript"),
          "/static/compare.js": ("compare.js", "text/javascript"),
          "/static/labcalc.js": ("labcalc.js", "text/javascript"),
          "/static/inventory.js": ("inventory.js", "text/javascript"),
          "/static/codon.js": ("codon.js", "text/javascript"),
          "/static/primerqc.js": ("primerqc.js", "text/javascript"),
          "/static/mutagenesis.js": ("mutagenesis.js", "text/javascript"),
          "/static/sanger.js": ("sanger.js", "text/javascript"),
          "/static/assembly.js": ("assembly.js", "text/javascript"),
          "/static/msa.js": ("msa.js", "text/javascript"),
          "/static/blast.js": ("blast.js", "text/javascript"),
          "/static/accession.js": ("accession.js", "text/javascript"),
          "/static/why.js": ("why.js", "text/javascript")}
# Content-Security-Policy for the HTML pages. Everything (script, style, font, fetch/XHR, image) may only come from this
# server: even a vendored library that tries to reach Google Fonts, NCBI or a CORS proxy (SeqViz bundles such code)
# is stopped by the browser. 'unsafe-eval' is required by Mol* (WebAssembly / new Function); the classic page keeps
# its inline script. No external origin is ever allowed.
CSP = ("default-src 'none'; script-src 'self' 'unsafe-eval' blob:; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' blob: data:; worker-src 'self' blob:; "
       "object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
CSP_CLASSIC = CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'")
# optional, locally fetched viewer (never committed, never loaded from the network by the page)
VENDOR = {"/static/vendor/molstar/molstar.js": ("vendor/molstar/molstar.js", "text/javascript"),
          "/static/vendor/molstar/molstar.css": ("vendor/molstar/molstar.css", "text/css"),
          # SeqViz map viewer (MIT, React bundled): tools/fetch_seqviz.py; page loads it lazily, only for a map view
          "/static/vendor/seqviz/seqviz.min.js": ("vendor/seqviz/seqviz.min.js", "text/javascript"),
          "/static/vendor/seqviz/seqviz.min.js.LICENSE.txt": ("vendor/seqviz/seqviz.min.js.LICENSE.txt", "text/plain"),
          "/static/vendor/seqviz/LICENSE.seqviz.txt": ("vendor/seqviz/LICENSE.seqviz.txt", "text/plain")}
# Open Vector Editor (MIT): tools/fetch_ove.py. The exact same fixed file list as the fetch script, nothing else is served.
_OVE_TYPES = {"js": "text/javascript", "css": "text/css", "woff": "font/woff", "woff2": "font/woff2", "ttf": "font/ttf"}
for _n in ("open-vector-editor.min.js", "main.css", "icons-16.13933033.ttf", "icons-16.1645f50f.woff",
           "icons-20.1ef633d3.woff", "icons-20.57b3e708.ttf", "ubuntu-mono-all-400-normal.c879328b.woff",
           "ubuntu-mono-cyrillic-400-normal.c367f416.woff2", "ubuntu-mono-cyrillic-ext-400-normal.eda1c494.woff2",
           "ubuntu-mono-greek-400-normal.22f3bfc9.woff2", "ubuntu-mono-greek-ext-400-normal.b3459900.woff2",
           "ubuntu-mono-latin-400-normal.18e32d9d.woff2", "ubuntu-mono-latin-ext-400-normal.b56e2315.woff2"):
    VENDOR["/static/vendor/ove/" + _n] = ("vendor/ove/" + _n, _OVE_TYPES[_n.rsplit(".", 1)[1]])
VENDOR["/static/vendor/ove/LICENSE.ove.txt"] = ("vendor/ove/LICENSE.ove.txt", "text/plain")


def examples() -> dict:
    """Example data sets as described in examples/manifest.json (one place to add a new one)."""
    return example_sets.load()


def native_examples() -> dict:
    s = examples_data.structure_examples()
    return {"native.superpose": {"helix": {"label": "Sentetik heliks: hareketli kopya üzerine (yapay veri)",
                                           "inputs": {"mobile": s["helix_b"], "target": s["helix_a"]}},
                                 "dimer": {"label": "Sentetik dimer: B zinciri A üzerine (yapay veri)",
                                           "inputs": {"mobile": s["dimer"], "target": s["dimer"]},
                                           "params": {"mobile_chain": "B", "target_chain": "A"}}},
            "native.conservation": {"alignment": {"label": "Sentetik protein hizalaması (yapay veri)",
                                                  "inputs": {"alignment": examples_data.ALIGNMENT}}},
            "native.restriction": {"plasmid": {"label": "Sentetik plazmit: EcoRI + HindIII + BamHI (yapay veri)",
                                               "inputs": {"sequence": examples_data.plasmid_fasta()},
                                               "params": {"enzymes": "EcoRI,HindIII,BamHI", "circular": True}}},
            "native.orf": {"demo": {"label": "Sentetik ORF dizisi: 285 nt, çerçeve +1'de 94 aa (yapay veri)",
                                    "inputs": {"sequence": examples_data.orf_demo_fasta()},
                                    "params": {"min_aa": 30, "genetic_code": "1"}}},
            "native.primer": {"pair": {"label": "Sentetik primer çifti: 20 nt, Tm farkı 0,07 °C (yapay veri)",
                                       "inputs": {"primers": examples_data.primer_demo_fasta()},
                                       "params": {"na_mm": 50.0, "dnac1_nm": 25.0, "dnac2_nm": 25.0,
                                                  "max_tm_diff_c": 5.0}}},
            "native.primerqc": {
                "problem": {"label": "Sentetik sorunlu çift: saç tokası + 3' ucu tutunan primer-dimer (yapay veri)",
                            "inputs": {"primers": examples_data.primerqc_demo_fasta()},
                            "params": {"assay": "standard", "temp_c": 37.0, "na_mm": 50.0,
                                       "min_stem_bp": 3, "min_loop_nt": 3, "hairpin_dg_limit": -2.0,
                                       "dimer_dg_limit": -9.0, "dimer_3p_dg_limit": -5.0, "amplicon_bp": 0}},
                "clean": {"label": "Sentetik temiz çift: 20 nt, Tm farkı 0,07 °C (yapay veri)",
                          "inputs": {"primers": examples_data.primer_demo_fasta()},
                          "params": {"assay": "standard", "temp_c": 37.0, "na_mm": 50.0,
                                     "min_stem_bp": 3, "min_loop_nt": 3, "hairpin_dg_limit": -2.0,
                                     "dimer_dg_limit": -9.0, "dimer_3p_dg_limit": -5.0, "amplicon_bp": 0}}},
            "native.mutagenesis": {
                "point": {"label": "Sentetik CDS (297 nt): K42A nokta mutasyonu, QuikChange çifti (yapay veri)",
                          "inputs": {"sequence": examples_data.mutagenesis_demo_fasta()},
                          "params": {"edit_type": "substitution",
                                     "position": examples_data.MUTAGENESIS_DEMO_POSITION,
                                     "new_bases": "GCA", "method": "complementary", "min_flank_nt": 12,
                                     "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}},
                "insertion": {"label": "Sentetik CDS (297 nt): 6 nt çerçeve içi ekleme, kısmi örtüşme (yapay veri)",
                              "inputs": {"sequence": examples_data.mutagenesis_demo_fasta()},
                              "params": {"edit_type": "insertion",
                                         "position": examples_data.MUTAGENESIS_DEMO_POSITION - 1,
                                         "new_bases": "GGTGGC", "method": "partial_overlap", "min_flank_nt": 15,
                                         "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}},
                "deletion": {"label": "Sentetik CDS (297 nt): 3 nt kodon silme (yapay veri)",
                             "inputs": {"sequence": examples_data.mutagenesis_demo_fasta()},
                             "params": {"edit_type": "deletion",
                                        "position": examples_data.MUTAGENESIS_DEMO_POSITION,
                                        "delete_len": 3, "method": "partial_overlap", "min_flank_nt": 15,
                                        "max_primer_len": 45, "min_tm_vendor_c": 78.0, "cds_start": 1}}},
            "native.ligation": {"directional": {
                "label": "Sentetik vektör (2400 bp) + 720 bp insert: EcoRI/HindIII yönlü klonlama (yapay veri)",
                "inputs": {"vector": examples_data.cloning_vector_fasta(),
                           "insert": examples_data.insert_fasta()},
                "params": {"enzymes": "EcoRI,HindIII", "vector_circular": True, "insert_circular": False,
                           "dephosphorylated": True, "allow_blunt": False}}},
            "native.codon": {"cds": {
                "label": "Sentetik 210 nt CDS: nadir E. coli kodonları + EcoRI/BamHI/HindIII/BsaI + 9xA (yapay veri)",
                "inputs": {"sequence": examples_data.codon_demo_fasta()},
                "params": {"host": "e_coli_316407", "method": "use_best_codon",
                           "gc_min": 0.35, "gc_max": 0.65, "gc_window": 50,
                           "avoid_enzymes": "EcoRI,BamHI,HindIII,BsaI", "max_homopolymer": 5, "seed": 42}}},
            "native.sanger": {
                "reference": {
                    "label": "Sentetik .ab1 izi (462 çağrı) + 520 nt referans: bir nokta farkı (yapay veri)",
                    "inputs": {"trace": examples_data.sanger_demo_trace_base64(),
                               "reference": examples_data.sanger_reference_fasta()},
                    "params": {"orientation": "auto", "trim_cutoff": 0.05, "trim_min_len": 20,
                               "min_variant_qv": 20, "secondary_peak_ratio": 0.25}},
                "quality": {
                    "label": "Aynı sentetik iz, referanssız: yalnız kalite ve kırpma raporu (yapay veri)",
                    "inputs": {"trace": examples_data.sanger_demo_trace_base64()},
                    "params": {"orientation": "auto", "trim_cutoff": 0.05, "trim_min_len": 20,
                               "min_variant_qv": 20, "secondary_peak_ratio": 0.25}}},
            "native.pcr": {
                "plain": {
                    "label": "Sentetik vektör (2400 bp, dairesel) + eşleşmiş 20 nt çift: 313 bp ürün (yapay veri)",
                    "inputs": {"template": examples_data.pcr_template_fasta(),
                               "primers": examples_data.pcr_primers_fasta()},
                    "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000,
                               "na_mm": 50.0, "dnac1_nm": 25.0, "dnac2_nm": 25.0}},
                "tailed": {
                    "label": "Aynı çift, 5' kuyruklu: ürüne EcoRI + HindIII ekler, 329 bp (yapay veri)",
                    "inputs": {"template": examples_data.pcr_template_fasta(),
                               "primers": examples_data.pcr_tailed_primers_fasta()},
                    "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000,
                               "na_mm": 50.0, "dnac1_nm": 25.0, "dnac2_nm": 25.0}}},
            "native.assembly": {
                "gibson": {
                    "label": "Üç sentetik parça, 25 bp homoloji kollu: 855 bp dairesel Gibson ürünü (yapay veri)",
                    "inputs": {"fragments": examples_data.gibson_fragments_fasta()},
                    "params": {"method": "gibson", "product_topology": "circular", "min_overlap": 15,
                               "fragments_circular": False, "allow_flip": True, "na_mm": 50.0}},
                "goldengate": {
                    "label": "Omurga + iki parça, iki ucu BsaI: 1992 bp Golden Gate halkası (yapay veri)",
                    "inputs": {"fragments": examples_data.goldengate_fragments_fasta()},
                    "params": {"method": "goldengate", "enzyme": "BsaI", "product_topology": "circular",
                               "fragments_circular": False, "allow_flip": True, "na_mm": 50.0}}},
            "native.msa": {
                "protein": {
                    "label": "Sentetik protein ailesi: bir atadan türetilmiş 5 dizi (~150 aa), BLOSUM62 "
                             "(yapay veri)",
                    "inputs": {"sequences": examples_data.msa_protein_fasta()},
                    "params": {"seq_type": "auto", "matrix": "BLOSUM62", "gap_open": -11, "gap_extend": -1,
                               "distance": "kmer"}},
                "dna": {
                    "label": "Sentetik nükleotid ailesi: 4 dizi (~240 nt), ikili hizalama mesafeleriyle ağaç "
                             "(yapay veri)",
                    "inputs": {"sequences": examples_data.msa_dna_fasta()},
                    "params": {"seq_type": "dna", "match": 5, "mismatch": -4, "gap_open": -10,
                               "gap_extend": -1, "distance": "alignment"}}},
            "native.blast": {
                "nucleotide": {
                    "label": "Sentetik kitaplık (3 dizi) + 4 sorgu: tam eşleşme, ters tümleyen, 22 nt kısa "
                             "primer ve isabetsiz dizi (yapay veri)",
                    "inputs": {"query": examples_data.blast_query_fasta(),
                               "subject": examples_data.blast_subject_fasta()},
                    "params": {"program": "auto", "task": "auto", "evalue": 1e-5, "max_targets": 50,
                               "min_identity": 0.0, "min_coverage": 0.0, "word_size": 0, "strand": "both",
                               "filter_low_complexity": True}},
                "protein": {
                    "label": "Sentetik protein ailesi (5 dizi) + en uzak üyeden 70 aa'lık dilim: blastp "
                             "(yapay veri)",
                    "inputs": {"query": examples_data.blast_protein_query_fasta(),
                               "subject": examples_data.blast_protein_subject_fasta()},
                    "params": {"program": "blastp", "task": "auto", "evalue": 1e-5, "max_targets": 50,
                               "min_identity": 0.0, "min_coverage": 0.0, "word_size": 0, "strand": "both",
                               "filter_low_complexity": True}}},
            "native.accession": {
                "genbank": {
                    "label": "İki sentetik GenBank kaydı (NM_999999.1 + XX999999.2): biri sürüm "
                             "uyuşmazlığı, biri eşleşme (yapay veri)",
                    "inputs": {"record": examples_data.accession_genbank_records()},
                    "params": {"accessions": "NM_999999.1\nXX999999.1\nP04637",
                               "database": "auto", "fetch_format": "auto", "strict_version": True}},
                "uniprot": {
                    "label": "Sentetik UniProt düz metni (P99999): CRC64 sağlaması ve ikincil "
                             "accession denetimi (yapay veri)",
                    "inputs": {"record": examples_data.accession_uniprot_record()},
                    "params": {"accessions": "P99999\nQ99998\nSYNTH_LOCBE",
                               "database": "auto", "fetch_format": "uniprot-text",
                               "strict_version": True}},
                "plan": {
                    "label": "Kayıt yok: yalnız biçim denetimi ve indirme planı (NM_000546.6, P04637, "
                             "1TUP)",
                    "inputs": {},
                    "params": {"accessions": "NM_000546.6 P04637 1TUP",
                               "database": "auto", "fetch_format": "auto", "strict_version": True}}}}


def native_codon_hosts() -> dict:
    """Locally bundled offline codon tables and limits for native.codon."""
    from localbench.native import codon as cd
    avail, reason = cd.dependencies_status()
    return {"available": avail, "unavailable_reason": reason,
            "hosts": cd.available_hosts(), "methods": list(cd.METHODS),
            "max_enzymes": cd.MAX_ENZYMES, "min_cds_nt": cd.MIN_CDS_NT, "max_cds_nt": cd.MAX_CDS_NT}


def native_blast_status() -> dict:
    """Whether NCBI BLAST+ is installed here, with the limits of native.blast for the panel to show.

    BLAST+ is public domain but is not shipped with LocalBench, so the panel has to be able to say 'not
    installed, here is where to put it' before the user types a sequence. No path outside the install
    prefix is published and no version string is invented: an absent program simply reports null.
    """
    from localbench.backends import blast as bk
    from localbench.native import blast as bl
    st = bk.status()
    return {"available": st["available"], "version": st["version"],
            # names only: which programs were found, not where they live on this disk
            "programs": sorted(p for p, path in st["programs"].items() if path),
            "searched": st["searched"], "usage_report": st["usage_report"], "network": st["network"],
            "hint": "NCBI BLAST+ kamu malıdır ama LocalBench ile dağıtılmaz. Kurun ve REA_BLAST_PREFIX "
                    "değişkenini ayarlayın ya da ikili dosyaları references/ncbi-blast/bin altına koyun.",
            "limits": {"max_queries": bl.MAX_QUERIES, "max_subjects": bl.MAX_SUBJECTS,
                       "max_query_length": bl.MAX_QUERY_LENGTH, "max_subject_length": bl.MAX_SUBJECT_LENGTH,
                       "max_query_total": bl.MAX_QUERY_TOTAL, "max_subject_total": bl.MAX_SUBJECT_TOTAL,
                       "timeout_s": bl.TIMEOUT_S, "short_query": bl.SHORT_QUERY},
            "tasks": list(bl.TASKS), "programs_offered": list(bl.PROGRAMS), "strands": list(bl.STRANDS),
            "word_limits": {k: list(v) for k, v in bl.WORD_LIMITS.items()}}


def native_accession_formats() -> dict:
    """The identifier rules and provider policies of native.accession, straight from the engine.

    The panel must be able to explain *why* a string was accepted, rejected or called ambiguous, and it
    must say plainly that nothing is downloaded. Keeping the rules here means the interface never holds
    its own copy of an accession pattern that could drift from the engine's.
    """
    from localbench.native import accession as ac
    return {"network": "none", "network_note": ac.TOOL.spec.status["network"],
            "formats": [{"key": k, "pattern": p, "molecule": m, "label": lab, "versioned": v, "rule": r}
                        for k, p, m, lab, v, r in ac.PATTERNS],
            "prefixes": [{"prefix": p, "label": lab, "databases": list(keys)}
                         for p, lab, keys in ac.ID_PREFIXES],
            "databases": list(ac.DATABASES), "fetch_formats": list(ac.FETCH_FORMATS),
            "risk_types": list(ac.RISK_TYPES),
            "policies": {"ncbi": ac.NCBI_POLICY, "uniprot": ac.UNIPROT_POLICY, "rcsb": ac.RCSB_POLICY},
            "limits": {"max_accessions": ac.MAX_ACCESSIONS,
                       "max_accession_length": ac.MAX_ACCESSION_LENGTH,
                       "max_record_chars": ac.MAX_RECORD_CHARS, "max_records": ac.MAX_RECORDS,
                       "max_sequence_length": ac.MAX_SEQUENCE_LENGTH}}


def native_enzymes() -> dict:
    """The enzyme table of native.restriction, so the UI never keeps its own copy of these facts."""
    from localbench.native import restriction as rx
    items = []
    for name in sorted(rx.ENZYMES):
        e = rx.ENZYMES[name]
        ov = e["rcut"] - e["fcut"]
        items.append({"name": name, "site": e["site"], "type": e["type"], "length": len(e["site"]),
                      "fcut": e["fcut"], "rcut": e["rcut"], "overhang": ov,
                      "end": "5' overhang" if ov > 0 else "3' overhang" if ov < 0 else "blunt",
                      "palindromic": rx.is_palindromic(e)})
    return {"enzymes": items, "max_per_digest": rx.MAX_ENZYMES, "ladders": sorted(rx.LADDERS),
            "note": _RAW_ENZYME_NOTE}


_RAW_ENZYME_NOTE = ("Tanıma dizileri ve kesim ofsetleri katalog bilgisidir; her kayıt Bio.Restriction ile "
                    "test edilir. REBASE dosyası dağıtılmaz.")


def tool_status(spec) -> dict:
    return {"reference": "verified" if emboss_backend.available(spec.name) else "unavailable",
            "reference_note": "EMBOSS 6.6.0 built from official source; 23 golden cases reproduce byte-for-byte",
            "independent_impl": "not started — awaiting approval of Abliteration research budget",
            "acd_unsupported": [f"{p.name}: {u}" for p in spec.params for u in p.unsupported]}


def tools_payload():
    out = []
    for s in CATALOG.all():
        d = s.to_dict()
        d["status"] = tool_status(s)
        out.append(d)
    return out


def job_input_texts(job: dict) -> dict:
    """Original input texts of a job: named input_files for native tools, the *.fasta files for EMBOSS jobs."""
    d = ROOT / job["out_dir"]
    if job.get("input_files"):
        return {n: (d / f).read_text(encoding="utf-8") for n, f in sorted(job["input_files"].items())}
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(d.glob("*.fasta"))}


def job_evidence(job: dict) -> dict:
    """Evidence for a job, cached as evidence.json in the job directory (computed once, deterministic id)."""
    d = ROOT / job["out_dir"]
    cache = d / "evidence.json"
    if cache.exists() and job["status"] in ("done", "failed", "cancelled"):
        return json.loads(cache.read_text(encoding="utf-8"))
    texts = job_input_texts(job)
    payload = exports.scientific_payload(job) if job["status"] == "done" else {}
    rec = evidence.from_job(job, payload, texts, crosscheck.for_job(job, payload, texts))
    if job["status"] in ("done", "failed", "cancelled"):
        cache.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    return rec


def why_answer(body: dict) -> tuple[int, dict]:
    """Explain one finished primer job's evidence card (Phase 3.3).

    The card is built by the same job_evidence() the download button serves, so the assistant reads exactly
    what the user can read. Nothing else is sent to the model: no sequence, no file, no other job.

    The three questions this endpoint accepts are answered by rule, from the card's structure, with no model
    call at all (why.RULE_KINDS) -- measurement showed the 3B model losing two of the three. The model arm is
    reached only through why.explain(question_text=...), which this endpoint does not expose.
    """
    try:
        job = JOBS.get(str(body.get("job_id") or body.get("job") or ""))
    except KeyError:
        return 404, {"error": "not found", "reason": "job_not_found"}
    # Each 400 carries its own reason: the panel maps a bare 400 to "this tool is not supported", which was the
    # wrong sentence for a bad question key (third review, minor finding).
    if job["tool"] not in ai_why.ALLOWED_TOOLS:
        return 400, {"error": f"the 'Neden?' assistant answers for {', '.join(ai_why.ALLOWED_TOOLS)} only",
                     "reason": "tool_not_allowed", "tool": job["tool"]}
    if job["status"] != "done":
        return 409, {"error": "job not finished", "reason": "job_not_finished"}
    question = str(body.get("question") or ai_why.DEFAULT_QUESTION)
    if question not in ai_why.QUESTIONS:
        return 400, {"error": f"question must be one of: {', '.join(ai_why.QUESTIONS)}",
                     "reason": "bad_question", "question": question}
    # include_raw stays off: the model's own reply is an id list, it is not rendered by anything, and a field in
    # this response is a field that ends up on a screen. validation/ai_eval asks for it, the interface does not.
    out = ai_why.explain(job_evidence(job), question=question)
    # 'unavailable' is a normal state, not a server fault: no model is running on this machine.
    return (503 if out["status"] == "unavailable" else 200), out


def run_protocol_step(pid: str, sid: str, body: dict) -> dict:
    """Run one protocol step as an ordinary job and, when the pack's own input was used, compare it.

    There is no separate test path: the step goes through JobManager exactly like a run started from
    the bench, so a protocol result and a hand-started run of the same configuration are the same job.
    An input the engine refuses is not an error of the protocol — for a scenario step it is the
    expected outcome, so it is reported as status "rejected" with the engine's message.
    """
    pack = protocols.load(pid)                       # KeyError -> 404
    if pack.get("pack_type", "run") == "wetlab":
        raise ValueError("wet-lab checklist protocols are followed at the bench and do not run backend jobs")
    step = protocols.step(pack, sid)                 # KeyError -> 404
    # only an empty body means "the pack's own example": a malformed field is reported, never silently
    # turned into a self-check run of a different sequence
    own = None
    if "text" in body:
        if not isinstance(body["text"], str):
            raise ValueError("'text' must be a sequence as text")
        own = ("text", body["text"])
    elif "example" in body:
        if not isinstance(body["example"], str) or not body["example"].strip():
            raise ValueError("'example' must be the id of an example")
        own = ("example", body["example"].strip())
    extra = set(body) - {"text", "example"}
    if extra:
        raise ValueError("unexpected field(s): " + ", ".join(sorted(extra)))
    inputs, source = protocols.resolve_inputs(step, own, example_sets.load())
    out = {"protocol": pack["id"], "step": step["id"], "tool": step["tool"], "params": step["params"],
           "scenario": bool(step.get("scenario")), "input": source, "compared": own is None}
    try:
        job = JOBS.wait(JOBS.submit(step["tool"], step["params"], inputs, "expert")["id"],
                        timeout=PROTOCOL_STEP_TIMEOUT)
    except ValueError as e:                          # input refused before any process started
        actual = {"status": "rejected", "error": str(e), "warnings": [], "results": None}
    except ToolError as e:                           # native tools report typed errors
        actual = {"status": "rejected", "error": e.message, "warnings": [], "results": None}
    else:
        results = exports.scientific_payload(job)["results"] if job["status"] == "done" else None
        actual = {"status": job["status"], "error": job.get("error"),
                  "warnings": job.get("warnings") or [], "results": results}
        out.update(job_id=job["id"], runtime_s=job.get("runtime_s"), peak_mem_mb=job.get("peak_mem_mb"),
                   config_hash=(job.get("config") or {}).get("config_hash"))
    out.update(status=actual["status"], error=actual["error"],
               warnings=actual["warnings"], results=actual["results"])
    if own is None:
        out["expect"] = step["expect"]
        out["check"] = protocols.compare(step["expect"], actual, pack.get("tolerance", protocols.TOLERANCE))
    return out


def job_payload(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if job["status"] == "done":
        p = exports.scientific_payload(job)
        job["results"], job["graphs"], job["raw_outputs"] = p["results"], p["graphs"], p["raw_outputs"]
        d = ROOT / job["out_dir"]
        job["stderr"] = (d / "stderr.txt").read_text(encoding="latin-1") if (d / "stderr.txt").exists() else ""
    if job["status"] in ("done", "failed"):
        try:
            job["evidence"] = job_evidence(job)
        except Exception as e:  # noqa: BLE001 — evidence must never break the scientific result
            job["evidence_error"] = str(e)
    return job


# Private academic demo: when REA_DEMO_PASSWORD is set (never stored in files), every request needs HTTP Basic
# auth with that password (any user name). Unset = local use only (the server then refuses non-loopback binds).
DEMO_PASSWORD = os.environ.get("REA_DEMO_PASSWORD", "")

# Binding to 127.0.0.1 keeps other machines out, but not other web sites: a page the user opens in the same browser
# can reach this server, because the browser — not the attacker — makes the request. Three cheap checks close that
# door, and each has its own regression test (tests/test_local_access.py):
#   Host         the request must address this server by a loopback name. Stops DNS rebinding, where a hostile
#                domain is made to resolve to 127.0.0.1 so the browser treats our answers as that domain's data.
#   Origin       a state-changing request may not be started by another site (plain cross-site POST, CSRF).
#   Content-Type a state-changing request must be application/json, which an HTML form cannot send cross-site.
# A request without a Host header is allowed: browsers always send one, so this only keeps simple local clients
# (curl --http1.0, a socket test) working, and a program already running on this machine needs no rebinding trick.
# A request with *two* Host headers is refused with 400 (RFC 9112 3.2): which one counts would be a guess.
# REA_ALLOWED_HOSTS adds further names for the private demo (REA_DEMO_PASSWORD), e.g. a machine name on a LAN.
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")
BIND_HOST = "127.0.0.1"          # set by main() from --host; the Host/Origin allowlist is built from it


def _has_port(authority: str) -> bool:
    """True when a host authority already includes an explicit port (e.g. 'localhost:9000', '[::1]:9000')."""
    if authority.startswith("["):
        return "]:" in authority
    return authority.count(":") == 1


def _local_host_names() -> set:
    """Loopback and explicit --host bind names (never wildcard 0.0.0.0 / ::)."""
    names = set(LOOPBACK_HOSTS)
    if BIND_HOST and BIND_HOST not in ("0.0.0.0", "::"):
        names.add(f"[{BIND_HOST}]" if ":" in BIND_HOST else BIND_HOST)
    return {n.lower() for n in names}


def _extra_allowed_hosts() -> set:
    """Explicit external authorities configured via REA_ALLOWED_HOSTS (tunnel, Docker port-map, HF Space, LAN)."""
    return {h.strip().lower() for h in os.environ.get("REA_ALLOWED_HOSTS", "").split(",") if h.strip()}


def host_names() -> set:
    """All configured host entries (local bare names plus REA_ALLOWED_HOSTS authorities)."""
    return _local_host_names() | _extra_allowed_hosts()


def allowed_hosts(port: int) -> frozenset:
    """Host header values this server answers to.

    Local names accept both bare and `:{port}`. An REA_ALLOWED_HOSTS entry that already carries a port
    (e.g. `localhost:9000` for Docker `-p 9000:8770`) is kept as-is without appending `:{port}` a second time.
    """
    out = set()
    for n in _local_host_names():
        out.add(n)
        if not _has_port(n):
            out.add(f"{n}:{port}")
    for h in _extra_allowed_hosts():
        out.add(h)
        if not _has_port(h):
            out.add(f"{h}:{port}")
    return frozenset(out)


def allowed_origins(port: int) -> frozenset:
    """Origin authority values that are this interface itself.

    For local loopback/bind names, the port is required (unless listening on 80/443) so a bare `http://localhost`
    served by another process on port 80 cannot POST here. Entries explicitly listed in REA_ALLOWED_HOSTS represent
    external authorities (such as HTTPS tunnel/HF Space hostnames where browsers omit :443, or Docker mapped ports
    like `localhost:9000`), so they are matched directly without forcing the internal `:{port}`.
    """
    local = _local_host_names()
    out = {n if _has_port(n) else f"{n}:{port}" for n in local}
    if port in (80, 443):
        out |= local
    for h in _extra_allowed_hosts():
        out.add(h)
        if not _has_port(h):
            out.add(f"{h}:{port}")
    return frozenset(out)


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalBench/0.1"

    def log_message(self, *a):
        pass

    def _hosts(self) -> frozenset:
        return allowed_hosts(self.server.server_address[1])

    def _local_host(self) -> bool:
        """The request must address this server by a loopback name (DNS rebinding guard)."""
        values = self.headers.get_all("Host") or []
        if len(values) > 1:
            # RFC 9112 3.2: a request with more than one Host field is malformed. headers.get() would return the
            # first one, while a proxy in front of us may well route by the second -- so neither is checked, the
            # request is refused.
            self._send(400, {"error": "more than one Host header"})
            return False
        host = (values[0] if values else "").strip().lower()
        if not host or host in self._hosts():
            return True
        self._send(403, {"error": "this server answers only on localhost"})
        return False

    def _same_origin(self) -> bool:
        """A state-changing request may not come from another site. 'null' (sandboxed/file://) counts as another."""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True                                  # same-origin GET-like client, or a non-browser caller
        scheme, sep, host = origin.partition("://")
        if sep and scheme.lower() in ("http", "https") and host.lower() in allowed_origins(
                self.server.server_address[1]):
            return True
        self._send(403, {"error": "cross-site request refused"})
        return False

    def _json_body_type(self) -> bool:
        """Content-Type must be application/json: an HTML form can only send the three 'simple' types."""
        ctype = (self.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
        if ctype == "application/json":
            return True
        self._send(415, {"error": "Content-Type must be application/json"})
        return False

    def _authorized(self) -> bool:
        if not DEMO_PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                pw = base64.b64decode(h[6:]).decode("utf-8").partition(":")[2]
            except (ValueError, UnicodeDecodeError):
                pw = ""
            if hmac.compare_digest(pw.encode(), DEMO_PASSWORD.encode()):
                return True
        self._send(401, {"error": "authentication required"}, extra={"WWW-Authenticate": 'Basic realm="LocalBench demo"'})
        return False

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text/", "application/json")) else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        headers = {"Content-Security-Policy": CSP} if ctype == "text/html" else {}
        headers.update(extra or {})          # one value per header: a second CSP header would only intersect
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._local_host() or not self._authorized():
            return
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self._send(200, (HERE / "static" / "index.html").read_text(encoding="utf-8"), "text/html")
            if path == "/classic":   # previous single-page UI, kept unchanged
                return self._send(200, (HERE / "static" / "classic.html").read_text(encoding="utf-8"), "text/html",
                                  {"Content-Security-Policy": CSP_CLASSIC})
            if path in STATIC:
                name, ctype = STATIC[path]
                return self._send(200, (HERE / "static" / name).read_text(encoding="utf-8"), ctype)
            if path in VENDOR:
                name, ctype = VENDOR[path]
                f = HERE / "static" / name
                if not f.is_file():
                    return self._send(404, {"error": "viewer not installed; run tools/fetch_molstar.py, tools/fetch_seqviz.py or tools/fetch_ove.py"})
                return self._send(200, f.read_bytes(), ctype, {"Cache-Control": "max-age=86400"})
            if path == "/api/tools":
                return self._send(200, tools_payload())
            if path == "/api/tools/native":
                return self._send(200, [native.describe(t) for t in native.ids()])
            if path == "/api/native/examples":
                return self._send(200, native_examples())
            if path == "/api/native/enzymes":
                return self._send(200, native_enzymes())
            if path == "/api/native/codon/hosts":
                return self._send(200, native_codon_hosts())
            if path == "/api/native/blast/status":
                return self._send(200, native_blast_status())
            if path == "/api/native/accession/formats":
                return self._send(200, native_accession_formats())
            if path == "/api/resources":
                return self._send(200, JOBS.gate.status())
            if path == "/api/ai/status":
                # never fails: the interface needs to know *why* the assistant is off, not just that it is.
                # ?probe=0 answers from config alone, without trying to reach the model server: the "Neden?"
                # panel reads that one before its first question, because a rule answer needs no server and
                # must not wait ~2 s for a connection that will be refused (third review, minor finding).
                probe = parse_qs(urlparse(self.path).query).get("probe", ["1"])[0] not in ("0", "false", "no")
                return self._send(200, {**ai_connector.status(probe=probe),
                                        "tools": list(ai_why.ALLOWED_TOOLS),
                                        "questions": ai_why.QUESTIONS,
                                        # the three buttons answer from the card by rule: they work whether or
                                        # not a model server is running, so the panel must not gate them on it
                                        "rule_questions": list(ai_why.RULE_KINDS)})
            if path == "/api/examples":
                return self._send(200, examples())
            if path == "/api/protocols":
                return self._send(200, protocols.catalogue())
            m = re.fullmatch(r"/api/protocols/([\w-]+)", path)
            if m:
                pack = protocols.load(m.group(1))
                # which steps fit a sequence the user brings; the interface turns the codes into text
                pack["own_plan"] = ({k: protocols.plan(pack, k) for k in ("protein", "dna")}
                                    if pack.get("pack_type", "run") == "run" else {})
                return self._send(200, pack)
            if path == "/api/inventory":
                qs = parse_qs(urlparse(self.path).query)
                return self._send(200, inventory.list_all(
                    JOBS.state,
                    q=(qs.get("q") or [""])[0],
                    kind=(qs.get("kind") or [""])[0],
                    scope=(qs.get("scope") or ["all"])[0],
                ))
            m = re.fullmatch(r"/api/inventory/artifact/(\d+)", path)
            if m:
                return self._send(200, inventory.get_artifact_record(JOBS.state, int(m.group(1))))
            m = re.fullmatch(r"/api/inventory/job/([\w-]+)", path)
            if m:
                return self._send(200, inventory.get_job_record(JOBS.state, m.group(1)))
            m = re.fullmatch(r"/api/inventory/([\w-]+)", path)
            if m:
                return self._send(200, inventory.get_item(JOBS.state, m.group(1)))
            if path == "/api/jobs":
                return self._send(200, [{k: j[k] for k in ("id", "tool", "mode", "status", "created", "runtime_s")}
                                        for j in JOBS.state.jobs(50)])
            if path == "/api/status":
                cp = Checkpoints(JOBS.state)
                return self._send(200, {"tools": {s.id: cp.summary(s.id) for s in CATALOG.all()},
                                        "research": AbliterationClient(JOBS.state).status(),
                                        "budgets": {s.id: JOBS.state.budget(s.id) for s in CATALOG.all()}})
            m = re.fullmatch(r"/api/jobs/([\w-]+)", path)
            if m:
                return self._send(200, job_payload(m.group(1)))
            m = re.fullmatch(r"/api/jobs/([\w-]+)/evidence", path)
            if m:
                job = JOBS.get(m.group(1))
                if job["status"] in ("queued", "running"):
                    return self._send(409, {"error": "job not finished"})
                return self._send(200, job_evidence(job), extra={
                    "Content-Disposition": f'attachment; filename="evidence_{job["id"]}.json"'})
            m = re.fullmatch(r"/api/jobs/([\w-]+)/report", path)
            if m:   # one-click standalone HTML run report (job record + evidence, no recomputation)
                job = JOBS.get(m.group(1))
                if job["status"] in ("queued", "running"):
                    return self._send(409, {"error": "job not finished"})
                ev = job_evidence(job)
                payload = exports.scientific_payload(job) if job["status"] == "done" else {}
                page = report.build(job, payload, ev, job_input_texts(job))
                cfg_hash = (job.get("config") or {}).get("config_hash") or "run"
                name = re.sub(r"[^\w.-]", "_", f"{job['tool'].split('.')[1]}_{cfg_hash}_report.html")
                disp = "attachment" if parse_qs(urlparse(self.path).query).get("download") == ["1"] else "inline"
                return self._send(200, page, "text/html", {"Content-Disposition": f'{disp}; filename="{name}"'})
            m = re.fullmatch(r"/api/jobs/([\w-]+)/file/([\w.-]+)", path)
            if m:   # one input or output file of a job; only names recorded in the job itself are served
                job = JOBS.get(m.group(1))
                allowed = set(job.get("outputs") or []) | set((job.get("input_files") or {}).values())
                if m.group(2) not in allowed or not (ROOT / job["out_dir"] / m.group(2)).is_file():
                    return self._send(404, {"error": "not found"})
                return self._send(200, (ROOT / job["out_dir"] / m.group(2)).read_bytes(), "text/plain",
                                  {"Content-Disposition": f'attachment; filename="{m.group(2)}"'})
            m = re.fullmatch(r"/api/jobs/([\w-]+)/export/(json|csv|html|zip)", path)
            if m:
                job = JOBS.get(m.group(1))
                if job["status"] != "done":
                    return self._send(409, {"error": "job not finished"})
                ctype, fn = exports.EXPORTERS[m.group(2)]
                name = f"{job['tool'].split('.')[1]}_{job['config']['config_hash']}.{m.group(2)}"
                return self._send(200, fn(job), ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
            self._send(404, {"error": "not found"})
        except KeyError:
            self._send(404, {"error": "not found"})
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except Exception:  # noqa: BLE001
            self._send_internal_error()

    def _drain_refused_body(self) -> None:
        """Read and discard the body of a request a guard just refused.

        The guards answer (403/415/...) without reading the body, because nothing in it is going to be used.
        But closing a socket that still holds unread bytes makes Windows send an RST, and the client can then
        lose the answer it was about to read: a clear "cross-site request refused" turns into a dropped
        connection. Emptying the receive buffer first lets the refusal arrive. The connection closes right
        after (HTTP/1.0), so the discarded bytes cannot be read as a second request.

        Bounded on purpose: a refused request does not get to make the server read MAX_BODY. If its body is
        larger than DRAIN_MAX the rest stays unread and that one client may still see a reset -- it already
        got refused, and the alternative is letting a stranger pin a worker thread.
        """
        raw_len = (self.headers.get("Content-Length") or "0").strip()
        if not (raw_len.isascii() and raw_len.isdigit()):
            return                                       # no usable length: nothing safe to drain
        left = min(int(raw_len), DRAIN_MAX)
        while left > 0:
            chunk = self.rfile.read(min(left, 65536))
            if not chunk:
                break                                    # client stopped sending: nothing left to empty
            left -= len(chunk)

    def do_POST(self):
        if not self._local_host() or not self._authorized() or not self._same_origin() or not self._json_body_type():
            self._drain_refused_body()
            return
        path = urlparse(self.path).path
        try:
            # RFC 9110: Content-Length is one or more decimal digits and nothing else. int() is more generous than
            # that -- it reads '+5', '1_0', ' 7 ' and '-1' -- and each of those makes the server read a number of
            # bytes the client never sent: read() then blocks until the peer closes (read(-1) always does).
            raw_len = (self.headers.get("Content-Length") or "0").strip()
            if not (raw_len.isascii() and raw_len.isdigit()):      # '٣'.isdigit() is True, int('²') is an error
                return self._send(400, {"error": "invalid Content-Length"})
            n = int(raw_len)
            if n > MAX_BODY:
                return self._send(413, {"error": "request too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                # a list, string or null would otherwise fall through as "no fields given" and run something else
                raise ValueError("request body must be a JSON object")
            if path == "/api/jobs":
                mode = body.get("mode", "expert")
                if mode not in ("guided", "expert"):
                    raise ValueError("mode must be guided or expert")
                try:
                    job = JOBS.submit(body["tool"], body.get("params") or {}, body.get("inputs") or {}, mode)
                except ToolError as e:           # typed error for native tools: {error, code, field}
                    status = 503 if e.code == "unavailable" else 400
                    return self._send(status, {"error": e.message, "code": e.code, "field": e.field})
                return self._send(201, job)
            m = re.fullmatch(r"/api/jobs/([\w-]+)/cancel", path)
            if m:
                return self._send(200, {"cancelled": JOBS.cancel(m.group(1))})
            m = re.fullmatch(r"/api/protocols/([\w-]+)/steps/([\w-]+)", path)
            if m:
                try:
                    return self._send(200, run_protocol_step(m.group(1), m.group(2), body))
                except KeyError as e:                # unknown pack, step or example id
                    return self._send(404, {"error": f"not found: {e}"})
            if path == "/api/inventory":
                item = inventory.save_item(JOBS.state, body)
                return self._send(201, item)
            m = re.fullmatch(r"/api/inventory/([\w-]+)/delete", path)
            if m:
                try:
                    inventory.delete_item(JOBS.state, m.group(1))
                    return self._send(200, {"deleted": True, "id": m.group(1)})
                except KeyError:
                    return self._send(404, {"error": "not found"})
            if path == "/api/why":
                code, out = why_answer(body)
                return self._send(code, out)
            if path == "/api/files/preview":
                data = base64.b64decode(body.get("data_b64") or "", validate=True)
                return self._send(200, formats.read_file(str(body.get("name") or "file")[:200], data))
            if path == "/api/projects/validate":
                return self._send(200, projects.loads(json.dumps(body["project"])))
            if path == "/api/opencloning/export":
                oc, rep = opencloning.export(body["project"])
                return self._send(200, {"opencloning": oc, "report": rep})
            if path == "/api/opencloning/import":
                p, rep = opencloning.import_(body["data"], str(body.get("title") or "OpenCloning import")[:120])
                return self._send(200, {"project": p, "report": rep})
            self._send(404, {"error": "not found"})
        except (ValueError, KeyError) as e:
            self._send(400, {"error": str(e)})
        except TimeoutError as e:                        # a protocol step outran PROTOCOL_STEP_TIMEOUT
            JOBS.cancel(str(e))                          # TimeoutError carries the job id; do not leave it orphaned
            self._send(504, {"error": "step did not finish in time; the job was cancelled", "job_id": str(e)})
        except Exception:  # noqa: BLE001
            self._send_internal_error()

    def _send_internal_error(self):
        """Never return the exception text: it can name internal paths and structures. The trace goes to stderr."""
        traceback.print_exc()
        self._send(500, {"error": "internal error"})


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("REA_HOST", "127.0.0.1"),
                    help="bind address; anything other than loopback requires REA_DEMO_PASSWORD")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8770)))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    if a.host not in ("127.0.0.1", "localhost", "::1") and not DEMO_PASSWORD:
        sys.exit("refusing to listen on a non-loopback address without REA_DEMO_PASSWORD (private demo only)")
    global BIND_HOST                     # the Host/Origin allowlist must know the address we really bound to
    BIND_HOST = a.host
    if a.host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("REA_ALLOWED_HOSTS", "").strip():
        # a tunnel or a LAN demo arrives with its own domain in the Host header, which the allowlist refuses: say
        # so now, not when the first page shows 403 in front of an audience (deployment/DEPLOYMENT.md §4)
        print("WARNING: listening beyond loopback with an empty REA_ALLOWED_HOSTS. A request that arrives under "
              "any other name (tunnel domain, machine name, a different published port) will get 403. Set "
              "REA_ALLOWED_HOSTS to those names, comma separated.", file=sys.stderr)
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '::') else a.host}:{a.port}/"
    print(f"LocalBench running at {url} (Ctrl+C to stop)")
    if not a.no_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
