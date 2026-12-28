/* LocalBench — accession desk ("Accession"): format check, download plan, record verification.

   Who computes what:
     - Nothing is downloaded, here or in the engine. This panel never issues a request to NCBI, UniProt
       or RCSB, and neither does native.accession: the tool writes the official address and a curl
       command as *text* and stops. Two reasons, both deliberate: sequence data must not leave this
       machine, and the NCBI E-utilities policy expects a tool= and email= pair on every automated
       request, which would publish the user's own e-mail address. The user downloads the record with
       their own browser or their own curl, under their own identity, and drops the file back here.
     - Every verdict comes from the engine (native.accession) through the normal /api/jobs endpoint:
       which published format an identifier fits, which database owns it, whether the record you
       supplied really carries that accession and that version, whether the record's own integrity
       claims (UniProt CRC64, LOCUS length) survive recomputation, and the provenance block. The panel
       formats strings the engine produced; it classifies nothing itself.
     - The identifier patterns live in the engine only. The panel asks /api/native/accession/formats
       for them, so the rule text shown next to a rejected accession is the rule the engine applied.
       The one loose pattern below (AC_TOKEN) only *nominates* candidate tokens when scanning an
       inventory record's free text: the engine still decides whether each is a real accession.
     - The provider address is printed twice: as text to copy, and as a link the user may click. The
       link is a plain anchor with rel="noopener noreferrer" — clicking it is the user navigating their
       own browser under their own identity. No script in this panel ever requests any of these
       addresses, and no accession is sent anywhere unless the user clicks.
     - Privacy: only the three preferences (database, fetch_format, strict_version) are stored in
       localStorage. Accession numbers and the pasted record — which carries sequence data — stay in
       memory for this visit only, the same rule the other panels follow.

   Pure helpers (acSplit, acScanText, acRecordChars, acValidateParams, acReady, acMatchLabel,
   acDatabaseLabel, acPlanLines, acSummary, accessionCommands) are tested in node:
   tests/test_accession_panel.py. */

const AC_KEY = "localbench-accession-v1";
const AC_SETTING_KEYS = ["database", "fetch_format", "strict_version"];
// These mirror localbench.native.accession (MAX_ACCESSIONS, MAX_ACCESSION_LENGTH, MAX_RECORD_CHARS,
// MAX_RECORDS, MAX_SEQUENCE_LENGTH); tests/test_accession_panel.py asserts they stay in step.
const AC_MAX_ACCESSIONS = 50;
const AC_MAX_ACCESSION_LENGTH = 40;
const AC_MAX_RECORD_CHARS = 8000000;
const AC_MAX_RECORDS = 200;
const AC_MAX_SEQUENCE_LENGTH = 2000000;
// localbench.native.accession DATABASES and FETCH_FORMATS, in the engine's order
const AC_DATABASES = ["auto", "refseq-nucleotide", "refseq-protein", "insdc-nucleotide",
                      "insdc-protein", "uniprot", "pdb"];
const AC_FETCH_FORMATS = ["auto", "genbank", "fasta", "uniprot-text", "pdb", "cif"];

/* Loose on purpose: a run of letters, digits, underscores, dots and dashes that contains at least one
   digit. Used only to pick candidate tokens out of an inventory record's name, source and notes before
   handing them to the engine, which applies the real patterns. */
const AC_TOKEN = /\b[A-Za-z][A-Za-z0-9_]*[0-9][A-Za-z0-9_.-]*\b/g;

const AC_RISK_LABELS = {
  unrecognised_accession: "Tanınmayan accession",
  ambiguous_database: "Belirsiz veri tabanı",
  missing_version: "Sürüm numarası yok",
  accession_mismatch: "Kayıtta bulunamadı",
  version_mismatch: "Sürüm uyuşmazlığı",
  record_not_supplied: "Kayıt verilmedi",
  unexpected_record: "İstenmemiş kayıt",
  empty_sequence: "Dizi yok",
  duplicate_accession: "Yinelenen accession",
  checksum_mismatch: "Sağlama tutmadı",
  length_mismatch: "Uzunluk tutmadı",
};

const AC_MATCH_LABELS = {
  matched: "eşleşti",
  matched_secondary: "ikincil numarayla eşleşti",
  version_mismatch: "sürüm uyuşmazlığı",
  version_differs: "sürüm farklı (uyarı)",
  version_unknown: "kayıtta sürüm yok",
  missing: "kayıtta yok",
  not_checked: "denetlenmedi",
  unexpected_record: "istenmemiş kayıt",
};

const AC_DB_LABELS = {
  "refseq-nucleotide": "RefSeq nükleotit",
  "refseq-protein": "RefSeq protein",
  "insdc-nucleotide": "INSDC nükleotit (GenBank/ENA/DDBJ)",
  "insdc-protein": "INSDC protein (GenPept)",
  uniprot: "UniProtKB",
  "uniprot-name": "UniProtKB giriş adı",
  pdb: "PDB yapı kimliği",
  "pdb-extended": "Genişletilmiş PDB kimliği",
};

