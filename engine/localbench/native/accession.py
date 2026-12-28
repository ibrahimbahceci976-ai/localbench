"""Accession desk: read an accession, name the database that owns it, write the exact fetch command
— and never make the call.

Why this tool does not download anything
----------------------------------------
LocalBench runs offline on purpose. Two of its standing rules collide with a live "fetch by accession"
button, and the rules win:

* **Sequence data does not leave the machine.** A fetch is a request, and a request carries what you
  asked for. An accession is usually the least sensitive part of a project, but the habit it teaches
  (this program talks to the internet about my constructs) is exactly the habit the project refuses.
* **NCBI's E-utilities usage policy asks automated clients to identify themselves with ``tool=`` and
  ``email=`` parameters** and to stay under three requests a second. Filling those in would mean
  sending the user's e-mail address to a third party from a program that promises it never does.

So the work splits in two halves, and this tool does both halves honestly:

1. **Before the download.** The accession is validated against the published identifier formats, the
   owning database is named (or, when the formats genuinely overlap, *all* candidates are named), and
   the official download URL plus a copy-paste ``curl`` line is written out. Nothing is contacted.
2. **After the download.** The user fetches the record themselves — browser, ``curl``, a colleague's
   USB stick, a institutional mirror — and drops the file here. The record is parsed, the accession
   inside it is checked against the accession that was asked for, and a provenance block is written:
   which accession, which database, which record version and date, the sha256 of the exact bytes, and
   the sequence length. That block is what a thesis or a lab notebook can cite.

What is checked, and how
------------------------
* **Identifier format.** RefSeq (``NM_``/``NP_``/``NC_`` …), INSDC GenBank/ENA/DDBJ accessions
  (1+5, 2+6, 2+8 and the WGS forms), UniProtKB accessions (the regular expression UniProt publishes),
  UniProtKB entry names (``P53_HUMAN``), and PDB identifiers (4 characters, plus the extended
  ``PDB_`` form). A string that matches more than one of these — ``P04637`` is both a valid UniProtKB
  accession and a valid 1+5 INSDC nucleotide accession — is reported as **ambiguous**, with a fetch
  plan for each candidate, rather than silently guessed.
* **Version.** INSDC and RefSeq accessions carry a ``.N`` version. A bare accession means "whatever is
  current", which is not reproducible; it is flagged, never rejected.
* **Record identity.** The parsed record must carry the accession that was requested. A GenBank record
  is matched on ``ACCESSION``/``VERSION``, a UniProt record on its ``AC`` line (primary *and*
  secondary accessions, because a merged entry keeps the old number), a FASTA record on the
  identifier in its header, a PDB/mmCIF file on its ``HEADER`` id code or ``_entry.id``.
* **Record integrity.** A UniProt flat file prints a CRC64 checksum of its own sequence in the ``SQ``
  line. It is recomputed here from the parsed letters and compared. A GenBank record prints its length
  in ``LOCUS``; that is compared with the letters in ``ORIGIN``. These are the only integrity claims
  the files themselves make, and both are verified.

Limits (read before quoting a number)
-------------------------------------
* **No network, in either direction.** This tool cannot tell you whether an accession exists, whether
  it was withdrawn, whether a newer version was released, or whether the sequence you hold is still
  the current one. Format validity is not existence.
* **Format rules change.** Accession formats are allocated by the databases and have been extended
  before (2+6 to 2+8, WGS prefixes, the extended PDB identifier). A string this tool calls
  unrecognised may be a perfectly good accession in a namespace newer than these patterns.
* **No taxonomy, no cross-references, no mapping.** UniProt ID mapping, Entrez links and PDB-to-UniProt
  cross-references all need the network; they are out of scope.
* **The provenance block describes the bytes you supplied**, not the database. If you were handed a
  truncated or hand-edited record, the sha256 records exactly that, and the accession check is the
  only thing standing between a wrong file and a wrong conclusion.

Validation
----------
Frozen in ``references/golden/native/accession_records.json`` and covered by
``tests/test_native_accession.py``:

* every parsed field of every fixture record (accession, version, description, organism, length,
  sequence) equals what Biopython 1.85 ``Bio.SeqIO`` reads from the same bytes — ``genbank`` for
  GenBank, ``swiss`` for UniProt flat files, ``fasta`` for FASTA;
* the recomputed CRC64 equals ``Bio.SeqUtils.CheckSum.crc64`` on the same letters, and equals the
  checksum the UniProt file prints for itself;
* the classification of a list of identifiers is compared with the identifier formats published by
  NCBI, UniProt and RCSB, including the deliberately ambiguous cases.
"""
from __future__ import annotations

import hashlib
import re

from .. import formats
from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

MAX_ACCESSIONS = 50
MAX_ACCESSION_LENGTH = 40
MAX_RECORD_CHARS = 8_000_000
MAX_RECORDS = 200
MAX_SEQUENCE_LENGTH = 2_000_000

DATABASES = ("auto", "refseq-nucleotide", "refseq-protein", "insdc-nucleotide", "insdc-protein",
             "uniprot", "pdb")
FETCH_FORMATS = ("auto", "genbank", "fasta", "uniprot-text", "pdb", "cif")
RISK_TYPES = ("unrecognised_accession", "ambiguous_database", "missing_version", "accession_mismatch",
              "version_mismatch", "record_not_supplied", "unexpected_record", "empty_sequence",
              "duplicate_accession", "checksum_mismatch", "length_mismatch")

