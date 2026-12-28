/* LocalBench — offline Sanger (.ab1) trace reading view ("Sanger").

   Who computes what:
     - The ABIF file is parsed, quality-trimmed (Mott), oriented, aligned against the reference and compared
       base by base by the engine (native.sanger, standard library only) through the normal /api/jobs
       endpoint, so every run produces a reproducible job plus a Biopython cross-checked evidence record.
       This module calls no bases, computes no alignment and re-reads no chromatogram: it draws the numbers
       the engine already returned (peak heights, per-base Phred values, per-point curves around differences).
     - The .ab1 file is read in the browser only to turn its bytes into base64 for the job input. It is never
       modified and never written anywhere; the engine opens it read-only as well.
     - Privacy: only reading preferences (orientation, trim, thresholds, alignment scores) go to
       localStorage. The trace, the read and the reference sequence stay in memory for this visit only.

   Pure helpers (sgNum, sgStrictNum, sgBytes, sgQvClass, sgValidateParams, sgReady, sgSummary, sgQualityPlot,
   sgPeakProfile, sgChromatogram, sgBase64FromBytes, sangerCommands) are tested in node:
   tests/test_sanger_panel.py. */

const SG_KEY = "localbench-sanger-v1";
const SG_SETTING_KEYS = ["orientation", "trim_cutoff", "trim_min_len", "min_variant_qv",
                         "secondary_peak_ratio", "match", "mismatch", "gap_open", "gap_extend"];
const SG_MAX_TRACE_BYTES = 8000000;       // mirrors sanger.MAX_TRACE_BYTES
const SG_MAX_REFERENCE_NT = 60000;        // mirrors sanger.MAX_REFERENCE_NT
const SG_MIN_REFERENCE_NT = 20;           // mirrors sanger.MIN_REFERENCE_NT

// The four dye channels in the order the engine reports them, with the colours Sanger viewers have used
// since ABI's own software: a reader who knows chromatograms should not have to learn a new palette.
const SG_CHANNELS = [
  { base: "A", color: "#1b9e4b" },
  { base: "C", color: "#1f6feb" },
  { base: "G", color: "#20242c" },
  { base: "T", color: "#d9342b" },
];

const SG_TYPES = {
  substitution: "Baz değişimi",
  insertion: "Okumada fazladan baz (insersiyon)",
  deletion: "Okumada eksik baz (delesyon)",
  ambiguous: "Çağrılamayan baz (N)",
};

const SG_LIMITS = [
  "Bazlar yeniden çağrılmaz. Dizi ve kalite değerleri cihazın yazdığı haliyle kullanılır; bu araç ham " +
    "eğriden kendi baz çağrısını yapmaz, dolayısıyla cihazın çağrı hatasını düzeltemez.",
  "İkincil tepe oranı bir işarettir, allel çağrısı değildir: heterozigotluk, karışık koloni, tepe altı " +
    "gürültü ve boya sızması aynı orana yol açabilir. Tek okumadan genotip çıkarılmaz; ters yönden " +
    "doğrulama gerekir.",
  "Kalite kırpması ders kitabındaki Mott algoritmasıdır (en yüksek puanlı kesintisiz bölge, son baz dâhil). " +
    "Biopython'un 'abi-trim' uygulaması aynı pencerenin son bazını atar; bu bir baz fark her koşuda " +
    "ölçülüp kanıt kaydına yazılır.",
  "Referansla karşılaştırma tek bir okumanın tek bir çift hizalamasıdır (affine boşluk cezalı Gotoh, " +
    "glocal). Bu bir birleştirme (assembly) değildir: iki yönlü okuma birleştirme, konsensüs ve kontig " +
    "üretimi yapılmaz.",
  "Bir 'fark', bu okuma ile referans olarak verilen dizi arasındaki farktır. Referans yanlışsa farklar da " +
    "yanlış olur; mutasyon kararı için beklenen diziyi doğrulamak kullanıcıya aittir.",
  "Tekrar bölgelerinde ve homopolimerlerde aynı puanı veren birden çok hizalama bitişi olabilir; böyle bir " +
    "durumda boşluk konumu tek değildir ve sonuçta eşit puanlı bitiş sayısı bildirilir.",
  "Baz çağrıları, kalite değerleri, kırpma penceresi ve hizalama puanı her koşuda Biopython 1.85 ile " +
    "çapraz kontrol edilir; uyuşmazlık kanıt kaydında açıkça bildirilir.",
];

const SG_REFS = [
  "Applied Biosystems. ABIF File Format Specification and Tag Dictionary (Rev. 2, 2006/2009).",
  "Ewing, B. & Green, P. (1998). Base-calling of automated sequencer traces using phred. II. Error probabilities. Genome Research, 8(3), 186–194. doi:10.1101/gr.8.3.186",
  "Ewing, B. et al. (1998). Base-calling of automated sequencer traces using phred. I. Accuracy assessment. Genome Research, 8(3), 175–185. doi:10.1101/gr.8.3.175",
  "Richard Mott (1997). Trace alignment and some of its applications. (Mott kırpma algoritmasının kaynağı; phred/EMBOSS uygulamalarında kullanılır.)",
  "Gotoh, O. (1982). An improved algorithm for matching biological sequences. Journal of Molecular Biology, 162(3), 705–708. doi:10.1016/0022-2836(82)90398-9",
  "Cock, P. J. A. et al. (2009). Biopython: freely available Python tools for computational molecular biology and bioinformatics. Bioinformatics, 25(11), 1422–1423. doi:10.1093/bioinformatics/btp163 (çapraz kontrol)",
];