const AC_LIMITS = [
  "<b>Bu araç hiçbir şey indirmez.</b> Ne panel ne de motor NCBI, UniProt ya da RCSB'ye bağlanır: " +
    "resmî adres ve <code>curl</code> komutu yalnız <b>metin olarak</b> yazılır. Gerekçe iki tane ve " +
    "ikisi de bilinçli: dizi verisi bu makineden çıkmaz, ve NCBI E-utilities politikası her otomatik " +
    "istekte <code>tool=</code> ile <code>email=</code> bekler; bunu doldurmak kullanıcının e-posta " +
    "adresini dışarı yazmak olurdu. Kaydı kendi tarayıcınızla ya da kendi <code>curl</code>'ünüzle, " +
    "kendi kimliğinizle indirip buraya bırakırsınız.",
  "<b>Biçim geçerliliği, kaydın var olduğunu göstermez.</b> 'Geçerli' demek yalnızca şu demektir: bu " +
    "dizgi, o veri tabanının yayımlanmış accession kuralına uyuyor. <code>NM_123456.1</code> kurala " +
    "uyar ama o numarada bir kayıt olmayabilir; bunu ancak kaydı indirip buraya bırakınca " +
    "anlayabilirsiniz.",
  "<b>Biçim listesi genişler.</b> Veri tabanları zaman zaman yeni accession biçimi açar (ör. " +
    "genişletilmiş <code>PDB_</code> kimlikleri). Motordaki kural listesi kayıtlıdır ve sürümlenir; " +
    "gerçekten geçerli bir accession da burada 'tanınmadı' çıkabilir. Böyle bir durumda veri tabanını " +
    "elle seçin ya da kuralın güncellenmesini isteyin.",
  "<b>Bazı accession'lar birden çok biçime uyar.</b> Örneğin <code>P04637</code> hem UniProtKB hem de " +
    "INSDC nükleotit biçimine uyuyor; ağ olmadan hangisi olduğunu ayırmanın yolu yok. Bu durumda her " +
    "aday için ayrı indirme adresi üretilir ve 'belirsiz' işareti konur. FASTA ön eki " +
    "(<code>sp|</code>, <code>gb|</code>) varsa belirsizlik ondan çözülür.",
  "<b>Sürümsüz accession tekrarlanabilir değildir.</b> <code>NM_000546</code> 'o anki sürüm' demektir " +
    "ve veri tabanı güncellendiğinde başka bir diziyi gösterebilir. Tez, defter ve yöntem bölümü için " +
    "her zaman sürümlü yazın: <code>NM_000546.6</code>. Katı sürüm denetimi açıkken istenen sürüm ile " +
    "kayıttaki sürüm farkı uyuşmazlık sayılır.",
  "<b>Köken kaydı verdiğiniz baytları anlatır, veri tabanını değil.</b> sha256 sizin bıraktığınız " +
    "dosyanın özetidir. Dosyanın doğru kaynaktan geldiğini, accession eşleşmesi ve kaydın kendi " +
    "sağlama değerleri (UniProt CRC64, LOCUS uzunluğu) kadar gösterebilir; bir imza zinciri değildir.",
  "Kapsam bilerek sınırlıdır: en çok " + AC_MAX_ACCESSIONS + " accession (her biri " +
    AC_MAX_ACCESSION_LENGTH + " karakter), " + AC_MAX_RECORD_CHARS.toLocaleString("tr-TR") +
    " karakterlik kayıt dosyası, " + AC_MAX_RECORDS + " kayıt ve kayıt başına " +
    AC_MAX_SEQUENCE_LENGTH.toLocaleString("tr-TR") + " harf. GenBank, FASTA, UniProt düz metni ve " +
    "PDB/mmCIF başlığı okunur; EMBL, XML ve GFF biçimleri bağlı değildir.",
];

const AC_REFS = [
  "NCBI (2024). The NCBI Handbook / Entrez Programming Utilities Help: accession prefixes and E-utilities usage policy (tool ve email parametreleri, saniyede üç istek sınırı).",
  "Pruitt, K. D., Tatusova, T. & Maglott, D. R. (2007). NCBI reference sequences (RefSeq): a curated non-redundant sequence database of genomes, transcripts and proteins. Nucleic Acids Research, 35, D61–D65. doi:10.1093/nar/gkl842",
  "Karsch-Mizrachi, I., Takagi, T. & Cochrane, G. (2018). The international nucleotide sequence database collaboration. Nucleic Acids Research, 46(D1), D48–D51. doi:10.1093/nar/gkx1097",
  "The UniProt Consortium (2023). UniProt: the Universal Protein Knowledgebase in 2023. Nucleic Acids Research, 51(D1), D523–D531. doi:10.1093/nar/gkac1052",
  "Burley, S. K. et al. (2023). RCSB Protein Data Bank. Nucleic Acids Research, 51(D1), D488–D508. doi:10.1093/nar/gkac1077",
  "ISO 3309 / ECMA-182 CRC-64 polinomu: UniProtKB SQ satırındaki sağlama değeri. Test zamanında Biopython Bio.SeqUtils.CheckSum.crc64 ile karşılaştırılır.",
  "Cock, P. J. A. et al. (2009). Biopython: freely available Python tools for computational molecular biology and bioinformatics. Bioinformatics, 25(11), 1422–1423. doi:10.1093/bioinformatics/btp163 (yalnız test zamanı kıyas aracı)",
];