# --------------------------------------------------------------------------- identifier formats
# Each entry: key, pattern (anchored at use), molecule, label, versioned, rule note.
# The patterns follow the formats published by the databases themselves; see ``references`` below.
PATTERNS = (
    ("refseq-nucleotide", r"(?:AC|NC|NG|NM|NR|NT|NW|NZ|XM|XR)_[0-9]{6}(?:[0-9]{2,3})?",
     "nucleotide", "RefSeq nükleotit (NCBI küratörlü)", True,
     "İki harf + alt çizgi + 6, 8 ya da 9 rakam. Nükleotit ön ekleri: AC_, NC_, NG_, NM_, NR_, NT_, "
     "NW_, NZ_, XM_, XR_ (X ile başlayanlar otomatik, küratörsüz modellerdir)."),
    ("refseq-protein", r"(?:AP|NP|XP|YP|WP)_[0-9]{6}(?:[0-9]{2,3})?",
     "protein", "RefSeq protein (NCBI küratörlü)", True,
     "İki harf + alt çizgi + 6, 8 ya da 9 rakam. Protein ön ekleri: AP_, NP_, XP_, YP_, WP_ "
     "(WP_ birden çok genomda birebir aynı olan 'indirgenmiş' protein kaydıdır)."),
    ("uniprot", r"(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-[0-9]+)?",
     "protein", "UniProtKB (Swiss-Prot / TrEMBL)", False,
     "UniProt'un yayımladığı kabul deseni: [OPQ][0-9][A-Z0-9]{3}[0-9] ya da "
     "[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2}; sonuna '-1' gibi izoform eki gelebilir. "
     "Sürüm accession'ın içinde değil, kaydın DT satırındadır."),
    ("insdc-nucleotide", r"(?:[A-Z][0-9]{5}|[A-Z]{2}[0-9]{6}|[A-Z]{2}[0-9]{8}"
                         r"|[A-Z]{4}[0-9]{2}[0-9]{6,8}|[A-Z]{6}[0-9]{2}[0-9]{7,9})",
     "nucleotide", "INSDC nükleotit (GenBank / ENA / DDBJ)", True,
     "1 harf + 5 rakam (L09137), 2 harf + 6 rakam (AF086833), 2 harf + 8 rakam; WGS katkıları için "
     "4 harf + 2 rakam + 6-8 rakam (AAAB01000001) ya da 6 harf + 2 rakam + 7-9 rakam."),
    ("insdc-protein", r"(?:[A-Z]{3}[0-9]{5}|[A-Z]{3}[0-9]{7})",
     "protein", "INSDC protein (GenPept / ENA protein)", True,
     "3 harf + 5 rakam (AAA12345) ya da 3 harf + 7 rakam. Bu kayıtlar bir nükleotit kaydının CDS "
     "çevirisidir; kendi başlarına küratörlü değildir."),
    ("uniprot-name", r"[A-Z0-9]{1,11}_[A-Z0-9]{1,5}",
     "protein", "UniProtKB giriş adı", False,
     "GEN_TÜR biçimi (P53_HUMAN). Giriş adı değişebilir, accession değişmez: alıntı yapılacak "
     "kimlik accession'dır."),
    ("pdb", r"[1-9][A-Za-z0-9]{3}",
     "structure", "PDB yapı kimliği (RCSB / PDBe / PDBj)", False,
     "Rakamla (1-9) başlayan 4 karakter. Büyük/küçük harf farkı yoktur. Bu alan tükendiği için "
     "genişletilmiş 'pdb_' biçimi de tanımlanmıştır."),
    ("pdb-extended", r"PDB_[A-Z0-9]{8}",
     "structure", "Genişletilmiş PDB kimliği", False,
     "'PDB_' + 8 karakter. Eski 4 karakterlik kimlikler bu biçimde 'PDB_0000' + eski kimlik olarak "
     "yazılır."),
)
_PATTERN_INDEX = {p[0]: p for p in PATTERNS}

# FASTA-style database prefixes that users paste along with the accession. The third field is the
# set of pattern keys the prefix itself vouches for: ``sp|P04637`` is not ambiguous, the prefix says
# UniProt. An empty set means the prefix carries no hint.
ID_PREFIXES = (("gb|", "GenBank", ("insdc-nucleotide", "insdc-protein")),
               ("emb|", "ENA", ("insdc-nucleotide", "insdc-protein")),
               ("dbj|", "DDBJ", ("insdc-nucleotide", "insdc-protein")),
               ("ref|", "RefSeq", ("refseq-nucleotide", "refseq-protein")),
               ("sp|", "UniProtKB/Swiss-Prot", ("uniprot", "uniprot-name")),
               ("tr|", "UniProtKB/TrEMBL", ("uniprot", "uniprot-name")),
               ("pdb|", "PDB", ("pdb", "pdb-extended")),
               ("gnl|", "yerel/genel", ()), ("lcl|", "yerel", ()))

NCBI_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
NCBI_VIEW = "https://www.ncbi.nlm.nih.gov"
UNIPROT_REST = "https://rest.uniprot.org/uniprotkb"
UNIPROT_VIEW = "https://www.uniprot.org/uniprotkb"
UNIPROT_SEARCH = "https://rest.uniprot.org/uniprotkb/search"
RCSB_FILES = "https://files.rcsb.org/download"
RCSB_VIEW = "https://www.rcsb.org/structure"

NCBI_POLICY = ("NCBI, E-utilities'i program üzerinden kullananlardan 'tool=' ve 'email=' "
               "parametrelerini ve saniyede en çok 3 istek ister. LocalBench bu parametreleri bilerek "
               "boş bırakır: e-posta adresinizi dışarıya yazmaz. Kendi adınıza eklemek isterseniz "
               "URL'nin sonuna '&tool=...&email=...' ekleyin.")
UNIPROT_POLICY = ("UniProt REST uç noktası kimlik istemez; 'Accept' başlığı yerine dosya uzantısı "
                  "(.txt, .fasta, .xml) biçimi belirler.")
RCSB_POLICY = ("RCSB dosya sunucusu kimlik istemez. Eski 4 karakterlik kimlikler için .pdb biçimi "
               "yalnız yapı yeterince küçükse vardır; büyük yapılarda yalnız .cif bulunur.")

# --------------------------------------------------------------------------- CRC64 (UniProt SQ line)
# ISO 3309 polynomial in reflected form: the variant Swiss-Prot/UniProt prints and Biopython's
# Bio.SeqUtils.CheckSum.crc64 computes. Init 0, no final xor, bytes fed low bit first.
CRC64_POLY = 0xD800000000000000


def crc64(text: str) -> str:
    """The 16 hex digits UniProt prints in its ``SQ`` line, recomputed from the letters."""
    crc = 0
    for byte in text.encode("ascii", "replace"):
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ CRC64_POLY if crc & 1 else crc >> 1
    return f"{crc:016X}"


# --------------------------------------------------------------------------- input parsing
def split_accessions(text: str) -> list:
    """Split a free-text box into accession strings, keeping the user's order and spelling."""
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_input", "en az bir accession yazın (ör. NM_000546.6, P04637, L09137)",
                        "accessions")
    raw = [t for t in re.split(r"[\s,;]+", text.strip()) if t]
    if not raw:
        raise ToolError("invalid_input", "accession listesi boş", "accessions")
    if len(raw) > MAX_ACCESSIONS:
        raise ToolError("resource", f"en çok {MAX_ACCESSIONS} accession ({len(raw)} verildi)",
                        "accessions")
    for item in raw:
        if len(item) > MAX_ACCESSION_LENGTH:
            raise ToolError("invalid_input", f"accession çok uzun: {item[:20]}… "
                                             f"(en çok {MAX_ACCESSION_LENGTH} karakter)", "accessions")
    return raw


def strip_prefix(token: str) -> tuple[str, str, tuple]:
    """``sp|P04637|P53_HUMAN`` -> ``P04637``, a note about what was removed, and the databases the
    prefix itself vouches for (empty when the prefix carries no hint)."""
    note, hint = "", ()
    item = token.strip().lstrip(">").strip()
    for prefix, label, keys in ID_PREFIXES:
        if item.lower().startswith(prefix):
            rest = item[len(prefix):]
            item = rest.split("|", 1)[0] if "|" in rest else rest
            note = f"'{prefix}' ön eki ({label}) ayıklandı"
            hint = keys
            break
    else:
        if ":" in item and not item.lower().startswith("pdb_"):
            head, _, tail = item.partition(":")
            if head and tail and re.fullmatch(r"[A-Za-z]{2,12}", head):
                item, note = tail.strip(), f"'{head}:' ön eki ayıklandı"
    return item.strip(), note, hint