const SG = Object.assign({
  orientation: "auto",
  trim_cutoff: 0.05,
  trim_min_len: 20,
  min_variant_qv: 20,
  secondary_peak_ratio: 0.25,
  match: 5,
  mismatch: -4,
  gap_open: -10,
  gap_extend: -1,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(SG_KEY)) || {};
    const safe = {};
    for (const k of SG_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted: the trace bytes, the reference sequence and every result stay in memory for this visit.
const SGX = {
  busy: false,
  saving: false,
  ev: null,      // the run's evidence record, shown inline by verifStrip()
  evErr: null,
  runSeq: 0,
  err: null,
  res: null,
  job: null,
  key: "",
  ex: null,
  invList: null,
  fetchingInv: false,
  trace: "",            // base64 payload of the .ab1 file
  traceName: "",
  traceBytes: 0,
  traceDemo: false,
  reference: "",
  refName: "",
  win: 0,               // which difference's chromatogram window is shown
  reading: false,
};

function sgEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function sgSave() {
  try {
    // Only reading preferences are persisted (privacy rule: trace, read and reference never leave memory).
    const out = {};
    for (const k of SG_SETTING_KEYS) out[k] = SG[k];
    localStorage.setItem(SG_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function sgNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function sgStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  return Number(v);
}

function sgBytes(n) {
  const b = Number(n);
  if (!Number.isFinite(b) || b < 0) return "—";
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1).replace(".", ",")} KB`;
  return `${(b / (1024 * 1024)).toFixed(2).replace(".", ",")} MB`;
}

function sgQvClass(q) {
  // a difference inside a gap has no single quality value: null must read as "not measured", and Number(null)
  // would quietly turn that into a zero, i.e. into the worst possible base
  if (q == null || q === "") return "sg-q-na";
  const n = Number(q);
  if (!Number.isFinite(n)) return "sg-q-na";
  if (n >= 30) return "sg-q-hi";
  if (n >= 20) return "sg-q-mid";
  return "sg-q-lo";
}

/* base64 of a byte array, in chunks so a multi-megabyte trace does not blow the argument limit. */
function sgBase64FromBytes(bytes) {
  const CHUNK = 0x8000;
  let bin = "";
  for (let i = 0; i < bytes.length; i += CHUNK) {
    bin += String.fromCharCode.apply(null, bytes.subarray ? bytes.subarray(i, i + CHUNK) : bytes.slice(i, i + CHUNK));
  }
  return btoa(bin);
}

function sgValidateParams(state, trace, reference) {
  const S0 = state || {};
  if (!trace) {
    return { ok: false, field: "trace", message: "Önce bir .ab1 iz dosyası seçin ya da sentetik örneği yükleyin." };
  }
  const ref = String(reference == null ? "" : reference).trim();
  if (ref) {
    const letters = ref.replace(/^>[^\n]*\n?/, "").replace(/\s+/g, "");
    if (letters.length < SG_MIN_REFERENCE_NT) {
      return { ok: false, field: "reference",
               message: `Referans dizi en az ${SG_MIN_REFERENCE_NT} nt olmalı (${letters.length} verildi). Referansı boş bırakırsanız yalnız kalite raporu üretilir.` };
    }
    if (letters.length > SG_MAX_REFERENCE_NT) {
      return { ok: false, field: "reference",
               message: `Referans dizi en çok ${SG_MAX_REFERENCE_NT} nt olabilir (${letters.length} verildi).` };
    }
  }

  const num = (key, field, { min, max, int, label }) => {
    const n = sgStrictNum(S0[key]);
    if (Number.isNaN(n)) return `${label} sayısal olmalı.`;
    if (int && !Number.isInteger(n)) return `${label} tam sayı olmalı.`;
    if (n < min || n > max) return `${label} ${String(min).replace(".", ",")} ile ${String(max).replace(".", ",")} arasında olmalı.`;
    return null;
  };
  const checks = [
    ["trim_cutoff", "trim_cutoff", { min: 0.0001, max: 0.5, label: "Kırpma kesme olasılığı" }],
    ["trim_min_len", "trim_min_len", { min: 1, max: 5000, int: true, label: "En kısa pencere" }],
    ["min_variant_qv", "min_variant_qv", { min: 0, max: 93, int: true, label: "Fark için en düşük kalite" }],
    ["secondary_peak_ratio", "secondary_peak_ratio", { min: 0.01, max: 1, label: "İkincil tepe oranı" }],
    ["match", "match", { min: 1, max: 100, int: true, label: "Eşleşme puanı" }],
    ["mismatch", "mismatch", { min: -100, max: -1, int: true, label: "Uyumsuzluk cezası" }],
    ["gap_open", "gap_open", { min: -200, max: -1, int: true, label: "Boşluk açma cezası" }],
    ["gap_extend", "gap_extend", { min: -200, max: -1, int: true, label: "Boşluk uzatma cezası" }],
  ];
  for (const [key, field, opts] of checks) {
    const msg = num(key, field, opts);
    if (msg) return { ok: false, field, message: msg };
  }
  if (!["auto", "forward", "reverse"].includes(S0.orientation)) {
    return { ok: false, field: "orientation", message: "Yön 'auto', 'forward' ya da 'reverse' olmalı." };
  }
  // the engine refuses this combination too; saying it here keeps the user from waiting for a job to fail
  if (sgStrictNum(S0.gap_open) + sgStrictNum(S0.gap_extend) > sgStrictNum(S0.mismatch)) {
    return { ok: false, field: "gap_open",
             message: "Boşluk açma + uzatma cezası uyumsuzluk cezasından ağır olmalı: daha ucuz bir boşluk bu hizalama modelinde optimal sonucu garanti etmez." };
  }

  const params = {};
  for (const k of SG_SETTING_KEYS) params[k] = k === "orientation" ? S0[k] : Number(S0[k]);
  return { ok: true, params, reference: ref, field: null, message: "" };
}

function sgReady() {
  return sgValidateParams(SG, SGX.trace, SGX.reference).ok && !SGX.reading;
}

function sgCurrentKey() {
  const v = sgValidateParams(SG, SGX.trace, SGX.reference);
  if (!v.ok) return "";
  // the trace itself can be megabytes: its length plus the file name identify it well enough for a staleness
  // check, and the engine's own sha256 is what the result reports
  return [SGX.trace.length, SGX.traceName, v.reference, JSON.stringify(v.params)].join("\u0000");
}

function sgSummary(res) {
  if (!res) return "";
  const t = res.trace || {}, q = res.quality || {}, tr = res.trim || {}, rd = res.read || {};
  const lines = [
    `LocalBench — Sanger iz okuması: ${t.sample || "örnek adı yok"} (${t.model || "cihaz bilinmiyor"})`,
    `Dosya: ${sgBytes(t.bytes)}, ABIF ${t.abif_version}, ${t.points} nokta, sha256 ${(t.sha256 || "").slice(0, 16)}…`,
    `Kalite: ortalama Q${sgNum(q.mean_qv, 2)}, medyan Q${sgNum(q.median_qv, 0)}, Q20 %${sgNum(q.q20_percent, 1)}, Q30 %${sgNum(q.q30_percent, 1)}`,
    `Kırpma (Mott, kesme ${sgNum(tr.cutoff)}): ${tr.start}–${tr.end} (${tr.length_nt} nt), pencere ortalaması Q${sgNum(tr.mean_qv, 2)}`,
    `Okuma: ${rd.length_nt} nt, yön ${rd.orientation}${rd.reverse_complemented ? " (ters tümleyen alındı)" : ""}, GC %${sgNum(rd.gc_percent, 1)}`,
  ];
  const aln = res.alignment;
  if (aln) {
    lines.push(`Hizalama (${aln.mode}): puan ${aln.score}, benzerlik %${sgNum(aln.identity_percent, 2)}, ` +
               `${aln.matches} eşleşme / ${aln.mismatches} uyumsuzluk / ${aln.gaps} boşluk, CIGAR ${aln.cigar}`);
    lines.push(`Referans: ${(res.reference || {}).name || "ad yok"}, pencere ${(res.reference || {}).aligned_start}–${(res.reference || {}).aligned_end} / ${(res.reference || {}).length_nt} nt`);
  } else {
    lines.push("Hizalama yapılmadı: referans dizi verilmedi, yalnız kalite raporu üretildi.");
  }
  lines.push("", "Farklar:");
  if ((res.variants || []).length) {
    for (const v of res.variants) {
      lines.push(`- ${v.label} (${SG_TYPES[v.type] || v.type}), okuma konumu ${v.read_position}, ` +
                 `kalite ${v.quality == null ? "—" : "Q" + v.quality}, ${v.confident ? "güvenilir" : "eşiğin altında"}` +
                 (v.secondary_ratio == null ? "" : `, ikincil tepe oranı ${sgNum(v.secondary_ratio, 2)}`));
    }
  } else {
    lines.push(aln ? "- yok" : "- referans verilmediği için aranmadı");
  }
  if ((res.mixed_bases || []).length) {
    lines.push("", `Karışık tepe işareti (fark dışı): ${res.mixed_bases.map(m => `${m.read_position}${m.base} (${sgNum(m.secondary_ratio, 2)})`).join(", ")}`);
  }
  lines.push("", "Uyarılar:");
  lines.push(...((res.advisories || []).length ? res.advisories.map(a => `- ${a}`) : ["- yok"]));
  lines.push("", "Model: bazlar yeniden çağrılmaz, dosya değiştirilmez, tek okumadan genotip çıkarılmaz.");
  return lines.join("\n");
}

/* Per-base Phred profile with the trim window marked. Pure: numbers in, SVG string out. */
function sgQualityPlot(track, trim, opts) {
  const qs = Array.isArray(track) ? track : [];
  if (!qs.length) return "";
  const o = opts || {};
  const W = o.width || 960, H = o.height || 120, pad = 18;
  const n = qs.length;
  const maxQ = Math.max(60, ...qs);
  const x = i => pad + (W - 2 * pad) * (n <= 1 ? 0 : i / (n - 1));
  const y = q => H - pad - (H - 2 * pad) * (Math.max(0, Math.min(maxQ, q)) / maxQ);
  // one bar per base would be thousands of nodes: the profile is drawn as a filled polyline instead, which
  // keeps every value (no averaging, no dropping) while staying one path
  const pts = qs.map((q, i) => `${x(i).toFixed(1)},${y(q).toFixed(1)}`).join(" ");
  const start = Math.max(1, Number((trim || {}).start) || 0), end = Number((trim || {}).end) || 0;
  const band = end > start
    ? `<rect x="${x(start - 1).toFixed(1)}" y="${pad - 6}" width="${(x(end - 1) - x(start - 1)).toFixed(1)}" height="${H - 2 * pad + 12}" class="sg-qband"></rect>`
    : "";
  const q20 = `<line x1="${pad}" y1="${y(20).toFixed(1)}" x2="${W - pad}" y2="${y(20).toFixed(1)}" class="sg-q20"></line>`;
  const q30 = `<line x1="${pad}" y1="${y(30).toFixed(1)}" x2="${W - pad}" y2="${y(30).toFixed(1)}" class="sg-q30"></line>`;
  return `<svg class="sg-qplot" viewBox="0 0 ${W} ${H}" role="img" preserveAspectRatio="none"
      aria-label="Baz başına kalite profili: ${n} baz, kırpma penceresi ${start}–${end}">
    ${band}${q20}${q30}
    <polyline class="sg-qline" points="${pts}"></polyline>
    <text class="sg-axl" x="${pad}" y="${y(20) - 3}">Q20</text>
    <text class="sg-axl" x="${pad}" y="${y(30) - 3}">Q30</text>
    <text class="sg-axl" x="${W - pad}" y="${H - 4}" text-anchor="end">${n} baz</text>
  </svg>`;
}

/* Called-base peak heights across the whole read: an overview, one column per base, four channels.
   Differences and flagged mixed peaks are marked. Pure. */
function sgPeakProfile(peaks, variants, mixed, opts) {
  const ps = Array.isArray(peaks) ? peaks : [];
  if (!ps.length) return "";
  const o = opts || {};
  const W = o.width || 960, H = o.height || 150, pad = 16;
  const n = ps.length;
  let top = 1;
  for (const p of ps) for (const h of (p.heights || [])) if (h > top) top = h;
  const x = i => pad + (W - 2 * pad) * (n <= 1 ? 0 : i / (n - 1));
  const y = h => H - pad - (H - 2 * pad) * (Math.max(0, h) / top);
  const paths = SG_CHANNELS.map((c, k) => {
    const pts = ps.map((p, i) => `${x(i).toFixed(1)},${y((p.heights || [])[k] || 0).toFixed(1)}`).join(" ");
    return `<polyline points="${pts}" fill="none" stroke="${c.color}" stroke-width="1" opacity="0.85"></polyline>`;
  }).join("");
  const marks = (variants || []).map(v => {
    const i = Number(v.read_position) - 1;
    if (!(i >= 0 && i < n)) return "";
    return `<line x1="${x(i).toFixed(1)}" y1="${pad - 8}" x2="${x(i).toFixed(1)}" y2="${H - pad}" class="sg-vmark"></line>`;
  }).join("");
  const mixMarks = (mixed || []).map(m => {
    const i = Number(m.read_position) - 1;
    if (!(i >= 0 && i < n)) return "";
    return `<line x1="${x(i).toFixed(1)}" y1="${pad - 8}" x2="${x(i).toFixed(1)}" y2="${H - pad}" class="sg-mmark"></line>`;
  }).join("");
  return `<svg class="sg-profile" viewBox="0 0 ${W} ${H}" role="img" preserveAspectRatio="none"
      aria-label="Okuma boyunca çağrılan bazların tepe yükseklikleri: ${n} baz, ${(variants || []).length} fark, ${(mixed || []).length} karışık tepe işareti">
    ${paths}${marks}${mixMarks}
    <text class="sg-axl" x="${pad}" y="${H - 3}">1</text>
    <text class="sg-axl" x="${W - pad}" y="${H - 3}" text-anchor="end">${n}</text>
  </svg>`;
}

/* The real chromatogram: per-point dye curves around one difference, with the called bases under them.
   `win` is one entry of result.trace_windows. Pure. */
function sgChromatogram(win, opts) {
  if (!win || !win.channels) return "";
  const o = opts || {};
  const series = SG_CHANNELS.map(c => (win.channels[c.base] || []));
  const n = Math.max(...series.map(s => s.length), 0);
  if (!n) return "";
  const H = o.height || 170, pad = 22, lane = 16;
  const W = o.width || Math.max(480, Math.min(1600, n * 7));
  let top = 1;
  for (const s of series) for (const h of s) if (h > top) top = h;
  const x = i => pad + (W - 2 * pad) * (n <= 1 ? 0 : i / (n - 1));
  const y = h => H - pad - lane - (H - 2 * pad - lane) * (Math.max(0, h) / top);
  const curves = SG_CHANNELS.map((c, k) => {
    const pts = series[k].map((h, i) => `${x(i).toFixed(1)},${y(h).toFixed(1)}`).join(" ");
    return `<polyline points="${pts}" fill="none" stroke="${c.color}" stroke-width="1.6"></polyline>`;
  }).join("");
  const from = Number(win.from_point) || 0;
  const hit = Number(win.call_index);
  const letters = (win.bases || []).map(b => {
    const i = Number(b.peak) - from;
    if (!(i >= 0 && i < n)) return "";
    const ch = SG_CHANNELS.find(c => c.base === b.base);
    const isHit = Number(b.call_index) === hit;
    return `<text x="${x(i).toFixed(1)}" y="${H - 6}" text-anchor="middle" class="sg-bchar${isHit ? " sg-bhit" : ""}"
        fill="${ch ? ch.color : "#20242c"}">${sgEsc(b.base)}</text>` +
      (isHit ? `<line x1="${x(i).toFixed(1)}" y1="${pad - 10}" x2="${x(i).toFixed(1)}" y2="${H - pad - lane}" class="sg-vmark"></line>` : "");
  }).join("");
  return `<svg class="sg-chrom" viewBox="0 0 ${W} ${H}" role="img"
      aria-label="Kromatogram: referans konumu ${win.reference_position}, okuma konumu ${win.read_position}, ${n} ölçüm noktası">
    ${curves}${letters}
  </svg>`;
}