const AC = Object.assign({
  accessions: "",
  record: "",
  database: "auto",
  fetch_format: "auto",
  strict_version: true,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(AC_KEY)) || {};
    const safe = {};
    for (const k of AC_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const ACX = {
  busy: false,
  runSeq: 0,
  err: null,
  res: null,
  job: null,
  key: "",
  ex: null,
  status: null,
  fetchingStatus: false,
  invList: null,
  fetchingInv: false,
  open: null,
};

function acEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function acSave() {
  try {
    // Only the three preferences reach localStorage. Accession numbers identify a person's work and the
    // record box carries sequence data: neither is written to browser storage (project privacy rule).
    const out = {};
    for (const k of AC_SETTING_KEYS) out[k] = AC[k];
    localStorage.setItem(AC_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
/* Same split as localbench.native.accession.split_accessions: whitespace, comma or semicolon, user's order and
   spelling kept. Counting only; nothing is validated here. */
function acSplit(text) {
  const t = String(text == null ? "" : text).trim();
  if (!t) return [];
  return t.split(/[\s,;]+/).filter(Boolean);
}

/* Nominate accession-like tokens from free text (an inventory record's name, source and notes). The
   engine decides what is real: this only avoids sending whole sentences to the accessions box. */
function acScanText(text) {
  const t = String(text == null ? "" : text);
  const out = [];
  const seen = Object.create(null);
  let m;
  AC_TOKEN.lastIndex = 0;
  while ((m = AC_TOKEN.exec(t)) !== null) {
    const tok = m[0].replace(/[.,;:]+$/, "");
    if (!tok || tok.length > AC_MAX_ACCESSION_LENGTH) continue;
    const key = tok.toUpperCase();
    if (seen[key]) continue;
    seen[key] = true;
    out.push(tok);
    if (out.length >= AC_MAX_ACCESSIONS) break;
  }
  return out;
}

function acRecordChars(text) {
  return String(text == null ? "" : text).length;
}

/* Refuse what the engine would refuse, before spending a job on it. */
function acValidateParams(state) {
  const s = state || AC;
  const items = acSplit(s.accessions);
  if (!items.length) {
    return { ok: false, field: "accessions",
             message: "En az bir accession yazın (ör. NM_000546.6, P04637, L09137)." };
  }
  if (items.length > AC_MAX_ACCESSIONS) {
    return { ok: false, field: "accessions",
             message: `En çok ${AC_MAX_ACCESSIONS} accession; ${items.length} verildi.` };
  }
  const tooLong = items.filter(x => x.length > AC_MAX_ACCESSION_LENGTH);
  if (tooLong.length) {
    return { ok: false, field: "accessions",
             message: `Accession çok uzun (en çok ${AC_MAX_ACCESSION_LENGTH} karakter): ${tooLong[0].slice(0, 20)}…` };
  }
  const record = String(s.record == null ? "" : s.record);
  if (record.length > AC_MAX_RECORD_CHARS) {
    return { ok: false, field: "record",
             message: `Kayıt dosyası ${record.length.toLocaleString("tr-TR")} karakter; sınır ${AC_MAX_RECORD_CHARS.toLocaleString("tr-TR")}.` };
  }
  if (!AC_DATABASES.includes(s.database)) {
    return { ok: false, field: "database",
             message: `Veri tabanı ${AC_DATABASES.join(", ")} arasından seçilmeli.` };
  }
  if (!AC_FETCH_FORMATS.includes(s.fetch_format)) {
    return { ok: false, field: "fetch_format",
             message: `İndirme biçimi ${AC_FETCH_FORMATS.join(", ")} arasından seçilmeli.` };
  }
  return {
    ok: true, field: null, message: "",
    accessions: items.join("\n"),
    record: record.trim() ? record : "",
    params: {
      accessions: items.join("\n"),
      database: s.database,
      fetch_format: s.fetch_format,
      strict_version: !!s.strict_version,
    },
  };
}

function acReady() {
  return acValidateParams(AC).ok;
}

function acMatchLabel(status) {
  return AC_MATCH_LABELS[status] || String(status == null ? "—" : status);
}

function acDatabaseLabel(key) {
  return AC_DB_LABELS[key] || String(key == null || key === "" ? "—" : key);
}

/* Flatten the engine's fetch plans into one list the panel can print and the user can copy. Every URL
   here is text the engine wrote: no request was made for any of them. */
function acPlanLines(res) {
  const out = [];
  for (const e of ((res || {}).requested || [])) {
    for (const p of (e.fetch || [])) {
      out.push({
        accession: e.accession || e.raw || "",
        database: p.database || "",
        database_label: p.database_label || acDatabaseLabel(p.database),
        provider: p.provider || "",
        format: p.format || "",
        download_url: p.download_url || "",
        browser_url: p.browser_url || "",
        filename: p.filename || "",
        command: p.command || "",
        policy: p.policy || "",
        alternatives: p.alternatives || [],
      });
    }
  }
  return out;
}

/* A plain-text summary for the clipboard, the lab notebook and the thesis methods section. */
function acSummary(res) {
  const r = res || {};
  const s = r.summary || {};
  const c = r.conditions || {};
  const lines = [];
  lines.push("LocalBench — accession denetimi");
  lines.push(`İstenen: ${s.n_requested || 0} · geçerli: ${s.n_valid || 0} · tanınmayan: ${s.n_unrecognised || 0} · belirsiz: ${s.n_ambiguous || 0}`);
  lines.push(`Veri tabanı seçimi: ${c.database || "auto"} · indirme biçimi: ${c.fetch_format || "auto"} · katı sürüm: ${c.strict_version ? "açık" : "kapalı"}`);
  lines.push(`Ağ: ${r.network || "yok"}`);
  lines.push("");
  lines.push("Kimlikler:");
  for (const e of (r.requested || [])) {
    const verdict = !e.valid ? `GEÇERSİZ — ${e.reason || ""}`
      : e.ambiguous ? `belirsiz (${(e.candidates || []).map(x => x.label).join(" | ")})`
      : `${e.label || e.database}${e.version ? ` · sürüm .${e.version}` : " · sürümsüz"}`;
    lines.push(`  ${e.raw || e.accession}: ${verdict}`);
  }
  const prov = r.provenance || {};
  if (prov.supplied) {
    lines.push("");
    lines.push(`Kayıt dosyası: ${prov.format || "?"} · ${prov.bytes || 0} bayt · sha256 ${prov.sha256 || ""}`);
    for (const p of (prov.records || [])) {
      const integ = p.integrity || {};
      const verdict = integ.agree === null || integ.agree === undefined ? "sağlama iddiası yok"
        : integ.agree ? "kendi sağlama değerleriyle uyumlu" : "SAĞLAMA TUTMADI";
      lines.push(`  ${p.accession || p.name}${p.version ? "." + p.version : ""}: ${p.length} harf · crc64 ${p.crc64 || "—"} · ${verdict}`);
    }
    lines.push("");
    lines.push("Eşleşmeler:");
    for (const m of (r.matches || [])) {
      lines.push(`  ${m.accession}: ${acMatchLabel(m.status)} — ${m.detail || ""}`);
    }
  } else {
    lines.push("");
    lines.push("Kayıt dosyası verilmedi: yalnız biçim denetimi ve indirme planı.");
  }
  lines.push("");
  lines.push("İndirme planı (hiçbiri çağrılmadı, metin olarak üretildi):");
  for (const p of acPlanLines(r)) {
    lines.push(`  ${p.accession} → ${p.provider} (${p.format}): ${p.download_url}`);
  }
  if ((r.advisories || []).length) {
    lines.push("");
    lines.push("İşaretler:");
    for (const a of r.advisories) lines.push(`  - ${a}`);
  }
  return lines.join("\n");
}

/* ---------------------------------------------------------------- network + run */
async function acLoadStatus() {
  if (ACX.status !== null || ACX.fetchingStatus) return;
  ACX.fetchingStatus = true;
  try {
    ACX.status = await api("/api/native/accession/formats");
  } catch (e) {
    ACX.status = { error: e.message || String(e) };
  } finally {
    ACX.fetchingStatus = false;
    if (S.view === "accession") renderAccession();
  }
}

async function acLoadInventory() {
  if (ACX.invList !== null || ACX.fetchingInv) return;
  ACX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    ACX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => acScanText([x.name, x.source, x.notes].filter(Boolean).join(" ")).length);
  } catch (e) {
    ACX.invList = [];
  } finally {
    ACX.fetchingInv = false;
    if (S.view === "accession") renderAccession();
  }
}

async function acLoadExample(which) {
  if (ACX.busy) return;
  ACX.busy = true;
  if (S.view === "accession") renderAccession();
  try {
    ACX.ex = ACX.ex || await api("/api/native/examples");
    const ex = (ACX.ex["native.accession"] || {})[which || "genbank"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    AC.record = (ex.inputs || {}).record || "";
    if (ex.params) {
      if ("accessions" in ex.params) AC.accessions = ex.params.accessions;
      for (const k of AC_SETTING_KEYS) if (k in ex.params) AC[k] = ex.params[k];
    }
    ACX.runSeq += 1;
    ACX.res = null; ACX.ev = null; ACX.evErr = null;
    ACX.job = null;
    ACX.key = "";
    ACX.err = null;
    ACX.open = null;
    acSave();
  } catch (e) {
    ACX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    ACX.busy = false;
    if (S.view === "accession") renderAccession();
  }
}

/* Add accession-like tokens from an inventory record's own text. The engine still decides whether each
   one is a real accession; this only saves typing. */
function acPullInventory(id) {
  if (!id || ACX.busy) return;
  const item = (ACX.invList || []).find(x => x.id === id);
  if (!item) { toast("Envanter kaydı bulunamadı."); return; }
  const found = acScanText([item.name, item.source, item.notes].filter(Boolean).join(" "));
  if (!found.length) { toast(`${item.name} içinde accession benzeri bir dizgi yok.`); return; }
  const have = acSplit(AC.accessions).map(x => x.toUpperCase());
  const fresh = found.filter(x => !have.includes(x.toUpperCase()));
  if (!fresh.length) { toast("Bulunan dizgiler zaten listede."); return; }
  const room = AC_MAX_ACCESSIONS - have.length;
  if (room <= 0) { toast(`Liste dolu (en çok ${AC_MAX_ACCESSIONS} accession).`); return; }
  AC.accessions = (AC.accessions.trim() ? AC.accessions.trim() + "\n" : "") + fresh.slice(0, room).join("\n");
  toast(`${item.name}: ${Math.min(fresh.length, room)} aday accession eklendi (geçerliliğine motor karar verir).`);
  if (S.view === "accession") renderAccession();
}

function acOpenRecord(index) {
  const i = Number(index);
  ACX.open = ACX.open === i ? null : i;
  if (S.view === "accession") renderAccession();
}

/* Hand one parsed record to the workbench, named with its accession and version so nothing is silently
   renamed. The letters are the ones in the file the user supplied. */
function acOpenRecordSequence(index) {
  const rec = ((ACX.res || {}).records || [])[Number(index)];
  if (!rec) return;
  const seq = String(rec.sequence || "");
  if (!seq) { toast("Bu kayıtta dizi yok (yalnız başlık indirilmiş olabilir)."); return; }
  const name = (rec.accession || rec.name || "kayit") + (rec.version ? "." + rec.version : "");
  if (typeof openFasta === "function") {
    openFasta(`>${name} ${rec.description || ""}\n${seq}\n`, "accession_kayit");
    toast(`${name} tezgâha açıldı.`);
  }
}

function acCurrentKey() {
  const v = acValidateParams(AC);
  return v.ok ? (v.accessions + "\u0000" + v.record + "\u0000" + JSON.stringify(v.params)) : "";
}

async function acRun() {
  if (ACX.busy) return;
  const v = acValidateParams(AC);
  if (!v.ok) {
    ACX.err = { message: v.message, field: v.field };
    if (S.view === "accession") renderAccession();
    return;
  }
  const seq = ++ACX.runSeq;
  ACX.busy = true;
  ACX.err = null;
  if (S.view === "accession") renderAccession();
  const body = {
    tool: "native.accession",
    mode: S.mode,
    params: v.params,
    inputs: v.record ? { record: v.record } : {},
  };
  try {
    const r = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) {
      throw Object.assign(new Error(trMsg(posted.error || r.statusText)), { field: posted.field || null });
    }
    let j = posted;
    for (let i = 0; i < 400 && (j.status === "queued" || j.status === "running"); i++) {
      if (seq !== ACX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== ACX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    ACX.res = j.results;
    ACX.ev = j.evidence || null;
    ACX.evErr = j.evidence_error || null;
    ACX.job = j.id;
    ACX.key = v.accessions + "\u0000" + v.record + "\u0000" + JSON.stringify(v.params);
    ACX.err = null;
    ACX.open = (j.results.records || []).length ? 0 : null;
  } catch (e) {
    if (seq !== ACX.runSeq) return;
    ACX.res = null; ACX.ev = null; ACX.evErr = null;
    ACX.job = null;
    ACX.key = "";
    ACX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === ACX.runSeq) {
      ACX.busy = false;
      if (S.view === "accession") renderAccession();
    }
  }
}

/* ---------------------------------------------------------------- view */
function acSyncRunBtn() {
  const b = $("#ac-run");
  if (b) b.disabled = ACX.busy || !acReady();
}

function acIdTable(res) {
  const rows = (res.requested || []).map(e => {
    const verdict = !e.valid
      ? `<span class="badge warn">tanınmadı</span>`
      : e.ambiguous
        ? `<span class="badge warn">belirsiz</span>`
        : `<span class="badge ok">geçerli</span>`;
    const cand = (e.candidates || []).map(c => acEsc(c.label)).join("<br>") || "—";
    return `<tr>
      <td class="mono">${acEsc(e.raw)}</td>
      <td>${verdict}</td>
      <td>${cand}</td>
      <td class="mono">${acEsc(e.molecule || "—")}</td>
      <td class="mono">${e.version ? "." + acEsc(e.version) : "<b>yok</b>"}</td>
      <td>${e.reason ? acEsc(e.reason) : (e.notes || []).map(n => acEsc(n)).join("; ") || "—"}</td>
    </tr>`;
  }).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl">
    <thead><tr><th>Yazdığınız</th><th>Biçim</th><th>Veri tabanı adayları</th><th>Molekül</th>
      <th>Sürüm</th><th>Not / gerekçe</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function acMatchTable(res) {
  const rows = (res.matches || []).map(m => `<tr>
    <td class="mono">${acEsc(m.accession)}</td>
    <td><span class="badge ${m.status.startsWith("matched") ? "ok" : m.status === "not_checked" ? "info" : "warn"}">${acEsc(acMatchLabel(m.status))}</span></td>
    <td class="mono">${acEsc(m.record_accession || "—")}${m.record_version ? "." + acEsc(m.record_version) : ""}</td>
    <td>${acEsc(m.detail || "")}</td>
  </tr>`).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl">
    <thead><tr><th>İstenen</th><th>Durum</th><th>Kayıttaki</th><th>Ayrıntı</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function acPlanView(res) {
  const lines = acPlanLines(res);
  if (!lines.length) return "";
  return lines.map(p => `<div class="ac-plan">
    <div class="ac-planhead">
      <b class="mono">${acEsc(p.accession)}</b>
      <span class="muted">${acEsc(p.provider)} · ${acEsc(p.database_label)} · ${acEsc(p.format)}</span>
    </div>
    <pre class="ac-url mono">${acEsc(p.download_url)}</pre>
    <pre class="ac-url mono">${acEsc(p.command)}</pre>
    <p class="muted">Tarayıcıda açmak için: <a href="${acEsc(p.browser_url)}" target="_blank" rel="noopener noreferrer">${acEsc(p.browser_url)}</a> · dosya adı <code>${acEsc(p.filename)}</code></p>
    <p class="muted ac-policy">${acEsc(p.policy)}</p>
  </div>`).join("");
}

function acRecordView(res) {
  const recs = res.records || [];
  if (!recs.length) return "";
  const prov = (res.provenance || {}).records || [];
  const rows = recs.map((r, i) => {
    const p = prov[i] || {};
    const integ = p.integrity || {};
    const ok = integ.agree;
    return `<tr class="${ACX.open === i ? "ac-sel" : ""}">
      <td><button type="button" class="btn ghost xs ac-rec" data-rec="${i}">${i + 1}</button></td>
      <td class="mono">${acEsc(r.accession || r.name || "—")}${r.version ? "." + acEsc(r.version) : ""}</td>
      <td>${acEsc(r.description || "—")}</td>
      <td class="mono">${acEsc(r.molecule || "—")}</td>
      <td class="mono">${acEsc((r.sequence || "").length)}</td>
      <td><span class="badge ${ok === false ? "warn" : ok === true ? "ok" : "info"}">${ok === false ? "tutmadı" : ok === true ? "✓ uyumlu" : "iddia yok"}</span></td>
    </tr>`;
  }).join("");
  const open = ACX.open === null ? null : recs[ACX.open];
  const openProv = ACX.open === null ? null : (prov[ACX.open] || {});
  const detail = !open ? "" : `<details class="pq-adv-box" open><summary>${acEsc(open.accession || open.name)}: kaydın kendi iddiaları ve köken satırı</summary>
    <ul class="pm-lims">
      <li>Biçim: <code>${acEsc(open.source_format || "?")}</code>${open.organism ? ` · organizma: ${acEsc(open.organism)}` : ""}${open.date ? ` · tarih: ${acEsc(open.date)}` : ""}</li>
      <li>İkincil/diğer numaralar: <span class="mono">${acEsc((open.accessions || []).join(", ") || "—")}</span></li>
      <li>Dizi sha256: <span class="mono">${acEsc(openProv.sequence_sha256 || "—")}</span></li>
      <li>CRC64 (harflerden hesaplandı): <span class="mono">${acEsc(openProv.crc64 || "—")}</span></li>
      ${((openProv.integrity || {}).checks || []).map(c => `<li>${acEsc(c.name)}: kayıt <span class="mono">${acEsc(c.declared)}</span> yazıyor, dosyadan hesaplanan <span class="mono">${acEsc(c.computed)}</span> — ${c.agree ? "<b>✓ uyumlu</b>" : "<b class=\"ac-bad\">tutmadı</b>"}<br><span class="muted">${acEsc(c.note || "")}</span></li>`).join("")}
    </ul>
    <div class="row cd-actions">
      <button type="button" class="btn ghost sm" id="ac-rec-seq">Bu kaydın dizisini tezgâha aç</button>
    </div>
  </details>`;
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl">
    <thead><tr><th>#</th><th>Accession</th><th>Açıklama</th><th>Molekül</th><th>Harf</th><th>Kendi sağlaması</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>
  ${detail}`;
}

function renderAccession() {
  const el = $("#accession");
  if (!el) return;
  if (ACX.status === null) acLoadStatus();
  if (ACX.invList === null) acLoadInventory();

  const errField = f => (ACX.err && ACX.err.field === f) ? " err" : "";
  const stale = !!(ACX.res && ACX.key && ACX.key !== acCurrentKey());
  const items = acSplit(AC.accessions);
  const chars = acRecordChars(AC.record);
  const st = ACX.status || {};

  let body = "";
  if (ACX.res) {
    const r = ACX.res;
    const s = r.summary || {};
    const c = r.conditions || {};
    const prov = r.provenance || {};
    const riskRows = (r.risks || []).map(x => `<tr>
      <td>${acEsc(AC_RISK_LABELS[x.type] || x.type)}</td>
      <td class="mono">${acEsc(x.subject || "—")}</td>
      <td>${acEsc(x.message)}</td>
    </tr>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">Accession listesi, kayıt ya da ayarlar son koşudan sonra değişti; güncel sonuç için yeniden denetleyin.</div>` : ""}
      <div class="pq-head">
        <div>
          <h3 class="pq-title">${acEsc(s.n_valid)}/${acEsc(s.n_requested)} accession biçime uyuyor${prov.supplied ? ` — ${acEsc(s.n_matched)}/${acEsc(s.n_records)} kayıt eşleşti` : " — kayıt verilmedi"}</h3>
          <p class="muted pq-sub">veri tabanı ${acEsc(c.database || "auto")} · indirme biçimi ${acEsc(c.fetch_format || "auto")} · katı sürüm ${c.strict_version ? "açık" : "kapalı"}</p>
        </div>
        <div class="pq-badges">
          <span class="badge ${s.n_unrecognised ? "warn" : "ok"}">${s.n_unrecognised ? acEsc(s.n_unrecognised) + " tanınmadı" : "✓ hepsi tanındı"}</span>
          ${s.n_ambiguous ? `<span class="badge warn">${acEsc(s.n_ambiguous)} belirsiz</span>` : ""}
          ${s.n_version_problems ? `<span class="badge warn">${acEsc(s.n_version_problems)} sürüm sorunu</span>` : ""}
          ${s.n_missing ? `<span class="badge warn">${acEsc(s.n_missing)} kayıtta yok</span>` : ""}
          <span class="badge info">ağ: yok</span>
        </div>
      </div>
      ${verifStrip(ACX.job, ACX.ev, ACX.evErr)}


      <div class="pq-sec">
        <h4>Kimlik denetimi</h4>
        <p class="muted">'Geçerli', yalnızca dizginin o veri tabanının yayımlanmış kuralına uyduğunu söyler; o numarada bir kayıt olduğunu göstermez.</p>
        ${acIdTable(r)}
      </div>

      ${riskRows ? `<div class="pq-sec">
        <h4>İşaretler (tavsiye niteliğinde)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Tür</th><th>Konu</th><th>Açıklama</th></tr></thead>
          <tbody>${riskRows}</tbody>
        </table></div>
      </div>` : `<p class="pq-ok-note">Tanınmayan accession, belirsiz veri tabanı, eksik sürüm, sağlama uyuşmazlığı ya da istenmemiş kayıt işareti çıkmadı.</p>`}

      <div class="pq-sec">
        <h4>İndirme planı — <span class="ac-nonet">hiçbiri çağrılmadı</span></h4>
        <p class="muted">Adresler ve komutlar <b>metin olarak</b> üretildi. Kaydı kendi tarayıcınızla ya da kendi <code>curl</code>'ünüzle, kendi kimliğinizle indirin; sonra dosyayı yukarıdaki kutuya bırakıp bu aracı yeniden çalıştırın: accession eşleşmesi ve köken kaydı o zaman çıkar.</p>
        ${acPlanView(r)}
      </div>

      ${prov.supplied ? `<div class="pq-sec">
        <h4>Verdiğiniz kayıt</h4>
        <p class="muted mono">${acEsc(prov.format || "?")} · ${acEsc((prov.bytes || 0).toLocaleString("tr-TR"))} bayt · sha256 ${acEsc(prov.sha256 || "")}</p>
        ${acRecordView(r)}
        <p class="muted lc-caveat">${acEsc(prov.note || "")}</p>
      </div>

      <div class="pq-sec">
        <h4>Accession eşleşmesi</h4>
        ${acMatchTable(r)}
      </div>` : ""}

      ${(r.record_notes || []).length || (r.record_errors || []).length ? `<div class="pq-sec">
        <h4>Dosya okuma notları</h4>
        <ul class="pm-lims">${(r.record_errors || []).map(x => `<li><b class="ac-bad">${acEsc(x)}</b></li>`).join("")}${(r.record_notes || []).map(x => `<li>${acEsc(x)}</li>`).join("")}</ul>
      </div>` : ""}

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="ac-copy">Özeti kopyala</button>
        <button type="button" class="btn ghost sm" id="ac-copy-cmd">İndirme komutlarını kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${acEsc(encodeURIComponent(ACX.job || ""))}/file/fetch_plan.txt" download>İndirme planı (TXT)</a>
        ${(r.records || []).length ? `<a class="btn ghost sm" href="/api/jobs/${acEsc(encodeURIComponent(ACX.job || ""))}/file/records.fasta" download>Kayıt dizileri (FASTA)</a>` : ""}
        <a class="btn ghost sm" href="/api/jobs/${acEsc(encodeURIComponent(ACX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${acEsc(encodeURIComponent(ACX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${acEsc(ACX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Accession numaralarını yazın: motor her birini o veri tabanının <b>yayımlanmış biçim kuralına</b> göre denetler, sahibini adlandırır ve resmî indirme adresiyle <code>curl</code> komutunu <b>metin olarak</b> üretir. <b>Hiçbir adrese bağlanılmaz.</b> Kaydı kendiniz indirip aşağıdaki kutuya bırakırsanız, accession ve sürüm eşleşmesi, kaydın kendi sağlama değerleri (UniProt CRC64, LOCUS uzunluğu) ve alıntılanabilir bir köken kaydı da çıkar.</p>`;
  }

  const invOpts = (ACX.invList || []).map(it =>
    `<option value="${acEsc(it.id)}">${acEsc(it.name)}</option>`
  ).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Accession ile kayıt çekme (ağ çağrısı yapılmadan)</h2>
    <p class="nt-lead"><b>Accession biçimini denetler, sahibi veri tabanını adlandırır, resmî indirme adresini ve komutunu metin olarak yazar; indirdiğiniz kaydı accession, sürüm ve kendi sağlama değerleriyle doğrular.</b>
      LocalBench kaydı <b>indirmez</b>: ne bu panel ne de motor NCBI, UniProt ya da RCSB'ye bağlanır. Dizi verisi bu makineden çıkmaz ve NCBI'nin istediği <code>tool=</code>/<code>email=</code> çifti bilerek boş bırakılır — kaydı kendi kimliğinizle siz indirirsiniz.</p>
    ${st.formats ? `<p class="muted">Tanınan biçim kuralları: <b>${acEsc((st.formats || []).length)}</b> desen · FASTA ön ekleri: <b>${acEsc((st.prefixes || []).length)}</b> · ağ: <b>${acEsc(st.network || "yok")}</b></p>`
      : (ACX.status === null ? `<p class="muted">Biçim kuralları yükleniyor…</p>` : `<p class="muted">Biçim kuralları alınamadı; denetim yine de motorda yapılır.</p>`)}
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Accession girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="ac-ex-gb" ${ACX.busy ? "disabled" : ""}>GenBank örneği</button>
          <button type="button" class="btn ghost sm" id="ac-ex-up" ${ACX.busy ? "disabled" : ""}>UniProt örneği</button>
          <button type="button" class="btn ghost sm" id="ac-ex-plan" ${ACX.busy ? "disabled" : ""}>Yalnız plan örneği</button>
          <button type="button" class="btn ghost sm" id="ac-clear" ${ACX.busy ? "disabled" : ""}>Temizle</button>
        </div>

        <label class="dg-f">Accession numaraları (satır, virgül ya da boşlukla; en çok ${AC_MAX_ACCESSIONS})
          <textarea id="ac-acc" class="in mono cl-in${errField("accessions")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder="NM_000546.6&#10;P04637&#10;1TUP">${acEsc(AC.accessions)}</textarea></label>
        <p class="muted ms-cnt">${items.length} accession${items.length ? ` · sınır ${AC_MAX_ACCESSIONS}` : ""}</p>
        ${invOpts ? `<div class="cd-srcbar">
          <select class="in cd-invsel" id="ac-inv" aria-label="Envanter kaydından accession ara" ${ACX.busy ? "disabled" : ""}><option value="">Envanter kaydından accession ara…</option>${invOpts}</select>
        </div>` : ""}

        <label class="dg-f">İndirdiğiniz kayıt (isteğe bağlı: GenBank, FASTA, UniProt düz metni, PDB/mmCIF)
          <textarea id="ac-rec" class="in mono cl-in${errField("record")}" rows="7" spellcheck="false"
            autocomplete="off" placeholder="LOCUS       NM_000546 …  ya da  ID   P53_HUMAN …">${acEsc(AC.record)}</textarea></label>
        <p class="muted ms-cnt">${chars ? chars.toLocaleString("tr-TR") + " karakter" : "kayıt yok: yalnız biçim denetimi ve indirme planı üretilir"}${chars > AC_MAX_RECORD_CHARS ? ` · <b>sınır aşıldı</b>` : ""}</p>
        <div class="cd-srcbar">
          <label class="btn ghost xs">Dosyadan oku<input type="file" id="ac-file" accept=".gb,.gbk,.genbank,.gp,.txt,.dat,.fa,.fasta,.faa,.fna,.pdb,.cif,.mmcif" hidden></label>
        </div>

        <div class="cd-grid">
          <label class="dg-f">Veri tabanı
            <select id="ac-db" class="in${errField("database")}">
              <option value="auto" ${AC.database === "auto" ? "selected" : ""}>Otomatik (biçimden tanı)</option>
              <option value="refseq-nucleotide" ${AC.database === "refseq-nucleotide" ? "selected" : ""}>RefSeq nükleotit (NM_, NC_, XM_…)</option>
              <option value="refseq-protein" ${AC.database === "refseq-protein" ? "selected" : ""}>RefSeq protein (NP_, XP_, WP_…)</option>
              <option value="insdc-nucleotide" ${AC.database === "insdc-nucleotide" ? "selected" : ""}>INSDC nükleotit (GenBank/ENA/DDBJ)</option>
              <option value="insdc-protein" ${AC.database === "insdc-protein" ? "selected" : ""}>INSDC protein (GenPept)</option>
              <option value="uniprot" ${AC.database === "uniprot" ? "selected" : ""}>UniProtKB</option>
              <option value="pdb" ${AC.database === "pdb" ? "selected" : ""}>PDB yapı kimliği</option>
            </select>
          </label>
          <label class="dg-f">İndirme biçimi
            <select id="ac-fmt" class="in${errField("fetch_format")}">
              <option value="auto" ${AC.fetch_format === "auto" ? "selected" : ""}>Veri tabanının olağan biçimi</option>
              <option value="genbank" ${AC.fetch_format === "genbank" ? "selected" : ""}>GenBank / GenPept düz metin</option>
              <option value="fasta" ${AC.fetch_format === "fasta" ? "selected" : ""}>FASTA (yalnız dizi)</option>
              <option value="uniprot-text" ${AC.fetch_format === "uniprot-text" ? "selected" : ""}>UniProt düz metin (.txt)</option>
              <option value="pdb" ${AC.fetch_format === "pdb" ? "selected" : ""}>PDB koordinat dosyası (.pdb)</option>
              <option value="cif" ${AC.fetch_format === "cif" ? "selected" : ""}>mmCIF (.cif)</option>
            </select>
          </label>
        </div>
        <label class="ms-marks"><input type="checkbox" id="ac-strict" ${AC.strict_version ? "checked" : ""}> İstenen sürüm ile kayıttaki sürüm farkını uyuşmazlık say</label>
        <p class="muted">Sürümsüz accession 'o anki sürüm' demektir ve tekrarlanabilir değildir: tez ve defter için her zaman <code>NM_000546.6</code> gibi sürümlü yazın.</p>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="ac-run" ${ACX.busy || !acReady() ? "disabled" : ""}>${ACX.busy ? "Denetleniyor…" : "Denetle ve plan üret"}</button>
        </div>
        ${ACX.err ? `<div class="warns err" role="alert">${acEsc(ACX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca veri tabanı, indirme biçimi ve sürüm denetimi tercihleri <code>localStorage</code>'da tutulur; accession listesi ve kayıt metni tarayıcı kalıcı belleğine yazılmaz. Hiçbir adrese bağlanılmaz, hiçbir dizi bu makineden çıkmaz.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${AC_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${AC_REFS.map(x => `<li>${acEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  on("#ac-acc", "oninput", e => { AC.accessions = e.target.value; acSyncRunBtn(); });
  on("#ac-rec", "oninput", e => { AC.record = e.target.value; acSyncRunBtn(); });
  on("#ac-db", "onchange", e => { AC.database = e.target.value; acSave(); acSyncRunBtn(); });
  on("#ac-fmt", "onchange", e => { AC.fetch_format = e.target.value; acSave(); acSyncRunBtn(); });
  on("#ac-strict", "onchange", e => { AC.strict_version = !!e.target.checked; acSave(); acSyncRunBtn(); });
  on("#ac-run", "onclick", () => acRun());
  on("#ac-ex-gb", "onclick", () => acLoadExample("genbank"));
  on("#ac-ex-up", "onclick", () => acLoadExample("uniprot"));
  on("#ac-ex-plan", "onclick", () => acLoadExample("plan"));
  on("#ac-inv", "onchange", e => { if (e.target.value) acPullInventory(e.target.value); });
  on("#ac-rec-seq", "onclick", () => acOpenRecordSequence(ACX.open));
  on("#ac-file", "onchange", e => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    // Read in the browser only: the bytes go into the record box, nothing is uploaded anywhere but the
    // local job the user then starts.
    f.text().then(t => {
      if (t.length > AC_MAX_RECORD_CHARS) {
        toast(`${f.name} ${t.length.toLocaleString("tr-TR")} karakter; sınır ${AC_MAX_RECORD_CHARS.toLocaleString("tr-TR")}.`);
        return;
      }
      AC.record = t;
      ACX.runSeq += 1;
      ACX.res = null; ACX.ev = null; ACX.evErr = null;
      ACX.job = null;
      ACX.key = "";
      ACX.open = null;
      renderAccession();
      toast(`${f.name} okundu (${t.length.toLocaleString("tr-TR")} karakter).`);
    }).catch(err => toast("Dosya okunamadı: " + (err.message || err)));
  });
  on("#ac-clear", "onclick", () => {
    AC.accessions = "";
    AC.record = "";
    ACX.runSeq += 1;
    ACX.res = null; ACX.ev = null; ACX.evErr = null;
    ACX.job = null;
    ACX.key = "";
    ACX.err = null;
    ACX.open = null;
    renderAccession();
  });
  for (const btn of $$(".ac-rec")) btn.onclick = () => acOpenRecord(btn.getAttribute("data-rec"));
  const copy = (text, okMsg) => {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast(okMsg)).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için indirme planı dosyasını indirin.");
    }
  };
  on("#ac-copy", "onclick", () => { if (ACX.res) copy(acSummary(ACX.res), "Özet panoya kopyalandı."); });
  on("#ac-copy-cmd", "onclick", () => {
    if (!ACX.res) return;
    const text = acPlanLines(ACX.res).map(p => p.command).join("\n");
    copy(text, "İndirme komutları panoya kopyalandı (hiçbiri çalıştırılmadı).");
  });
}

function accessionCommands() {
  const haveRes = !!ACX.res;
  return [
    { l: "Accession denetimi ve indirme planı (ağ çağrısı yok)", run: () => nav("accession") },
    { l: "Accession — GenBank kaydı örneğini yükle", run: () => { nav("accession"); acLoadExample("genbank"); } },
    { l: "Accession — UniProt kaydı örneğini yükle", run: () => { nav("accession"); acLoadExample("uniprot"); } },
    { l: "Accession — yalnız indirme planı örneğini yükle", run: () => { nav("accession"); acLoadExample("plan"); } },
    { l: "Accession — özeti panoya kopyala", off: haveRes ? null : "hazır sonuç yok",
      run: () => { nav("accession"); const b = $("#ac-copy"); if (b) b.click(); } },
    { l: "Accession — indirme komutlarını panoya kopyala", off: haveRes ? null : "hazır sonuç yok",
      run: () => { nav("accession"); const b = $("#ac-copy-cmd"); if (b) b.click(); } },
  ];
}