def split_version(item: str) -> tuple[str, str]:
    """``NM_000546.6`` -> ``('NM_000546', '6')``; an isoform suffix is left on the accession."""
    base, dot, tail = item.rpartition(".")
    if dot and base and tail.isdigit():
        return base, tail
    return item, ""


def classify(token: str, forced: str = "auto") -> dict:
    """Validate one identifier and name the database(s) whose published format it fits."""
    item, prefix_note, hint = strip_prefix(token)
    base, version = split_version(item)
    probe = base.upper()
    candidates = []
    for key, pattern, molecule, label, versioned, rule in PATTERNS:
        if re.fullmatch(pattern, probe):
            candidates.append({"key": key, "database": key, "molecule": molecule, "label": label,
                               "versioned": versioned, "rule": rule})
    entry = {"raw": token, "accession": item, "base": base, "version": version,
             "candidates": candidates, "database": "", "molecule": "", "label": "",
             "ambiguous": len(candidates) > 1, "valid": bool(candidates), "reason": "",
             "notes": [n for n in (prefix_note,) if n], "forced": forced if forced != "auto" else ""}
    if not base:
        entry.update(valid=False, candidates=[], ambiguous=False,
                     reason="accession boş (yalnız ön ek verilmiş olabilir)")
        return entry
    if hint and len(candidates) > 1:
        narrowed = [c for c in candidates if c["key"] in hint]
        if narrowed:
            entry["candidates"] = narrowed
            entry["ambiguous"] = len(narrowed) > 1
            entry["notes"].append("veri tabanı ön ekten anlaşıldı, biçim belirsizliği kalmadı")
            candidates = narrowed
    if forced != "auto":
        chosen = [c for c in candidates if c["key"] == forced]
        if chosen:
            entry["candidates"] = chosen
            entry["ambiguous"] = False
            entry["notes"].append(f"veri tabanı elle {_PATTERN_INDEX[forced][3]} olarak seçildi")
        else:
            spec = _PATTERN_INDEX[forced]
            entry.update(valid=False, candidates=[], ambiguous=False,
                         reason=f"'{item}' seçilen veri tabanının ({spec[3]}) biçimine uymuyor. "
                                f"Kural: {spec[5]}")
            return entry
    if not entry["candidates"]:
        entry["reason"] = ("tanınan accession biçimlerinden hiçbirine uymuyor. Biçim listesi kayıtlıdır "
                          "ve veri tabanları zaman zaman yeni biçim açar: geçerli bir accession da "
                          "burada 'tanınmadı' çıkabilir.")
        return entry
    first = entry["candidates"][0]
    entry.update(database=first["key"], molecule=first["molecule"], label=first["label"])
    if entry["ambiguous"]:
        entry["reason"] = ("birden çok veri tabanının biçimine uyuyor: " +
                           ", ".join(c["label"] for c in entry["candidates"]) +
                           ". Hangisi olduğunu ağ olmadan ayırmanın yolu yok; her biri için ayrı "
                           "indirme adresi üretildi.")
    if first["versioned"] and not version:
        entry["notes"].append("sürüm numarası yok: 'o anki sürüm' demektir, tekrarlanabilir değildir")
    if version and not first["versioned"]:
        entry["notes"].append(f"'.{version}' eki bu veri tabanında sürüm anlamına gelmez; "
                              f"accession'ın parçası sayıldı")
    return entry


# --------------------------------------------------------------------------- fetch plans (text only)
def _quote(url: str) -> str:
    return f'"{url}"' if " " in url or "&" in url else url


def _curl(url: str, out: str) -> str:
    return f'curl -L -o {out} {_quote(url)}'


def plan_for(candidate: dict, base: str, version: str, fmt: str) -> dict:
    """The official download address and a copy-paste command. Nothing is contacted."""
    key = candidate["key"]
    full = f"{base}.{version}" if version else base
    if key in ("refseq-nucleotide", "refseq-protein", "insdc-nucleotide", "insdc-protein"):
        nucleotide = candidate["molecule"] == "nucleotide"
        db = "nuccore" if nucleotide else "protein"
        chosen = fmt if fmt in ("genbank", "fasta") else "genbank"
        rettype = ("gb" if nucleotide else "gp") if chosen == "genbank" else "fasta"
        ext = ("gb" if nucleotide else "gp") if chosen == "genbank" else "fasta"
        url = f"{NCBI_EFETCH}?db={db}&id={full}&rettype={rettype}&retmode=text"
        return {"provider": "NCBI E-utilities", "format": chosen, "database_param": db,
                "download_url": url, "browser_url": f"{NCBI_VIEW}/{db}/{full}",
                "filename": f"{full}.{ext}", "command": _curl(url, f"{full}.{ext}"),
                "policy": NCBI_POLICY,
                "alternatives": [f"{NCBI_EFETCH}?db={db}&id={full}&rettype=fasta&retmode=text",
                                 f"{NCBI_VIEW}/{db}/{full}?report="
                                 f"{'genbank' if nucleotide else 'genpept'}&format=text"]}
    if key in ("uniprot", "uniprot-name"):
        chosen = fmt if fmt in ("uniprot-text", "fasta") else "uniprot-text"
        ext = "txt" if chosen == "uniprot-text" else "fasta"
        if key == "uniprot":
            url = f"{UNIPROT_REST}/{full}.{ext}"
            browser = f"{UNIPROT_VIEW}/{full}/entry"
            alt = [f"{UNIPROT_REST}/{full}.fasta", f"{UNIPROT_REST}/{full}.xml"]
        else:
            url = f"{UNIPROT_SEARCH}?query=id:{full}&format={'txt' if ext == 'txt' else 'fasta'}"
            browser = f"{UNIPROT_VIEW}/{full}/entry"
            alt = [f"{UNIPROT_SEARCH}?query=id:{full}&format=fasta"]
        return {"provider": "UniProt REST", "format": chosen, "database_param": "uniprotkb",
                "download_url": url, "browser_url": browser, "filename": f"{full}.{ext}",
                "command": _curl(url, f"{full}.{ext}"), "policy": UNIPROT_POLICY, "alternatives": alt}
    # PDB / extended PDB
    chosen = fmt if fmt in ("pdb", "cif") else "cif"
    ident = base.upper() if key == "pdb" else base.upper()
    url = f"{RCSB_FILES}/{ident}.{chosen}"
    return {"provider": "RCSB dosya sunucusu", "format": chosen, "database_param": "pdb",
            "download_url": url, "browser_url": f"{RCSB_VIEW}/{ident}",
            "filename": f"{ident}.{chosen}", "command": _curl(url, f"{ident}.{chosen}"),
            "policy": RCSB_POLICY,
            "alternatives": [f"{RCSB_FILES}/{ident}.cif", f"{RCSB_FILES}/{ident}.pdb"]}


def fetch_plans(entry: dict, fmt: str) -> list:
    return [dict(plan_for(c, entry["base"], entry["version"], fmt), database=c["key"],
                 database_label=c["label"]) for c in entry["candidates"]]