/* ---------------------------------------------------------------- data in */
async function sgReadFile(file) {
  if (!file) return;
  if (file.size > SG_MAX_TRACE_BYTES) {
    SGX.err = { field: "trace", message: `Dosya ${sgBytes(file.size)}: en çok ${sgBytes(SG_MAX_TRACE_BYTES)} okunabilir.` };
    if (S.view === "sanger") renderSanger();
    return;
  }
  SGX.reading = true;
  SGX.err = null;
  if (S.view === "sanger") renderSanger();
  try {
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    const magic = String.fromCharCode(...bytes.slice(0, 4));
    if (magic !== "ABIF") {
      throw new Error("Bu dosya ABIF (.ab1) değil: ilk dört bayt 'ABIF' olmalı. Dosyayı dizileme merkezinden geldiği hâliyle seçin.");
    }
    SGX.trace = sgBase64FromBytes(bytes);
    SGX.traceName = file.name || "iz.ab1";
    SGX.traceBytes = bytes.length;
    SGX.traceDemo = false;
    SGX.res = null; SGX.ev = null; SGX.evErr = null; SGX.job = null; SGX.key = ""; SGX.win = 0;
    SGX.runSeq += 1;
  } catch (e) {
    SGX.err = { field: "trace", message: "Dosya okunamadı: " + (e.message || e) };
  } finally {
    SGX.reading = false;
    if (S.view === "sanger") renderSanger();
  }
}

async function sgLoadExample(which) {
  if (SGX.busy || SGX.reading) return;
  SGX.busy = true;
  if (S.view === "sanger") renderSanger();
  try {
    SGX.ex = SGX.ex || await api("/api/native/examples");
    const ex = (SGX.ex["native.sanger"] || {})[which || "reference"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    SGX.trace = String(ex.inputs.trace || "").replace(/^data:[^,]*,/, "");
    SGX.traceBytes = Math.floor(SGX.trace.length * 3 / 4);
    SGX.traceName = "sentetik_ornek.ab1 (DEMO)";
    SGX.traceDemo = true;
    SGX.reference = ex.inputs.reference || "";
    SGX.refName = ex.inputs.reference ? "sentetik referans (DEMO)" : "";
    if (ex.params) for (const k of SG_SETTING_KEYS) if (k in ex.params) SG[k] = ex.params[k];
    SGX.res = null; SGX.ev = null; SGX.evErr = null; SGX.job = null; SGX.key = ""; SGX.win = 0; SGX.err = null;
    SGX.runSeq += 1;
    sgSave();
    toast("Sentetik iz yüklendi. Yapay veri; biyolojik sonuç değildir.");
  } catch (e) {
    SGX.err = { field: null, message: "Örnek yüklenemedi: " + (e.message || e) };
  } finally {
    SGX.busy = false;
    if (S.view === "sanger") renderSanger();
  }
}

async function sgLoadInventory() {
  if (SGX.invList !== null || SGX.fetchingInv) return;
  SGX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    SGX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => (x.kind === "dna" || x.kind === "plasmid") && Number(x.length) >= SG_MIN_REFERENCE_NT
                   && Number(x.length) <= SG_MAX_REFERENCE_NT);
  } catch (e) {
    SGX.invList = [];
  } finally {
    SGX.fetchingInv = false;
    if (S.view === "sanger") renderSanger();
  }
}

function sgPullWorkbench() {
  if (SGX.busy) { toast("Okuma sürerken yeni referans yüklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d || d.type !== "dna" || !(d.seq || "").length) { toast("Tezgâhta uygun DNA belgesi yok."); return; }
  SGX.reference = `>${(d.name || "referans").replace(/\s+/g, "_")}\n${d.seq}`;
  SGX.refName = "tezgâh: " + (d.name || "referans");
  SGX.res = null; SGX.ev = null; SGX.evErr = null; SGX.job = null; SGX.key = "";
  if (S.view === "sanger") renderSanger();
}

async function sgPullInventory(id) {
  if (SGX.busy || !id) return;
  try {
    const rec = await api("/api/inventory/" + encodeURIComponent(id));
    const name = (rec && rec.name) || "kayit";
    const fasta = (rec && rec.fasta) || (rec && rec.sequence ? `>${String(name).replace(/\s+/g, "_")}\n${rec.sequence}\n` : "");
    if (!fasta) { toast("Kayıtta dizi yok."); return; }
    SGX.reference = fasta;
    SGX.refName = "envanter: " + name;
    SGX.res = null; SGX.ev = null; SGX.evErr = null; SGX.job = null; SGX.key = "";
  } catch (e) {
    toast("Envanterden okunamadı: " + (e.message || e));
  } finally {
    if (S.view === "sanger") renderSanger();
  }
}

/* ---------------------------------------------------------------- run */
async function sgRun() {
  if (SGX.busy) return;
  const v = sgValidateParams(SG, SGX.trace, SGX.reference);
  if (!v.ok) {
    SGX.err = { message: v.message, field: v.field };
    if (S.view === "sanger") renderSanger();
    return;
  }
  const seq = ++SGX.runSeq;
  SGX.busy = true;
  SGX.err = null;
  if (S.view === "sanger") renderSanger();
  const inputs = { trace: SGX.trace };
  if (v.reference) inputs.reference = v.reference;
  const body = { tool: "native.sanger", mode: S.mode, params: v.params, inputs };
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
      if (seq !== SGX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== SGX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    SGX.res = j.results;
    SGX.ev = j.evidence || null;
    SGX.evErr = j.evidence_error || null;
    SGX.job = j.id;
    SGX.key = sgCurrentKey();
    SGX.win = 0;
    SGX.err = null;
  } catch (e) {
    if (seq !== SGX.runSeq) return;
    SGX.res = null; SGX.ev = null; SGX.evErr = null;
    SGX.job = null;
    SGX.key = "";
    SGX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === SGX.runSeq) {
      SGX.busy = false;
      if (S.view === "sanger") renderSanger();
    }
  }
}

async function sgSaveToInventory() {
  if (SGX.saving || !SGX.res) return;
  const res = SGX.res;
  const rd = res.read || {}, tr = res.trim || {}, q = res.quality || {};
  if (!rd.sequence) { toast("Kaydedilecek okuma yok: kalite kırpması pencere bırakmadı."); return; }
  SGX.saving = true;
  const btn = $("#sg-save-inv");
  if (btn) btn.disabled = true;
  try {
    const aln = res.alignment;
    await api("/api/inventory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: (rd.name || "sanger_okuma") + "_trimmed",
        kind: "dna",
        circular: false,
        tags: ["sanger", rd.orientation, res.clean ? "temiz" : "isaretli"].filter(Boolean).join(","),
        notes: `Sanger okuması (${(res.trace || {}).model || "cihaz bilinmiyor"}): pencere ${tr.start}–${tr.end} ` +
          `(${tr.length_nt} nt), pencere Q${sgNum(tr.mean_qv, 1)}, iz ortalaması Q${sgNum(q.mean_qv, 1)}, ` +
          (aln ? `referansa benzerlik %${sgNum(aln.identity_percent, 2)}, ${(res.variants || []).length} fark, ` : "referans verilmedi, ") +
          `iş ${SGX.job || "-"}`,
        sequence: rd.sequence,
        source: "native.sanger",
      }),
    });
    SGX.invList = null;
    if (typeof INVX === "object" && INVX) INVX.data = null;
    toast("Kırpılmış okuma envantere kaydedildi (var/state.db).");
    if (S.view === "sanger") sgLoadInventory();
  } catch (e) {
    toast("Envantere kaydedilemedi: " + (e.message || e));
  } finally {
    SGX.saving = false;
    const b2 = $("#sg-save-inv");
    if (b2) b2.disabled = false;
  }
}