# --------------------------------------------------------------------------- record parsing
_UNIPROT_ID = re.compile(r"^ID\s+(\S+)\s+(\w+);\s+(\d+)\s+AA\.")
_UNIPROT_SQ = re.compile(r"^SQ\s+SEQUENCE\s+(\d+)\s+AA;\s+(\d+)\s+MW;\s+([0-9A-F]{16})\s+CRC64;")
_PDB_HEADER = re.compile(r"^HEADER.*$", re.M)
_CIF_ID = re.compile(r"^_entry\.id\s+'?\"?([A-Za-z0-9_]+)", re.M)


def detect_format(text: str) -> str:
    head = text.lstrip("\ufeff \t\r\n")
    if head.startswith("LOCUS"):
        return "genbank"
    if head.startswith(">"):
        return "fasta"
    if re.match(r"^ID\s{3}\S", head) and re.search(r"^AC\s{3}\S", text, re.M):
        return "uniprot-text"
    if re.search(r"^_entry\.id", text, re.M) or head.startswith("data_"):
        return "mmcif"
    if re.match(r"^(HEADER|ATOM  |HETATM|TITLE |REMARK|CRYST1)", head):
        return "pdb"
    if re.search(r"^LOCUS", text, re.M):
        return "genbank"
    return "unknown"


def parse_uniprot_text(text: str, notes: list) -> list:
    """A minimal UniProtKB flat-file reader: the fields an accession check actually needs."""
    out = []
    for chunk in re.split(r"^//\s*$", text, flags=re.M):
        if not chunk.strip():
            continue
        lines = chunk.strip("\n").split("\n")
        rec = {"source_format": "uniprot-text", "name": "", "accession": "", "accessions": [],
               "version": "", "description": "", "organism": "", "molecule": "protein",
               "declared_length": None, "declared_mw": None, "declared_crc64": "", "date": "",
               "keywords": "", "sequence": "", "review": ""}
        seq_lines, in_seq = [], False
        for line in lines:
            tag, body = line[:2], line[5:].strip() if len(line) > 5 else ""
            if in_seq and not re.match(r"^[A-Z]{2}\s", line):
                seq_lines.append(line)
                continue
            if tag == "ID":
                m = _UNIPROT_ID.match(line)
                if m:
                    rec["name"], rec["review"], rec["declared_length"] = m.group(1), m.group(2), int(m.group(3))
                else:
                    rec["name"] = line[5:].split()[0] if len(line) > 5 else ""
            elif tag == "AC":
                rec["accessions"] += [a.strip() for a in body.split(";") if a.strip()]
            elif tag == "DT":
                m = re.match(r"(\S+),\s+sequence version (\d+)", body)
                if m:
                    rec["date"], rec["version"] = m.group(1).rstrip("."), m.group(2)
                elif not rec["date"]:
                    rec["date"] = body.split(",")[0].rstrip(".")
            elif tag == "DE" and not rec["description"]:
                m = re.match(r"RecName:\s+Full=([^;{]+)", body)
                if m:
                    rec["description"] = m.group(1).strip()
                elif body.startswith(("SubName:", "AltName:")):
                    m2 = re.match(r"\w+Name:\s+Full=([^;{]+)", body)
                    if m2:
                        rec["description"] = m2.group(1).strip()
            elif tag == "OS" and not rec["organism"]:
                rec["organism"] = body.rstrip(".")
            elif tag == "KW":
                rec["keywords"] = (rec["keywords"] + " " + body).strip()
            elif tag == "SQ":
                m = _UNIPROT_SQ.match(line)
                if m:
                    rec["declared_length"] = int(m.group(1))
                    rec["declared_mw"] = int(m.group(2))
                    rec["declared_crc64"] = m.group(3)
                in_seq = True
        rec["sequence"] = formats.clean_sequence("".join(seq_lines))
        rec["accession"] = rec["accessions"][0] if rec["accessions"] else ""
        if not rec["accession"]:
            notes.append(f"{rec['name'] or 'kayıt'}: AC satırı yok, accession okunamadı")
        out.append(rec)
    return out


def _genbank_records(text: str, notes: list, errors: list) -> list:
    report = {"preserved": [], "unsupported": [], "unknown": [], "lost": []}
    raw = formats.read_genbank(text, notes, errors, report)
    out = []
    for r in raw:
        ann = r.get("annotations") or {}
        acc_field = (ann.get("accession") or "").replace(";", " ")
        accessions = [a for a in acc_field.split() if a and a != "."]
        version_field = (ann.get("version") or "").split()
        acc_with_version = version_field[0] if version_field else ""
        version = ""
        if acc_with_version and "." in acc_with_version:
            head, _, tail = acc_with_version.rpartition(".")
            if tail.isdigit():
                version = tail
                if head and head not in accessions:
                    accessions.insert(0, head)
        declared = None
        m = re.match(r"LOCUS\s+\S+\s+(\d+)\s+(?:bp|aa)", r.get("header") or "")
        if m:
            declared = int(m.group(1))
        out.append({"source_format": "genbank", "name": r.get("name") or "",
                    "accession": accessions[0] if accessions else "", "accessions": accessions,
                    "version": version, "description": r.get("description") or "",
                    "organism": ann.get("organism") or ann.get("source") or "",
                    "molecule": "protein" if (ann.get("molecule_type") or "").lower() in ("aa", "prt")
                                else "nucleotide",
                    "declared_length": declared, "declared_mw": None, "declared_crc64": "",
                    "date": ann.get("date") or "", "keywords": (ann.get("keywords") or "").rstrip("."),
                    "sequence": r.get("sequence") or "", "review": "",
                    "circular": bool(r.get("circular")), "n_features": len(r.get("features") or [])})
    return out


def _fasta_records(text: str, notes: list, errors: list) -> list:
    report = {"preserved": [], "unsupported": [], "unknown": [], "lost": []}
    out = []
    for r in formats.read_fasta(text, notes, errors, report):
        ident, _, _hint = strip_prefix(r.get("name") or "")
        base, version = split_version(ident)
        # Bare accession first, then the versioned spelling. A set literal was used here once and made
        # the field order depend on PYTHONHASHSEED, which would have made the envelope irreproducible
        # between processes; tests/test_native_accession.py pins the order.
        accessions = []
        for a in (base, ident):
            if a and a not in accessions:
                accessions.append(a)
        out.append({"source_format": "fasta", "name": r.get("name") or "", "accession": base or ident,
                    "accessions": accessions, "version": version,
                    "description": r.get("description") or "", "organism": "",
                    "molecule": "protein" if (r.get("kind") or "") == "protein" else "nucleotide",
                    "declared_length": None, "declared_mw": None, "declared_crc64": "", "date": "",
                    "keywords": "", "sequence": r.get("sequence") or "", "review": ""})
    return out