/* ---------------------------------------------------------------- view */
function sgSyncRunBtn() {
  const b = $("#sg-run");
  if (b) b.disabled = SGX.busy || !sgReady();
}

function sgVerifyList(ver) {
  const names = {
    quality_length_matches_calls: "Kalite dizisinin uzunluğu baz çağrısı sayısıyla aynı",
    trim_window_inside_read: "Kırpma penceresi okumanın içinde",
    trimmed_read_is_a_slice_of_the_calls: "Kırpılmış okuma, çağrıların birebir bir dilimi",
    read_is_forward_or_its_reverse_complement: "Bildirilen okuma ya ileri yöndeki dizi ya da onun ters tümleyeni",
    peaks_match_calls: "Tepe konumu sayısı baz çağrısı sayısıyla uyumlu",
    alignment_columns_equal_length: "Hizalamanın iki satırı aynı uzunlukta",
    alignment_rebuilds_the_read: "Hizalamadan okuma birebir geri kuruluyor",
    alignment_rebuilds_the_reference_window: "Hizalamadan referans penceresi birebir geri kuruluyor",
    cigar_covers_every_column: "CIGAR her hizalama sütununu kapsıyor",
  };
  return Object.entries(ver || {}).map(([k, ok]) =>
    `<li class="${ok ? "sg-vok" : "sg-vbad"}">${ok ? "✓" : "✗"} ${sgEsc(names[k] || k)}</li>`).join("");
}