def _structure_records(text: str, kind: str) -> list:
    if kind == "pdb":
        m = _PDB_HEADER.search(text)
        # PDB HEADER: idCode sits in columns 63-66 (0-indexed 62:66); a short or hand-made line is
        # read from its last whitespace-separated token instead of being silently dropped.
        ident = ""
        if m:
            line = m.group(0)
            ident = line[62:66].strip().upper()
            if not ident:
                tail = line[50:].split()
                ident = tail[-1].strip().upper() if tail else ""
        title = " ".join(line[10:].strip() for line in text.splitlines() if line.startswith("TITLE "))
    else:
        m = _CIF_ID.search(text)
        ident = (m.group(1).strip().upper() if m else "")
        tm = re.search(r"^_struct\.title\s+['\"]?([^\n'\"]+)", text, re.M)
        title = tm.group(1).strip() if tm else ""
    return [{"source_format": kind, "name": ident, "accession": ident,
             "accessions": [ident] if ident else [], "version": "", "description": title.strip(),
             "organism": "", "molecule": "structure", "declared_length": None, "declared_mw": None,
             "declared_crc64": "", "date": "", "keywords": "", "sequence": "", "review": ""}]


def parse_record(text: str) -> tuple[str, list, list, list]:
    """-> (format, records, notes, errors). Never raises on content problems."""
    notes, errors = [], []
    kind = detect_format(text)
    if kind == "genbank":
        records = _genbank_records(text, notes, errors)
    elif kind == "fasta":
        records = _fasta_records(text, notes, errors)
    elif kind == "uniprot-text":
        records = parse_uniprot_text(text, notes)
    elif kind in ("pdb", "mmcif"):
        records = _structure_records(text, kind)
        notes.append("yapı dosyasından yalnız kimlik ve başlık okundu: koordinatlar native.superpose "
                     "aracının işi")
    else:
        errors.append("dosya biçimi tanınmadı: GenBank (LOCUS…), FASTA (>…), UniProt düz metin "
                      "(ID/AC…), PDB ya da mmCIF bekleniyor")
        records = []
    if len(records) > MAX_RECORDS:
        errors.append(f"dosyada {len(records)} kayıt var, en çok {MAX_RECORDS} işlenir")
        records = records[:MAX_RECORDS]
    return kind, records, notes, errors


def check_record(rec: dict) -> dict:
    """Verify the integrity claims the record makes about itself."""
    seq = rec.get("sequence") or ""
    checks = []
    if rec["source_format"] == "uniprot-text" and rec.get("declared_crc64"):
        got = crc64(seq)
        checks.append({"name": "crc64", "declared": rec["declared_crc64"], "computed": got,
                       "agree": got == rec["declared_crc64"],
                       "note": "UniProt kaydın SQ satırında kendi dizisinin CRC64'ünü yazar; "
                               "harflerden yeniden hesaplandı"})
    if rec.get("declared_length") is not None and (seq or rec["molecule"] != "structure"):
        checks.append({"name": "length", "declared": rec["declared_length"], "computed": len(seq),
                       "agree": int(rec["declared_length"]) == len(seq),
                       "note": "kaydın başlığında yazan uzunluk ile dizideki harf sayısı"})
    return {"checks": checks, "agree": all(c["agree"] for c in checks) if checks else None}


# --------------------------------------------------------------------------- matching + provenance
def match_records(entries: list, records: list, strict_version: bool) -> list:
    """Pair every requested accession with the record that carries it."""
    out = []
    for e in entries:
        if not e["valid"]:
            out.append({"accession": e["accession"], "status": "not_checked", "record_index": None,
                        "detail": "accession biçimi tanınmadığı için kayıtla eşleştirilmedi"})
            continue
        base_up = e["base"].upper()
        hit, hit_version = None, ""
        for i, r in enumerate(records):
            names = {a.upper() for a in (r.get("accessions") or [])}
            names |= {split_version(a.upper())[0] for a in (r.get("accessions") or [])}
            if r.get("name"):
                names.add(r["name"].upper())
            if base_up in names:
                hit, hit_version = i, r.get("version") or ""
                break
        if hit is None:
            out.append({"accession": e["accession"], "status": "missing", "record_index": None,
                        "detail": "istenen accession verilen kayıtların hiçbirinde yok"})
            continue
        primary = (records[hit].get("accession") or "").upper()
        secondary = base_up != split_version(primary)[0] if primary else False
        if e["version"] and hit_version and e["version"] != hit_version:
            status = "version_mismatch" if strict_version else "version_differs"
            detail = (f"istenen sürüm .{e['version']}, kayıttaki sürüm .{hit_version}"
                      + ("" if strict_version else " (katı sürüm denetimi kapalı: uyarı)"))
        elif e["version"] and not hit_version:
            status, detail = "version_unknown", (f"istenen sürüm .{e['version']}, kayıtta sürüm alanı "
                                                 f"yok: eşleşme yalnız accession üzerinden")
        else:
            status, detail = "matched", "accession kayıtla eşleşti"
        if secondary and status == "matched":
            status = "matched_secondary"
            detail = (f"accession kaydın ikincil (eski) numarası: kaydın birincil numarası "
                      f"{records[hit].get('accession')}. Birleştirilmiş girişlerde olağandır.")
        out.append({"accession": e["accession"], "status": status, "record_index": hit,
                    "record_accession": records[hit].get("accession") or "",
                    "record_version": hit_version, "detail": detail})
    requested = {e["base"].upper() for e in entries if e["valid"]}
    for i, r in enumerate(records):
        names = {a.upper() for a in (r.get("accessions") or [])}
        names |= {split_version(a.upper())[0] for a in (r.get("accessions") or [])}
        if not (names & requested):
            out.append({"accession": r.get("accession") or r.get("name") or f"kayıt {i + 1}",
                        "status": "unexpected_record", "record_index": i,
                        "detail": "dosyada istenmemiş bir kayıt var: yanlış dosya ya da toplu indirme "
                                  "olabilir"})
    return out


def provenance(record_text: str, kind: str, records: list, matches: list) -> dict:
    """What a thesis can cite: which bytes, which accession, which version, checked how."""
    data = record_text.encode("utf-8")
    per_record = []
    for i, r in enumerate(records):
        seq = r.get("sequence") or ""
        per_record.append({"index": i, "accession": r.get("accession") or "", "name": r.get("name") or "",
                           "version": r.get("version") or "", "date": r.get("date") or "",
                           "molecule": r.get("molecule") or "", "length": len(seq),
                           "sequence_sha256": hashlib.sha256(seq.encode("ascii", "replace")).hexdigest()
                           if seq else "",
                           "crc64": crc64(seq) if seq else "",
                           "integrity": check_record(r)})
    return {"supplied": bool(record_text.strip()), "format": kind, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "n_records": len(records),
            "n_matched": sum(1 for m in matches if m["status"].startswith("matched")),
            "records": per_record,
            "note": "sha256 verdiğiniz baytların özetidir, veri tabanının değil. LocalBench kaydı "
                    "indirmez; dosyanın doğru kaynaktan geldiğini accession eşleşmesi ve kaydın "
                    "kendi sağlama değerleri kadar gösterebilir."}


# --------------------------------------------------------------------------- advisories
def advise(entries: list, records: list, matches: list, prov: dict, params: dict) -> list:
    risks = []

    def add(kind, message, subject=""):
        risks.append({"type": kind, "message": message, "subject": subject})

    for e in entries:
        if not e["valid"]:
            add("unrecognised_accession", f"{e['raw']}: {e['reason']}", e["raw"])
            continue
        if e["ambiguous"]:
            add("ambiguous_database", f"{e['accession']}: {e['reason']}", e["accession"])
        if any(n.startswith("sürüm numarası yok") for n in e["notes"]):
            add("missing_version", f"{e['accession']}: sürüm numarası verilmedi. Bir tez ya da defter "
                                   f"için '{e['accession']}.<sürüm>' yazın; sürümsüz accession "
                                   f"gelecekte başka bir diziyi gösterebilir.", e["accession"])
    seen = {}
    for e in entries:
        key = e["base"].upper()
        seen[key] = seen.get(key, 0) + 1
    for key, n in seen.items():
        if n > 1:
            add("duplicate_accession", f"{key} listede {n} kez geçiyor", key)
    if not prov["supplied"]:
        add("record_not_supplied", "kayıt dosyası verilmedi: yalnız biçim denetimi ve indirme planı "
                                   "üretildi. Dosyayı kendiniz indirip buraya bırakırsanız accession "
                                   "eşleşmesi ve köken kaydı da çıkar.")
    for m in matches:
        if m["status"] == "missing":
            add("accession_mismatch", f"{m['accession']}: {m['detail']}", m["accession"])
        elif m["status"] in ("version_mismatch", "version_differs"):
            add("version_mismatch", f"{m['accession']}: {m['detail']}", m["accession"])
        elif m["status"] == "unexpected_record":
            add("unexpected_record", f"{m['accession']}: {m['detail']}", m["accession"])
    for r in prov["records"]:
        integ = r["integrity"]
        for c in integ["checks"]:
            if not c["agree"]:
                kind = "checksum_mismatch" if c["name"] == "crc64" else "length_mismatch"
                add(kind, f"{r['accession'] or r['name']}: kayıt kendi {c['name']} değerini "
                          f"{c['declared']} olarak yazıyor, dosyadan hesaplanan {c['computed']}. "
                          f"Dosya eksik ya da elle düzenlenmiş olabilir.", r["accession"])
        if r["length"] == 0 and r["molecule"] != "structure":
            add("empty_sequence", f"{r['accession'] or r['name']}: kayıtta dizi yok "
                                  f"(yalnız başlık indirilmiş olabilir)", r["accession"])
    return risks


# --------------------------------------------------------------------------- orchestration
def _choice(params: dict, name: str, allowed: tuple, default: str) -> str:
    raw = params.get(name, default)
    val = str(raw if raw not in (None, "") else default).strip().lower()
    if val not in allowed:
        raise ToolError("invalid_parameter",
                        f"{name} şunlardan biri olmalı: {', '.join(allowed)} ({val!r} verildi)", name)
    return val


def _flag(params: dict, name: str, default: bool) -> bool:
    raw = params.get(name, default)
    if isinstance(raw, bool):
        return raw
    if raw in (None, ""):
        return default
    if isinstance(raw, str):
        if raw.strip().lower() in ("true", "1", "yes", "evet", "on"):
            return True
        if raw.strip().lower() in ("false", "0", "no", "hayır", "hayir", "off"):
            return False
    raise ToolError("invalid_parameter", f"{name} doğru/yanlış olmalı", name)


def parse_conditions(params: dict) -> dict:
    return {"database": _choice(params, "database", DATABASES, "auto"),
            "fetch_format": _choice(params, "fetch_format", FETCH_FORMATS, "auto"),
            "strict_version": _flag(params, "strict_version", True)}


def analyse(accessions_text: str, record_text: str, params: dict) -> dict:
    cfg = parse_conditions(params)
    tokens = split_accessions(accessions_text)
    entries = [classify(t, cfg["database"]) for t in tokens]
    for e in entries:
        e["fetch"] = fetch_plans(e, cfg["fetch_format"])
    record_text = record_text or ""
    if len(record_text) > MAX_RECORD_CHARS:
        raise ToolError("resource", f"kayıt dosyası çok büyük ({len(record_text)} karakter, en çok "
                                    f"{MAX_RECORD_CHARS})", "record")
    if record_text.strip():
        kind, records, notes, errors = parse_record(record_text)
    else:
        kind, records, notes, errors = "none", [], [], []
    for r in records:
        if len(r.get("sequence") or "") > MAX_SEQUENCE_LENGTH:
            raise ToolError("resource", f"{r.get('accession') or r.get('name')}: dizi çok uzun "
                                        f"({len(r['sequence'])} harf, en çok {MAX_SEQUENCE_LENGTH})",
                            "record")
    matches = match_records(entries, records, cfg["strict_version"])
    prov = provenance(record_text, kind, records, matches)
    risks = advise(entries, records, matches, prov, params)
    summary = {
        "n_requested": len(entries),
        "n_valid": sum(1 for e in entries if e["valid"]),
        "n_unrecognised": sum(1 for e in entries if not e["valid"]),
        "n_ambiguous": sum(1 for e in entries if e["ambiguous"]),
        "n_records": len(records),
        "n_matched": sum(1 for m in matches if m["status"].startswith("matched")),
        "n_missing": sum(1 for m in matches if m["status"] == "missing"),
        "n_version_problems": sum(1 for m in matches
                                  if m["status"] in ("version_mismatch", "version_differs")),
        "databases": sorted({e["database"] for e in entries if e["database"]}),
    }
    return {"conditions": cfg, "requested": entries, "record_format": kind, "records": records,
            "record_notes": notes, "record_errors": errors, "matches": matches, "provenance": prov,
            "summary": summary, "advisories": [r["message"] for r in risks], "risks": risks,
            "n_advisories": len(risks),
            "network": "none: bu araç hiçbir adrese bağlanmaz, yalnız indirme komutunu yazar"}