function renderSanger() {
  const el = $("#sanger");
  if (!el) return;
  if (SGX.invList === null) sgLoadInventory();

  const errField = f => (SGX.err && SGX.err.field === f) ? " err" : "";
  const stale = !!(SGX.res && SGX.key && SGX.key !== sgCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbDna = !!(d && d.type === "dna" && (d.seq || "").length >= SG_MIN_REFERENCE_NT);

  let body = "";
  if (SGX.res) {
    const r = SGX.res;
    const t = r.trace || {}, q = r.quality || {}, tr = r.trim || {}, rd = r.read || {}, ref = r.reference || {};
    const aln = r.alignment;
    const wins = r.trace_windows || [];
    const win = wins[Math.min(SGX.win, Math.max(0, wins.length - 1))];

    const varRows = (r.variants || []).map((v, i) => `<tr class="${v.confident ? "" : "sg-weak"}">
      <td class="mono"><b>${sgEsc(v.label)}</b></td>
      <td>${sgEsc(SG_TYPES[v.type] || v.type)}</td>
      <td class="mono">${sgEsc(v.reference_position)}</td>
      <td class="mono">${sgEsc(v.read_position)}</td>
      <td class="mono ${sgQvClass(v.quality)}">${v.quality == null ? "—" : "Q" + v.quality}</td>
      <td class="mono">${v.secondary_ratio == null ? "—" : sgNum(v.secondary_ratio, 2)}</td>
      <td class="mono sg-ctx">${sgEsc(v.reference_context)}<br>${sgEsc(v.read_context)}</td>
      <td>${wins.some(w => w.read_position === v.read_position)
        ? `<button type="button" class="btn ghost xs" data-sgwin="${i}">Kromatogram</button>` : "—"}</td>
    </tr>`).join("");

    const mixRows = (r.mixed_bases || []).map(m => `<tr>
      <td class="mono">${sgEsc(m.read_position)}</td>
      <td class="mono">${sgEsc(m.base)}</td>
      <td class="mono">${sgNum(m.secondary_ratio, 3)}</td>
    </tr>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">İz, referans ya da parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      ${SGX.traceDemo ? `<div class="warns" role="note">Bu sonuç <b>sentetik</b> bir iz dosyasından üretildi: gerçek cihaz verisi değildir, biyolojik sonuç çıkarılamaz.</div>` : ""}

      <div class="pq-head">
        <div>
          <h3 class="pq-title">${sgEsc(t.sample || "örnek adı yok")} — ${sgEsc(rd.length_nt)} nt güvenilir okuma</h3>
          <p class="muted pq-sub">${sgEsc(t.model || "cihaz bilinmiyor")} · ${sgEsc(t.points)} ölçüm noktası ·
            ${sgEsc(q.n_calls)} baz çağrısı · ABIF ${sgEsc(t.abif_version)} · ${sgBytes(t.bytes)} ·
            sha256 <span class="mono">${sgEsc((t.sha256 || "").slice(0, 16))}…</span></p>
        </div>
        <div class="pq-badges">
          <span class="badge ${q.mean_qv >= 30 ? "ok" : "warn"}">Ortalama Q${sgNum(q.mean_qv, 1)}</span>
          <span class="badge ${tr.length_nt >= 300 ? "ok" : "warn"}">Pencere ${sgEsc(tr.length_nt)} nt</span>
          ${aln ? `<span class="badge ${aln.identity_percent >= 99 ? "ok" : "warn"}">Benzerlik %${sgNum(aln.identity_percent, 2)}</span>` : ""}
          <span class="badge ${r.clean ? "ok" : "warn"}">${r.clean ? "✓ Uyarı yok" : `${sgEsc(r.n_advisories)} uyarı`}</span>
        </div>
      </div>

      ${verifStrip(SGX.job, SGX.ev, SGX.evErr)}

      ${(r.advisories || []).length ? `<div class="warns" role="status"><ul class="pm-lims">
        ${r.advisories.map(a => `<li>${sgEsc(a)}</li>`).join("")}</ul></div>` : ""}
      ${(r.file_warnings || []).length ? `<div class="warns" role="note"><b>Dosya notları:</b><ul class="pm-lims">
        ${r.file_warnings.map(a => `<li>${sgEsc(a)}</li>`).join("")}</ul></div>` : ""}

      <div class="pq-sec">
        <h4>Kalite profili ve kırpma penceresi</h4>
        ${sgQualityPlot(r.quality_track, tr)}
        <div class="pq-pkpis">
          <div><span class="muted">Pencere</span><strong>${sgEsc(tr.start)}–${sgEsc(tr.end)}</strong></div>
          <div><span class="muted">Pencere ortalaması</span><strong class="${sgQvClass(tr.mean_qv)}">Q${sgNum(tr.mean_qv, 2)}</strong></div>
          <div><span class="muted">İz ortalaması</span><strong class="${sgQvClass(q.mean_qv)}">Q${sgNum(q.mean_qv, 2)}</strong></div>
          <div><span class="muted">Q20 / Q30</span><strong>%${sgNum(q.q20_percent, 1)} / %${sgNum(q.q30_percent, 1)}</strong></div>
          <div><span class="muted">En uzun Q20 dizisi</span><strong>${sgEsc(q.longest_q20_run_nt)} nt</strong></div>
          <div><span class="muted">Atılan baz</span><strong>${sgEsc(tr.trimmed_5p_nt)} + ${sgEsc(tr.trimmed_3p_nt)}</strong></div>
        </div>
        <p class="muted">Kırpma: ${sgEsc(tr.algorithm)}, kesme olasılığı ${sgNum(tr.cutoff)}, en kısa pencere ${sgEsc(tr.min_length_nt)} nt.
          Gölgeli alan güvenilir penceredir; çizgiler Q20 ve Q30 eşikleridir.</p>
      </div>

      <div class="pq-sec">
        <h4>Okuma boyunca tepe yükseklikleri</h4>
        ${sgPeakProfile(r.peaks, r.variants, r.mixed_bases)}
        <p class="muted">Çağrılan bazların dört kanaldaki tepe yüksekliği (A yeşil, C mavi, G siyah, T kırmızı).
          Dik çizgiler: <span class="sg-leg-v">farklar</span> ve <span class="sg-leg-m">karışık tepe işaretleri</span>.
          Bu, baz çözünürlüğünde bir genel görünümdür; noktasal eğri aşağıdaki kromatogramdadır.</p>
      </div>

      <div class="pq-sec">
        <h4>Okuma</h4>
        <div class="pq-pkpis">
          <div><span class="muted">Yön</span><strong>${rd.orientation === "reverse" ? "ters (ters tümleyen alındı)" : "ileri"}</strong></div>
          <div><span class="muted">Uzunluk</span><strong>${sgEsc(rd.length_nt)} nt</strong></div>
          <div><span class="muted">GC</span><strong>%${sgNum(rd.gc_percent, 1)}</strong></div>
          <div><span class="muted">N (çağrılamayan)</span><strong>${sgEsc(rd.n_ambiguous)}</strong></div>
        </div>
        <textarea class="in mono sg-read" rows="4" readonly spellcheck="false">${sgEsc(rd.sequence)}</textarea>
      </div>

      ${aln ? `<div class="pq-sec">
        <h4>Referansla hizalama</h4>
        <div class="pq-pkpis">
          <div><span class="muted">Puan</span><strong>${sgEsc(aln.score)}</strong></div>
          <div><span class="muted">Benzerlik</span><strong>%${sgNum(aln.identity_percent, 2)}</strong></div>
          <div><span class="muted">Eşleşme / uyumsuzluk</span><strong>${sgEsc(aln.matches)} / ${sgEsc(aln.mismatches)}</strong></div>
          <div><span class="muted">Boşluk</span><strong>${sgEsc(aln.gaps)} (${sgEsc(aln.gap_openings)} açılış)</strong></div>
          <div><span class="muted">CIGAR</span><strong class="mono">${sgEsc(aln.cigar)}</strong></div>
          <div><span class="muted">Referans kapsaması</span><strong>%${sgNum(ref.coverage_percent, 1)}</strong></div>
        </div>
        <p class="muted">Referans: ${sgEsc(ref.name || "ad yok")} — pencere ${sgEsc(ref.aligned_start)}–${sgEsc(ref.aligned_end)} / ${sgEsc(ref.length_nt)} nt.
          Yön puanları: ileri ${sgEsc((aln.orientation_scores || {}).forward)}, ters ${sgEsc((aln.orientation_scores || {}).reverse)}.
          ${aln.ties > 1 ? `<b>Aynı puanı veren ${sgEsc(aln.ties)} bitiş var: boşluk konumu tek değil.</b>` : ""}</p>
        <details class="sg-alnbox"><summary>Hizalamayı göster</summary>
          <pre class="mono sg-aln">${sgEsc((aln.lines || []).join("\n"))}</pre></details>
      </div>` : `<p class="pq-ok-note">Referans dizi verilmedi: yalnız kalite raporu üretildi, fark araması yapılmadı.
        Bir referans eklerseniz bu okuma ona hizalanır ve farklar listelenir.</p>`}

      <div class="pq-sec">
        <h4>Farklar${aln ? ` (${sgEsc((r.variants || []).length)})` : ""}</h4>
        ${varRows ? `<div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Fark</th><th>Tür</th><th>Referans</th><th>Okuma</th><th>Kalite</th><th>İkincil tepe</th>
            <th>Bağlam (referans / okuma)</th><th></th></tr></thead>
          <tbody>${varRows}</tbody></table></div>`
        : `<p class="muted">${aln ? "Bu okumada referansa göre fark bulunmadı." : "Referans verilmediği için fark aranmadı."}</p>`}
      </div>

      ${win ? `<div class="pq-sec">
        <h4>Kromatogram — referans ${sgEsc(win.reference_position)}, okuma ${sgEsc(win.read_position)}</h4>
        ${sgChromatogram(win)}
        <p class="muted">Ham ölçüm noktaları ${sgEsc(win.from_point)}–${sgEsc(win.to_point)}; işaretli harf farkın bulunduğu çağrıdır.
          ${wins.length > 1 ? `Bu izde ${sgEsc(wins.length)} fark penceresi var; tablodaki “Kromatogram” düğmeleriyle geçin.` : ""}</p>
      </div>` : ""}

      ${mixRows ? `<div class="pq-sec">
        <h4>Karışık tepe işaretleri (farkların dışında)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Okuma konumu</th><th>Çağrılan baz</th><th>İkincil / birincil oran</th></tr></thead>
          <tbody>${mixRows}</tbody></table></div>
        <p class="muted">Bu bir işarettir, allel çağrısı değildir: eşik ${sgNum((r.conditions || {}).secondary_peak_ratio, 2)}.
          Karışık koloni, heterozigotluk, boya sızması ve tepe altı gürültü aynı orana yol açabilir.</p>
      </div>` : ""}

      <details class="sg-meta"><summary>Dosya alanları ve kendi kendine doğrulama</summary>
        <div class="pq-pkpis">
          <div><span class="muted">Dosyadaki etiket</span><strong>${sgEsc((r.fields || {}).counts ? r.fields.counts.in_file : "—")}</strong></div>
          <div><span class="muted">Korunan</span><strong>${sgEsc((r.fields || {}).counts ? r.fields.counts.preserved : "—")}</strong></div>
          <div><span class="muted">Desteklenmeyen</span><strong>${sgEsc((r.fields || {}).counts ? r.fields.counts.unsupported : "—")}</strong></div>
          <div><span class="muted">Bilinmeyen</span><strong>${sgEsc((r.fields || {}).counts ? r.fields.counts.unknown : "—")}</strong></div>
        </div>
        <p class="muted">Dosya salt okunur açıldı ve hiç değiştirilmedi; “desteklenmeyen” alanlar okunmadı, kaybedilmedi.</p>
        <ul class="sg-verify">${sgVerifyList(r.verification)}</ul>
        <p class="muted mono">cihaz: ${sgEsc(t.instrument || "—")} · boya: ${sgEsc(t.dye_set || "—")} · kuyu: ${sgEsc(t.well || "—")} ·
          şerit: ${sgEsc(t.lane)} · koşu: ${sgEsc(t.run_start || "—")} · yazılım: ${sgEsc(t.software || "—")} ·
          etiketler: ${sgEsc(t.calls_tag)}/${sgEsc(t.quality_tag)}/${sgEsc(t.peak_tag)}</p>
      </details>

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="sg-save-inv" ${SGX.saving || !rd.sequence ? "disabled" : ""}>Okumayı envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="sg-open-wb" ${rd.sequence ? "" : "disabled"}>Okumayı tezgâhta aç</button>
        <button type="button" class="btn ghost sm" id="sg-copy">Raporu kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${sgEsc(encodeURIComponent(SGX.job || ""))}/file/read_trimmed.fasta" download>Kırpılmış okuma (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${sgEsc(encodeURIComponent(SGX.job || ""))}/file/alignment.txt" download>Hizalama ve farklar (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${sgEsc(encodeURIComponent(SGX.job || ""))}/export/csv" download>Fark tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${sgEsc(encodeURIComponent(SGX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${sgEsc(encodeURIComponent(SGX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${sgEsc(SGX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Dizileme merkezinden gelen <b>.ab1</b> dosyasını seçin. Motor dosyayı salt okunur açar,
      kalite değerlerini Mott algoritmasıyla kırpar, okumayı (gerekirse ters tümleyerek) referansa hizalar ve
      farkları kalite + ikincil tepe kanıtıyla listeler. Referans vermezseniz yalnız kalite raporu üretilir.</p>`;
  }

  const invOpts = (SGX.invList || []).map(it =>
    `<option value="${sgEsc(it.id)}">${sgEsc(it.name)} (${sgEsc(it.length)} nt)</option>`).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Sanger dizileme sonucunu oku (.ab1): kalite, kırpma ve beklenen diziyle karşılaştırma</h2>
    <p class="nt-lead"><b>Bir .ab1 izini okur, kalitesini raporlar, güvenilir pencereyi kırpar ve beklenen diziyle baz baz karşılaştırır.</b>
      Her şey bu bilgisayarda hesaplanır; baz çağrıları, kalite değerleri, kırpma penceresi ve hizalama puanı her koşuda Biopython ile çapraz kontrol edilir.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Sanger girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="sg-pick" ${SGX.busy || SGX.reading ? "disabled" : ""}>.ab1 dosyası seç…</button>
          <button type="button" class="btn ghost sm" id="sg-ex" ${SGX.busy || SGX.reading ? "disabled" : ""}>Sentetik örnek (referanslı)</button>
          <button type="button" class="btn ghost sm" id="sg-ex-q" ${SGX.busy || SGX.reading ? "disabled" : ""}>Sentetik örnek (yalnız kalite)</button>
          ${SGX.trace ? `<button type="button" class="btn ghost sm" id="sg-clear" ${SGX.busy ? "disabled" : ""}>İzi kaldır</button>` : ""}
        </div>
        <div class="sg-file${errField("trace")}">
          ${SGX.reading ? `<span class="muted">Dosya okunuyor…</span>`
            : SGX.trace ? `<span class="mono">${sgEsc(SGX.traceName)}</span> <span class="muted">(${sgBytes(SGX.traceBytes)})</span>
                ${SGX.traceDemo ? `<span class="badge warn">DEMO · yapay veri</span>` : `<span class="badge ok">yerel dosya, salt okunur</span>`}`
            : `<span class="muted">İz dosyası seçilmedi.</span>`}
        </div>

        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="sg-wb" ${!wbDna || SGX.busy ? "disabled" : ""}
            title="${wbDna ? "Tezgâhtaki etkin DNA belgesini referans al" : "Tezgâhta uygun DNA belgesi yok"}">Referansı tezgâhtan al</button>
          ${invOpts ? `<select class="in cd-invsel" id="sg-inv-pick" aria-label="Envanterden referans seç" ${SGX.busy ? "disabled" : ""}><option value="">Referansı envanterden al…</option>${invOpts}</select>` : ""}
          ${SGX.reference ? `<button type="button" class="btn ghost sm" id="sg-ref-clear" ${SGX.busy ? "disabled" : ""}>Referansı temizle</button>` : ""}
        </div>
        <label class="dg-f">Beklenen dizi / referans (FASTA ya da düz dizi, isteğe bağlı)
          <textarea id="sg-ref" class="in mono cl-in${errField("reference")}" rows="4" spellcheck="false"
            autocomplete="off" placeholder=">beklenen_bolge&#10;ATGGCT…">${sgEsc(SGX.reference)}</textarea></label>
        ${SGX.refName ? `<p class="muted">Referans kaynağı: ${sgEsc(SGX.refName)}</p>` : ""}

        <div class="cd-grid">
          <label class="dg-f">Okuma yönü
            <select id="sg-orient" class="in${errField("orientation")}">
              <option value="auto" ${SG.orientation === "auto" ? "selected" : ""}>Otomatik (iki yön de denenir)</option>
              <option value="forward" ${SG.orientation === "forward" ? "selected" : ""}>İleri (dosyadaki haliyle)</option>
              <option value="reverse" ${SG.orientation === "reverse" ? "selected" : ""}>Ters (ters tümleyeni al)</option>
            </select>
          </label>
          <label class="dg-f">Fark için en düşük kalite (Phred)
            <input id="sg-minqv" type="number" min="0" max="93" step="1" class="in mono${errField("min_variant_qv")}" value="${sgEsc(SG.min_variant_qv)}">
          </label>
        </div>

        <div class="cd-grid">
          <label class="dg-f">Kırpma kesme olasılığı
            <input id="sg-cut" type="number" min="0.0001" max="0.5" step="0.01" class="in mono${errField("trim_cutoff")}" value="${sgEsc(SG.trim_cutoff)}">
          </label>
          <label class="dg-f">İkincil tepe eşiği (oran)
            <input id="sg-sec" type="number" min="0.01" max="1" step="0.05" class="in mono${errField("secondary_peak_ratio")}" value="${sgEsc(SG.secondary_peak_ratio)}">
          </label>
        </div>

        <details class="pq-adv-box">
          <summary>Hizalama puanları ve kırpma sınırı</summary>
          <div class="cd-grid3">
            <label class="dg-f">En kısa pencere (nt)
              <input id="sg-minlen" type="number" min="1" max="5000" step="1" class="in mono${errField("trim_min_len")}" value="${sgEsc(SG.trim_min_len)}">
            </label>
            <label class="dg-f">Eşleşme puanı
              <input id="sg-match" type="number" min="1" max="100" step="1" class="in mono${errField("match")}" value="${sgEsc(SG.match)}">
            </label>
            <label class="dg-f">Uyumsuzluk cezası
              <input id="sg-mis" type="number" min="-100" max="-1" step="1" class="in mono${errField("mismatch")}" value="${sgEsc(SG.mismatch)}">
            </label>
          </div>
          <div class="cd-grid">
            <label class="dg-f">Boşluk açma cezası
              <input id="sg-go" type="number" min="-200" max="-1" step="1" class="in mono${errField("gap_open")}" value="${sgEsc(SG.gap_open)}">
            </label>
            <label class="dg-f">Boşluk uzatma cezası
              <input id="sg-ge" type="number" min="-200" max="-1" step="1" class="in mono${errField("gap_extend")}" value="${sgEsc(SG.gap_extend)}">
            </label>
          </div>
          <p class="muted">Varsayılanlar tek okumalık Sanger doğrulaması içindir. Boşluk açma + uzatma cezası
            uyumsuzluk cezasından ağır olmalıdır; daha ucuz boşlukta bu affine model en iyi hizalamayı garanti etmez ve koşu reddedilir.</p>
        </details>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="sg-run" ${SGX.busy || !sgReady() ? "disabled" : ""}>${SGX.busy ? "Okunuyor…" : "İzi oku ve karşılaştır"}</button>
        </div>
        ${SGX.err ? `<div class="warns err" role="alert">${sgEsc(SGX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca okuma tercihleri <code>localStorage</code>'da tutulur.
          İz dosyası, okunan dizi ve referans tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez; .ab1 dosyanız değiştirilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${SG_LIMITS.map(x => `<li>${sgEsc(x)}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${SG_REFS.map(x => `<li>${sgEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, key) => on(id, "oninput", e => {
    SG[key] = e.target.value === "" ? "" : Number(e.target.value);
    sgSave();
    sgSyncRunBtn();
  });
  on("#sg-pick", "onclick", () => {
    const i = document.createElement("input");
    i.type = "file";
    i.accept = ".ab1,.abi,.fsa";
    i.onchange = () => { const f = i.files && i.files[0]; if (f) sgReadFile(f); };
    i.click();
  });
  on("#sg-clear", "onclick", () => {
    SGX.trace = ""; SGX.traceName = ""; SGX.traceBytes = 0; SGX.traceDemo = false;
    SGX.res = null; SGX.ev = null; SGX.evErr = null; SGX.job = null; SGX.key = ""; SGX.err = null; SGX.runSeq += 1;
    renderSanger();
  });
  on("#sg-ex", "onclick", () => sgLoadExample("reference"));
  on("#sg-ex-q", "onclick", () => sgLoadExample("quality"));
  on("#sg-ref", "oninput", e => { SGX.reference = e.target.value; SGX.refName = ""; sgSyncRunBtn(); });
  on("#sg-ref-clear", "onclick", () => { SGX.reference = ""; SGX.refName = ""; renderSanger(); });
  on("#sg-wb", "onclick", () => sgPullWorkbench());
  on("#sg-inv-pick", "onchange", e => { if (e.target.value) sgPullInventory(e.target.value); });
  on("#sg-orient", "onchange", e => { SG.orientation = e.target.value; sgSave(); renderSanger(); });
  numIn("#sg-minqv", "min_variant_qv");
  numIn("#sg-cut", "trim_cutoff");
  numIn("#sg-sec", "secondary_peak_ratio");
  numIn("#sg-minlen", "trim_min_len");
  numIn("#sg-match", "match");
  numIn("#sg-mis", "mismatch");
  numIn("#sg-go", "gap_open");
  numIn("#sg-ge", "gap_extend");
  on("#sg-run", "onclick", () => sgRun());
  on("#sg-save-inv", "onclick", () => sgSaveToInventory());
  on("#sg-open-wb", "onclick", () => {
    const rd = (SGX.res || {}).read || {};
    if (!rd.sequence) return;
    openFasta(`>${String(rd.name || "sanger_okuma").replace(/\s+/g, "_")}_trimmed\n${rd.sequence}`,
              "Sanger okuması: " + (rd.name || "iz"), !!SGX.traceDemo);
    S.view = "workbench";
    save();
    render();
  });
  on("#sg-copy", "onclick", () => {
    if (!SGX.res) return;
    const text = sgSummary(SGX.res);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Rapor panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için hizalama ve farklar dosyasını indirin.");
    }
  });
  $$("[data-sgwin]").forEach(b => b.onclick = () => {
    const v = (SGX.res.variants || [])[Number(b.dataset.sgwin)];
    const i = (SGX.res.trace_windows || []).findIndex(w => w.read_position === (v || {}).read_position);
    SGX.win = i < 0 ? 0 : i;
    renderSanger();
  });
}

function sangerCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const wbDna = !!(d && d.type === "dna" && (d.seq || "").length >= SG_MIN_REFERENCE_NT);
  return [
    { l: "Sanger izi oku (.ab1): kalite, kırpma, beklenen diziyle karşılaştırma", run: () => nav("sanger") },
    { l: "Sanger — sentetik örnek izi yükle (referanslı)", run: () => { nav("sanger"); sgLoadExample("reference"); } },
    { l: "Sanger — referansı tezgâhtaki diziden al", off: wbDna ? null : "tezgâhta uygun DNA yok",
      run: () => { sgPullWorkbench(); nav("sanger"); } },
  ];
}