# --------------------------------------------------------------------------- tool
class AccessionTool(NativeTool):
    method = ("Accession format validation against the published NCBI/RefSeq, INSDC, UniProtKB and PDB "
              "identifier rules; official fetch URL and curl command generated as text with no network "
              "access; a record the user downloaded themselves is parsed (GenBank, FASTA, UniProt flat "
              "file, PDB/mmCIF header), its accession checked against the request, its own integrity "
              "claims (UniProt CRC64, LOCUS length) recomputed, and a provenance block written")
    references = [
        "NCBI (2024) The NCBI Handbook / Entrez Programming Utilities Help: accession prefixes and "
        "E-utilities usage policy (tool and email parameters, three requests per second).",
        "Pruitt KD, Tatusova T, Maglott DR (2007) NCBI reference sequences (RefSeq): a curated "
        "non-redundant sequence database of genomes, transcripts and proteins. Nucleic Acids Research "
        "35:D61-D65 (RefSeq accession prefix conventions).",
        "Karsch-Mizrachi I, Takagi T, Cochrane G, on behalf of the INSDC (2018) The international "
        "nucleotide sequence database collaboration. Nucleic Acids Research 46:D48-D51 (shared "
        "accession-number space of GenBank, ENA and DDBJ).",
        "The UniProt Consortium (2023) UniProt: the Universal Protein Knowledgebase in 2023. Nucleic "
        "Acids Research 51:D523-D531 (accession-number format, entry names, flat-file structure).",
        "Burley SK et al. (2023) RCSB Protein Data Bank. Nucleic Acids Research 51:D488-D508 "
        "(PDB identifiers and the extended pdb_ identifier).",
        "ISO 3309 / ECMA-182 CRC-64 polynomial as used in the UniProtKB SQ line; Biopython "
        "Bio.SeqUtils.CheckSum.crc64 is the test-time oracle.",
        "Biopython 1.85 Bio.SeqIO ('genbank', 'swiss', 'fasta'): test-time oracle only; never imported "
        "at run time.",
    ]
    validation = {"oracle": "record fields (accession, version, description, organism, length, "
                            "sequence) equal to Biopython 1.85 Bio.SeqIO on the same bytes "
                            "('genbank', 'swiss', 'fasta'); CRC64 equal to Bio.SeqUtils.CheckSum.crc64 "
                            "and to the checksum the UniProt file prints for itself",
                  "golden": "references/golden/native/accession_records.json",
                  "test": "tests/test_native_accession.py"}
    spec = ToolSpec(
        id="native.accession", name="accession", version="1.0.0", suite="LocalBench native",
        purpose="Validate an accession, name the database that owns it, write the official download "
                "command without contacting anything, and verify the record you downloaded yourself",
        backend="python:localbench.native.accession",
        params=[
            Param("accessions", "string", label="Accession numaraları", required=True, level="parameter",
                  help=f"Satır, virgül ya da boşlukla ayrılmış en çok {MAX_ACCESSIONS} accession "
                       f"(NM_000546.6, P04637, L09137, 1TUP). 'sp|P04637|P53_HUMAN' gibi FASTA ön "
                       f"ekleri ayıklanır. Hiçbir adrese bağlanılmaz"),
            Param("record", "sequence", label="İndirdiğiniz kayıt (isteğe bağlı)", required=False,
                  level="parameter", seq_type="any", formats=["genbank", "fasta", "uniprot-text"],
                  help="Kaydı kendi tarayıcınız ya da curl ile indirip buraya bırakın: GenBank, FASTA, "
                       "UniProt düz metni ya da PDB/mmCIF. Accession eşleşmesi, kaydın kendi sağlama "
                       "değerleri ve köken kaydı bu dosyadan çıkar"),
            Param("database", "choice", label="Veri tabanı", default="auto", level="parameter",
                  choices=[["auto", "Otomatik (biçimden tanı, belirsizse hepsini göster)"],
                           ["refseq-nucleotide", "RefSeq nükleotit (NM_, NC_, XM_…)"],
                           ["refseq-protein", "RefSeq protein (NP_, XP_, WP_…)"],
                           ["insdc-nucleotide", "INSDC nükleotit (GenBank / ENA / DDBJ)"],
                           ["insdc-protein", "INSDC protein (GenPept)"],
                           ["uniprot", "UniProtKB"],
                           ["pdb", "PDB yapı kimliği"]],
                  help="'Otomatik' bırakın; yalnız P04637 gibi birden çok biçime uyan bir numarayı "
                       "elle ayırmak gerektiğinde değiştirin"),
            Param("fetch_format", "choice", label="İndirme biçimi", default="auto", level="standard",
                  choices=[["auto", "Veri tabanının olağan biçimi (GenBank / UniProt metni / mmCIF)"],
                           ["genbank", "GenBank / GenPept düz metin"],
                           ["fasta", "FASTA (yalnız dizi)"],
                           ["uniprot-text", "UniProt düz metin (.txt)"],
                           ["pdb", "PDB koordinat dosyası (.pdb)"],
                           ["cif", "mmCIF (.cif)"]],
                  help="Üretilen URL ve curl komutunun biçimi. FASTA yalnız diziyi getirir: "
                       "öznitelikler, sürüm tarihi ve kaynak bilgisi GenBank/UniProt metninde olur"),
            Param("strict_version", "boolean", label="Sürüm farkını uyuşmazlık say", default=True,
                  level="standard",
                  help="Açıkken istenen '.6' ile kayıttaki '.5' arasındaki fark uyuşmazlık sayılır "
                       "(tekrarlanabilirlik için önerilir); kapalıyken yalnız uyarı olur"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "Classification, fetch plans, parsed records, accession matches and "
                                 "the provenance block"},
                 {"name": "fetch_plan.txt", "format": "text",
                  "description": "Official download addresses and copy-paste commands, with each "
                                 "provider's usage policy"},
                 {"name": "records.fasta", "format": "fasta",
                  "description": "Sequences of the records you supplied, labelled with accession and "
                                 "version (written only when a record was supplied)"}],
        resources={"timeout_s": 60, "max_input_mb": 10, "cpu": "low"},
        groups=["nucleotide", "protein"],
        status={"network": "none: no request is ever made; URLs and commands are generated as text",
                "existence": "not checked: format validity is not existence, and a withdrawn or "
                             "updated record cannot be detected offline",
                "accession_formats": "published RefSeq / INSDC / UniProtKB / PDB rules; genuinely "
                                     "overlapping strings are reported as ambiguous, never guessed",
                "record_parsing": "GenBank, FASTA and UniProt flat file parsed in full for the fields "
                                  "an accession check needs; PDB/mmCIF only for the identifier and "
                                  "title",
                "integrity": "UniProt CRC64 and GenBank LOCUS length recomputed from the letters",
                "id_mapping": "not supported: UniProt ID mapping and Entrez links require the network"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        cfg = parse_conditions(params)
        text = params.get("accessions") or inputs.get("accessions") or ""
        tokens = split_accessions(text)
        notes = []
        entries = [classify(t, cfg["database"]) for t in tokens]
        bad = [e["raw"] for e in entries if not e["valid"]]
        if bad and len(bad) == len(entries):
            raise ToolError("invalid_input",
                            "hiçbir accession tanınan biçime uymuyor: " + ", ".join(bad[:5]) +
                            ". Örnek biçimler: NM_000546.6, AF086833.2, P04637, 1TUP", "accessions")
        for e in entries:
            notes += [f"{e['raw']}: {n}" for n in e["notes"]]
            if not e["valid"]:
                notes.append(f"{e['raw']}: {e['reason']}")
        prepared = {}
        record = inputs.get("record") or ""
        if str(record).strip():
            if len(record) > MAX_RECORD_CHARS:
                raise ToolError("resource", f"kayıt dosyası çok büyük ({len(record)} karakter)", "record")
            kind, records, rnotes, errors = parse_record(record)
            if errors:
                raise ToolError("invalid_input", "; ".join(errors), "record")
            notes += rnotes
            if not records:
                raise ToolError("invalid_input", "dosyada okunabilir kayıt yok", "record")
            prepared["record"] = record
        else:
            notes.append("kayıt dosyası verilmedi: yalnız biçim denetimi ve indirme planı üretilecek")
        notes.append("bu araç ağa çıkmaz: üretilen adresler ve komutlar metindir, çağrılmaz")
        return prepared, notes

    def run(self, params: dict, inputs: dict) -> dict:
        return analyse(params.get("accessions") or inputs.get("accessions") or "",
                       inputs.get("record") or "", params)

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        lines = ["LocalBench native.accession — indirme planı",
                 "Bu dosyadaki adresler ve komutlar METİNDİR: LocalBench hiçbirini çağırmaz.", ""]
        for e in result["requested"]:
            if not e["valid"]:
                lines += [f"## {e['raw']}", f"- TANINMADI: {e['reason']}", ""]
                continue
            head = f"## {e['accession']}" + (f" (sürüm .{e['version']})" if e["version"] else "")
            lines.append(head)
            if e["ambiguous"]:
                lines.append(f"- BELİRSİZ: {e['reason']}")
            for n in e["notes"]:
                lines.append(f"- not: {n}")
            for plan in e["fetch"]:
                lines += [f"- {plan['database_label']} ({plan['provider']}, {plan['format']})",
                          f"    tarayıcı: {plan['browser_url']}",
                          f"    indirme : {plan['download_url']}",
                          f"    komut   : {plan['command']}",
                          f"    politika: {plan['policy']}"]
            lines.append("")
        prov = result["provenance"]
        lines += ["## Köken kaydı"]
        if prov["supplied"]:
            lines += [f"- biçim: {prov['format']}, {prov['bytes']} bayt, sha256 {prov['sha256']}",
                      f"- kayıt sayısı: {prov['n_records']}, eşleşen: {prov['n_matched']}"]
            for r in prov["records"]:
                integ = ", ".join(f"{c['name']} {'uyuyor' if c['agree'] else 'UYMUYOR'}"
                                  for c in r["integrity"]["checks"]) or "kaydın kendi sağlaması yok"
                lines.append(f"- {r['accession'] or r['name']}"
                             + (f".{r['version']}" if r["version"] else "")
                             + f": {r['length']} harf, {r['molecule']}, tarih {r['date'] or '—'}, "
                               f"CRC64 {r['crc64'] or '—'} ({integ})")
        else:
            lines.append("- kayıt dosyası verilmedi")
        lines += ["", "## Eşleşmeler"]
        lines += [f"- {m['accession']}: {m['status']} — {m['detail']}" for m in result["matches"]] \
            or ["- yok"]
        lines += ["", "## Uyarılar"]
        lines += [f"- {a}" for a in result["advisories"]] or ["- yok"]
        lines += ["", "Sınır: biçim geçerliliği var olmak demek değildir. Bu araç bir accession'ın "
                      "gerçekten bulunduğunu, geri çekilmediğini ya da daha yeni bir sürümünün "
                      "çıktığını söyleyemez; bunun için kaydı kendiniz indirip buraya bırakın."]
        out = {"fetch_plan.txt": "\n".join(lines) + "\n"}
        seqs = [r for r in result["records"] if r.get("sequence")]
        if seqs:
            fa = []
            for r in seqs:
                label = (r.get("accession") or r.get("name") or "kayit")
                if r.get("version"):
                    label += f".{r['version']}"
                desc = " ".join(x for x in (r.get("description"), r.get("organism")) if x)
                fa.append(f">{label} {desc}".rstrip())
                seq = r["sequence"]
                fa += [seq[i:i + 60] for i in range(0, len(seq), 60)]
            out["records.fasta"] = "\n".join(fa) + "\n"
        return out

    def evidence_results(self, result: dict) -> list:
        s, prov = result["summary"], result["provenance"]
        subj = ", ".join(e["accession"] for e in result["requested"][:3]) or "—"
        if len(result["requested"]) > 3:
            subj += f" (+{len(result['requested']) - 3})"
        out = [{"name": "accessions_requested", "value": s["n_requested"], "unit": None, "subject": subj},
               {"name": "accessions_recognised", "value": s["n_valid"], "unit": None,
                "subject": "published RefSeq / INSDC / UniProtKB / PDB identifier formats"},
               {"name": "ambiguous_accessions", "value": s["n_ambiguous"], "unit": None,
                "subject": "strings matching more than one database format; reported, not guessed"},
               {"name": "records_supplied", "value": s["n_records"], "unit": None,
                "subject": f"{prov['format']}, {prov['bytes']} bytes, sha256 {prov['sha256'][:12]}"
                if prov["supplied"] else "no record supplied"},
               {"name": "accessions_matched", "value": s["n_matched"], "unit": None,
                "subject": "requested accession found inside the supplied record"},
               {"name": "version_problems", "value": s["n_version_problems"], "unit": None,
                "subject": f"strict_version={result['conditions']['strict_version']}"},
               {"name": "n_advisories", "value": result["n_advisories"], "unit": None,
                "subject": "advisory thresholds, not a pass/fail verdict"}]
        checks = [c for r in prov["records"] for c in r["integrity"]["checks"]]
        if checks:
            out.append({"name": "integrity_checks_passed",
                        "value": sum(1 for c in checks if c["agree"]), "unit": None,
                        "subject": f"{len(checks)} self-declared checks in the record "
                                   f"(UniProt CRC64, LOCUS length) recomputed"})
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["kind", "accession", "version", "database", "ambiguous", "status", "detail",
                "download_url", "command", "record_length", "record_date", "crc64"]
        rows = []
        status_by_acc = {m["accession"]: m for m in result["matches"]}
        prov_by_index = {r["index"]: r for r in result["provenance"]["records"]}
        for e in result["requested"]:
            m = status_by_acc.get(e["accession"], {})
            prov = prov_by_index.get(m.get("record_index")) if m.get("record_index") is not None else None
            plan = e["fetch"][0] if e["fetch"] else {}
            rows.append(["request", e["accession"], e["version"], e["database"] or "",
                         e["ambiguous"], m.get("status", "not_checked"),
                         m.get("detail", "") or e["reason"], plan.get("download_url", ""),
                         plan.get("command", ""), prov["length"] if prov else "",
                         prov["date"] if prov else "", prov["crc64"] if prov else ""])
            for extra in e["fetch"][1:]:
                rows.append(["alternative_database", e["accession"], e["version"], extra["database"],
                             True, "ambiguous", extra["database_label"], extra["download_url"],
                             extra["command"], "", "", ""])
        for r in result["provenance"]["records"]:
            rows.append(["record", r["accession"], r["version"], result["record_format"], False,
                         "parsed", r["name"], "", "", r["length"], r["date"], r["crc64"]])
        for risk in result["risks"]:
            rows.append(["advisory", risk["subject"], "", risk["type"], False, "advisory",
                         risk["message"], "", "", "", "", ""])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        record = len(inputs.get("record", "") or "")
        return 24.0 + record * 6 / 2**20


TOOL = AccessionTool()
