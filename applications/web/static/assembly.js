/* LocalBench — offline in-silico PCR and multi-fragment assembly view ("Kurgu").

   Two engine tools share one panel because they are two steps of one job: native.pcr builds the amplicons
   and native.assembly puts them together. A result from the PCR step can be handed to the assembly step
   with one button, which is the whole reason they sit in the same view.

   Who computes what:
     - Binding sites, footprints, amplicon sequences, footprint Tm values, fragment order, junctions,
       overhangs, product length, the list of alternative assemblies and every risk flag come from the
       engine (native.pcr / native.assembly, standard library only) through the normal /api/jobs endpoint,
       so every run produces a reproducible job plus a pydna cross-checked evidence record. This module
       searches no binding site, assembles no product and computes no Tm in the browser: it formats numbers
       the engine already produced.
     - Risk wording is the engine's (Turkish, derived from a number in the result); the panel only picks a
       badge colour from the machine-readable `risks[].severity`.
     - Privacy: only method preferences (topology, footprint length, overlap, enzyme, salt) are stored in
       localStorage. Template DNA, primers, fragments and product sequences stay in memory for this visit.

   Pure helpers (asNum, asStrictNum, asFastaRecords, asValidatePcr, asValidateAssembly, asPcrSummary,
   asAssemblySummary, asRiskClass, asAmpliconsToFasta, asFragmentNames, assemblyCommands) are tested in
   node: tests/test_assembly_panel.py. */

const AS_KEY = "localbench-assembly-v1";
const AS_SETTING_KEYS = ["step", "template_circular", "min_anneal", "max_product", "method",
                         "product_topology", "min_overlap", "enzyme", "fragments_circular", "allow_flip",
                         "na_mm", "dnac1_nm", "dnac2_nm"];

const AS_MAX_TEMPLATE = 1000000;    // mirrors pcr.MAX_TEMPLATE
const AS_MIN_PRIMER = 8;            // mirrors pcr.MIN_PRIMER
const AS_MAX_PRIMER = 200;          // mirrors pcr.MAX_PRIMER
const AS_MAX_PARTS = 12;            // mirrors assembly.MAX_PARTS
const AS_MIN_FRAGMENT = 20;         // mirrors assembly.MIN_FRAGMENT
const AS_MAX_FRAGMENT = 500000;     // mirrors assembly.MAX_FRAGMENT

const AS_METHODS = {
  gibson: "Gibson / HiFi (uç homolojisi)",
  goldengate: "Golden Gate (Tip IIS çıkıntıları)",
};

const AS_TOPOLOGY = { circular: "Dairesel (plazmit)", linear: "Doğrusal" };

/* Only used to fill the enzyme list before /api/native/enzymes answers; the server list wins. */
const AS_IIS_FALLBACK = ["BbsI", "BsaI", "BsmAI", "BsmBI", "BspMI", "HgaI", "MlyI", "SapI"];

const AS_PCR_LIMITS = [
  "Bağlanma, seçilen uzunlukta <b>tam eşleşen bir 3' ayak izidir</b>. Ayak izinin içinde tek bir uyumsuz baz " +
    "olan primer o noktada bağlanıyor sayılmaz. Gerçek bir polimeraz bazı uyumsuz 3' uçları uzatır; bu " +
    "yüzden araç bir yanlış bağlanmayı kaçırabilir, ama asla olmayan bir bölgeyi uydurmaz.",
  "Reaksiyon modeli yoktur. \"Ürün\" demek, iki ayak izinin var olduğu ve birbirine baktığı demektir; bandın " +
    "temiz çıkacağı demek değildir. Polimeraz işlerliği, GC'si yüksek bölgelerde takılma, döngü sayısı, kalıp " +
    "miktarı ve ürünlerin birbiriyle yarışması modellenmez.",
  "Bağlanma sıcaklığı (Ta) tahmin edilmez. Ayak izi Tm'leri <b>Primer</b> panelindeki aynı yakın-komşu modelle " +
    "(yalnız tek değerlikli Na+) hesaplanır; önerilen aralık düşük ayak izi Tm'sinin 5 °C altıdır. Gerçek Ta " +
    "gradyan PCR'dan çıkar, formülden değil.",
  "Primer–primer sorunları burada taranmaz: saç tokası, kendine dimer ve çapraz dimer <b>Primer QC</b> " +
    "panelinin işidir. Buradan temiz çıkan bir çift onlar hakkında hiçbir şey söylemez.",
  "Dejenere primerler açılmaz: primerdeki belirsiz baz yalnız kalıptaki aynı IUPAC koduyla eşleşir " +
    "(native.restriction'ın muhafazakâr okuması), bu yüzden dejenere primer çoğunlukla bulut yerine hiç " +
    "bölge bildirmez.",
  "Amplikonlar her koşuda pydna <code>Anneal/pcr</code> ile aynı ayak izi sınırı altında çapraz kontrol " +
    "edilir; sürüm doğrulaması <code>references/golden/native/pcr_pydna.json</code>'dadır.",
];

const AS_ASM_LIMITS = [
  "Gibson/HiFi örtüşmesi <b>baz baz tam eşleşmelidir</b>. Gerçek reaksiyon uzun bir kolda tek uyumsuzluğu " +
    "tolere edebilir, bu yüzden araç tezgâhta çalışacak bir birleşme noktasını reddedebilir; asla uydurmaz.",
  "İki yöntemde de reaksiyon modeli yoktur: verim, molar oran, inkübasyon, parça sayısı cezası ve " +
    "transformasyon verimi hesaplanmaz. \"Mümkün\" demek, dizilerin birbirine oturduğu demektir.",
  "Golden Gate çıkıntı güvenilirliği yalnız <b>yapısal</b> olarak denetlenir: aynı, palindromik ve tek bazla " +
    "ayrılan çıkıntılar işaretlenir. Yayımlanmış T4 ligaz fidelity matrisleri (Potapov ve ark. 2018) bu " +
    "pakette <b>yoktur</b> ve kullanılmaz; bu kontrolleri geçen bir çıkıntı seti tezgâhta yine de kötü " +
    "olabilir.",
  "Örtüşmelerin ve çıkıntıların ikincil yapısı modellenmez; metilasyonun (Dam/Dcm) bir Tip IIS bölgesini " +
    "kapatması da modellenmez: gerçek konakta kapalı olan bölge burada yine kesilir.",
  "Bütün parçalar tek bir topoloji ayarını paylaşır ve iş başına en çok " + AS_MAX_PARTS + " parça planlanır. " +
    "Kısmi kesimler ve karışık doğrusal/dairesel setler planlanmaz; <b>kaç ayrı kurgunun mümkün olduğu " +
    "gizlenmez</b>, liste 20 adette kesilir.",
  "Ürünler her koşuda pydna <code>gibson_assembly</code> / <code>golden_gate_assembly</code> ile çapraz " +
    "kontrol edilir; Tip IIS kesim konumları native.restriction'dan gelir (Biopython ile doğrulanmış).",
];

const AS_REFS = [
  "Saiki, R. K. et al. (1988). Primer-directed enzymatic amplification of DNA with a thermostable DNA polymerase. Science, 239(4839), 487–491. doi:10.1126/science.2448875",
  "Gibson, D. G. et al. (2009). Enzymatic assembly of DNA molecules up to several hundred kilobases. Nature Methods, 6(5), 343–345. doi:10.1038/nmeth.1318",
  "Engler, C., Kandzia, R. & Marillonnet, S. (2008). A one pot, one step, precision cloning method with high throughput capability. PLoS ONE, 3(11), e3647. doi:10.1371/journal.pone.0003647",
  "Weber, E. et al. (2011). A modular cloning system for standardized assembly of multigene constructs. PLoS ONE, 6(2), e16765. doi:10.1371/journal.pone.0016765",
  "Potapov, V. et al. (2018). Comprehensive profiling of four base overhang ligation fidelity by T4 DNA ligase. ACS Synthetic Biology, 7(11), 2665–2674. doi:10.1021/acssynbio.8b00333 (fidelity sorusu için kaynak gösterilir; matrisler pakete dahil DEĞİLDİR)",
  "Allawi, H. T. & SantaLucia, J. Jr. (1997). Thermodynamics and NMR of internal G·T mismatches in DNA. Biochemistry, 36(34), 10581–10594. doi:10.1021/bi962590c",
  "Pereira, F. et al. (2025). pydna: a free, open-source Python package for planning and simulating bioinformatics-aided molecular cloning. (çalışma anı ve test oracle'ı; kod içermez)",
];

const AS = Object.assign({
  step: "pcr",
  template: "",
  primers: "",
  template_circular: false,
  min_anneal: 15,
  max_product: 20000,
  fragments: "",
  method: "gibson",
  product_topology: "circular",
  min_overlap: 15,
  enzyme: "BsaI",
  fragments_circular: false,
  allow_flip: true,
  na_mm: 50,
  dnac1_nm: 25,
  dnac2_nm: 25,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(AS_KEY)) || {};
    const safe = {};
    for (const k of AS_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const ASX = {
  busy: false,
  saving: false,
  runSeq: 0,
  err: null,
  pcrRes: null,
  pcrJob: null,
  pcrKey: "",
  asmRes: null,
  asmJob: null,
  asmKey: "",
  ex: null,
  enzymes: null,
  fetchingEnz: false,
  invList: null,
  fetchingInv: false,
};

function asEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function asSave() {
  try {
    const out = {};
    for (const k of AS_SETTING_KEYS) out[k] = AS[k];
    localStorage.setItem(AS_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: the panel still works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function asNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function asStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

/* Split pasted text into FASTA records. When no '>' appears at all, each non-empty line becomes one
   record, which is how a bare primer pair is usually pasted.

   `name` keeps the whole header line, because that is what the engine uses as the record's name and the
   panel must hand back exactly what the user typed; `label` is its first word, for compact display and for
   messages that have to fit on one line. */
function asFastaRecords(text, fallbackName) {
  const t = String(text == null ? "" : text).replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
  if (!t) return [];
  const out = [];
  if (t.startsWith(">")) {
    let cur = null;
    for (const raw of t.split("\n")) {
      if (raw.startsWith(">")) {
        cur = { name: raw.slice(1).trim(), seq: "" };
        out.push(cur);
      } else if (cur) {
        cur.seq += raw.replace(/\s+/g, "").toUpperCase();
      }
    }
  } else {
    let i = 0;
    for (const raw of t.split("\n")) {
      const seq = raw.replace(/\s+/g, "").toUpperCase();
      if (seq) out.push({ name: `${fallbackName || "dizi"}${++i}`, seq });
    }
  }
  out.forEach((r, i) => {
    if (!r.name) r.name = `${fallbackName || "dizi"}${i + 1}`;
    r.label = r.name.split(/\s+/)[0];
    // the engine's alphabet (localbench.native.restriction.ALPHABET): IUPAC codes plus U
    const bad = r.seq.match(/[^ABCDGHKMNRSTUVWY]/g);
    r.bad = bad ? Array.from(new Set(bad)).sort().join("") : "";
    r.len = r.seq.length;
  });
  return out;
}

function asToFasta(records) {
  return (records || []).map(r => `>${r.name}\n${r.seq}\n`).join("");
}

function asValidatePcr(state) {
  const s = state || AS;
  const tpl = asFastaRecords(s.template, "kalip");
  if (!tpl.length) return { ok: false, field: "template", message: "Kalıp DNA dizisi gerekli." };
  const t = tpl[0];
  if (t.bad) return { ok: false, field: "template", message: `Kalıpta geçersiz baz: ${t.bad}` };
  if (!t.len) return { ok: false, field: "template", message: "Kalıp dizisi boş." };
  if (t.len > AS_MAX_TEMPLATE) {
    return { ok: false, field: "template", message: `Kalıp sınırı ${AS_MAX_TEMPLATE} bp; ${t.len} bp verildi.` };
  }

  const pr = asFastaRecords(s.primers, "primer");
  if (!pr.length) return { ok: false, field: "primers", message: "İki primer gerekli (önce ileri, sonra geri)." };
  if (pr.length !== 2) {
    return { ok: false, field: "primers", message: `Tam iki primer gerekli (önce ileri, sonra geri); ${pr.length} kayıt verildi.` };
  }
  for (const p of pr) {
    if (p.bad) return { ok: false, field: "primers", message: `${p.label} primerinde geçersiz baz: ${p.bad}` };
    if (p.len < AS_MIN_PRIMER) {
      return { ok: false, field: "primers", message: `${p.label} ${p.len} nt; en az ${AS_MIN_PRIMER} nt gerekli.` };
    }
    if (p.len > AS_MAX_PRIMER) {
      return { ok: false, field: "primers", message: `${p.label} ${p.len} nt; en çok ${AS_MAX_PRIMER} nt kabul edilir.` };
    }
  }

  const num = (key, lo, hi, label, integer) => {
    const v = asStrictNum(s[key]);
    if (!Number.isFinite(v) || v < lo || v > hi || (integer && !Number.isInteger(v))) {
      return { field: key, message: `${label} ${asNum(lo)} ile ${asNum(hi)} arasında${integer ? " tam sayı" : ""} olmalı.` };
    }
    return null;
  };
  const checks = [
    num("min_anneal", 8, 60, "En kısa 3' ayak izi (nt)", true),
    num("max_product", 50, AS_MAX_TEMPLATE, "En uzun amplikon (bp)", true),
    num("na_mm", 1, 1000, "Na+ derişimi (mM)", false),
    num("dnac1_nm", 0.01, 1000000, "Primer derişimi (nM)", false),
    num("dnac2_nm", 0, 1000000, "Kalıp derişimi (nM)", false),
  ];
  for (const c of checks) if (c) return { ok: false, field: c.field, message: c.message };

  const d1 = asStrictNum(s.dnac1_nm);
  const d2 = asStrictNum(s.dnac2_nm);
  // Mirrors primer.parse_conditions: the strand concentration (dnac1 - dnac2/2) must stay positive.
  if (d1 - d2 / 2 <= 0) {
    return { ok: false, field: "dnac2_nm", message: "Primer derişimi, kalıp derişiminin yarısından büyük olmalı." };
  }
  const anneal = asStrictNum(s.min_anneal);
  const shortest = Math.min.apply(null, pr.map(p => p.len));
  if (anneal > shortest) {
    return { ok: false, field: "min_anneal", message: `En kısa ayak izi (${asNum(anneal)} nt) en kısa primerden (${shortest} nt) uzun.` };
  }
  if (anneal > t.len) {
    return { ok: false, field: "min_anneal", message: `En kısa ayak izi (${asNum(anneal)} nt) kalıptan (${t.len} bp) uzun.` };
  }

  return {
    ok: true,
    inputs: { template: asToFasta([t]), primers: asToFasta(pr) },
    template: t,
    primerRecords: pr,
    params: {
      template_circular: !!s.template_circular,
      min_anneal: anneal,
      max_product: asStrictNum(s.max_product),
      na_mm: asStrictNum(s.na_mm),
      dnac1_nm: d1,
      dnac2_nm: d2,
    },
  };
}

function asValidateAssembly(state) {
  const s = state || AS;
  const text = String(s.fragments == null ? "" : s.fragments).replace(/\r\n/g, "\n").trim();
  if (!text) return { ok: false, field: "fragments", message: "Parça dizileri gerekli (FASTA)." };
  if (!text.startsWith(">")) {
    return { ok: false, field: "fragments", message: "Parçalar FASTA olarak verilmeli (her parça için '>' ile başlayan bir ad satırı), böylece hangi parçanın nereye oturduğu raporlanabilir." };
  }
  const recs = asFastaRecords(s.fragments, "parca");
  if (recs.length < 2) {
    return { ok: false, field: "fragments", message: "Bir kurgu için en az iki parça gerekli; bir kayıt verildi." };
  }
  if (recs.length > AS_MAX_PARTS) {
    return { ok: false, field: "fragments", message: `${recs.length} parça verildi; en çok ${AS_MAX_PARTS} parça planlanır.` };
  }
  for (const r of recs) {
    if (r.bad) return { ok: false, field: "fragments", message: `${r.label} parçasında geçersiz baz: ${r.bad}` };
    if (r.len < AS_MIN_FRAGMENT) {
      return { ok: false, field: "fragments", message: `${r.label} ${r.len} bp; kurgu planlamak için en az ${AS_MIN_FRAGMENT} bp gerekli.` };
    }
    if (r.len > AS_MAX_FRAGMENT) {
      return { ok: false, field: "fragments", message: `${r.label} ${r.len} bp; sınır ${AS_MAX_FRAGMENT} bp.` };
    }
  }

  const method = AS_METHODS[s.method] ? s.method : null;
  if (!method) return { ok: false, field: "method", message: "Yöntem seçilmeli." };
  const topology = AS_TOPOLOGY[s.product_topology] ? s.product_topology : null;
  if (!topology) return { ok: false, field: "product_topology", message: "Ürün topolojisi seçilmeli." };

  const na = asStrictNum(s.na_mm);
  if (!Number.isFinite(na) || na < 1 || na > 1000) {
    return { ok: false, field: "na_mm", message: "Na+ derişimi (mM) 1 ile 1000 arasında olmalı." };
  }
  const params = {
    method, product_topology: topology,
    fragments_circular: !!s.fragments_circular,
    allow_flip: !!s.allow_flip,
    na_mm: na,
  };
  if (method === "gibson") {
    const ov = asStrictNum(s.min_overlap);
    if (!Number.isFinite(ov) || !Number.isInteger(ov) || ov < 8 || ov > 200) {
      return { ok: false, field: "min_overlap", message: "En kısa homoloji kolu 8 ile 200 arasında tam sayı olmalı." };
    }
    params.min_overlap = ov;
  } else {
    const enz = String(s.enzyme || "").trim();
    if (!enz) return { ok: false, field: "enzyme", message: "Tip IIS enzimi seçilmeli." };
    params.enzyme = enz;
  }

  return { ok: true, inputs: { fragments: asToFasta(recs) }, fragmentRecords: recs, params };
}

function asPcrReady(state) { return asValidatePcr(state || AS).ok; }
function asAsmReady(state) { return asValidateAssembly(state || AS).ok; }

function asPcrSummary(res) {
  if (!res || !Array.isArray(res.products)) return "";
  const t = res.template || {};
  const parts = [`${t.name || "kalip"} (${t.length} bp, ${t.circular ? "dairesel" : "doğrusal"}): ` +
                 `${res.n_sites} bağlanma bölgesi, ${res.n_products} amplikon`];
  for (const p of res.products) {
    parts.push(`${p.id}: ${p.length} bp (${p.forward_3prime}→${p.reverse_3prime}), ` +
               `ayak izi Tm ${asNum(p.tm_forward_footprint, 1)}/${asNum(p.tm_reverse_footprint, 1)} °C`);
  }
  parts.push(res.clean ? "tek ve amaçlanan ürün" : `${res.n_advisories} uyarı`);
  return parts.join(" · ");
}

function asAssemblySummary(res) {
  if (!res || !Array.isArray(res.assemblies)) return "";
  const p = res.product;
  const parts = [`${AS_METHODS[res.method] || res.method}: ${res.n_fragments} parça, ${res.n_assemblies} mümkün kurgu`];
  if (p) {
    parts.push(`ürün ${p.length} bp ${p.topology === "circular" ? "dairesel" : "doğrusal"}`);
    parts.push("sıra " + (p.order || []).map(o => `${o.name}(${o.orientation})`).join(" → "));
    for (const j of p.junctions || []) {
      const what = j.overlap_seq ? `${j.overlap} bp ${j.overlap_seq}` : (j.overhang_seq || "");
      parts.push(`${j.upstream}→${j.downstream}: ${what}`);
    }
  }
  parts.push(res.clean ? "risk işaretlenmedi" : `${(res.risks || []).length} risk`);
  return parts.join(" · ");
}

/* The engine owns the risk wording; the panel only maps severity to a badge class. */
function asRiskClass(severity) {
  const t = String(severity == null ? "" : severity).toLowerCase();
  if (t === "high") return "bad";
  if (t === "medium") return "warn";
  return "info";
}

/* Junctions name fragments by engine id (F1, F2…); map them back to the user's own FASTA names, keeping
   the id visible because the digest and part tables speak in ids. */
function asFragmentNames(res) {
  const map = {};
  for (const f of (res && res.fragments) || []) map[f.id] = f.name;
  return map;
}

/* Amplicons as a FASTA the assembly step can read: product id keeps the names unique. */
function asAmpliconsToFasta(res) {
  if (!res || !Array.isArray(res.products)) return "";
  return res.products
    .filter(p => p.sequence)
    .map(p => `>${p.id}_${p.length}bp\n${p.sequence}\n`)
    .join("");
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function asLoadEnzymes() {
  if (ASX.enzymes !== null || ASX.fetchingEnz) return;
  ASX.fetchingEnz = true;
  try {
    const r = await api("/api/native/enzymes");
    const items = (r && Array.isArray(r.enzymes) ? r.enzymes : []).filter(e => e.type === "IIS");
    ASX.enzymes = items.length ? items : AS_IIS_FALLBACK.map(n => ({ name: n, site: "" }));
  } catch (e) {
    ASX.enzymes = AS_IIS_FALLBACK.map(n => ({ name: n, site: "" }));
  } finally {
    ASX.fetchingEnz = false;
    if (S.view === "assembly") renderAssembly();
  }
}

async function asLoadInventory() {
  if (ASX.invList !== null || ASX.fetchingInv) return;
  ASX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    ASX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => (x.kind === "dna" || x.kind === "plasmid") && Number(x.length) >= AS_MIN_FRAGMENT);
  } catch (e) {
    ASX.invList = [];
  } finally {
    ASX.fetchingInv = false;
    if (S.view === "assembly") renderAssembly();
  }
}

async function asLoadExample(which) {
  if (ASX.busy) return;
  ASX.busy = true;
  if (S.view === "assembly") renderAssembly();
  try {
    ASX.ex = ASX.ex || await api("/api/native/examples");
    if (which === "pcr" || which === "tailed") {
      const ex = (ASX.ex["native.pcr"] || {})[which === "tailed" ? "tailed" : "plain"];
      if (!ex) throw new Error("sentetik örnek bulunamadı");
      AS.step = "pcr";
      AS.template = ex.inputs.template;
      AS.primers = ex.inputs.primers;
      if (ex.params) for (const k of AS_SETTING_KEYS) if (k in ex.params) AS[k] = ex.params[k];
      ASX.pcrRes = null; ASX.pcrEv = null; ASX.pcrEvErr = null; ASX.pcrJob = null; ASX.pcrKey = "";
    } else {
      const ex = (ASX.ex["native.assembly"] || {})[which === "goldengate" ? "goldengate" : "gibson"];
      if (!ex) throw new Error("sentetik örnek bulunamadı");
      AS.step = "assembly";
      AS.fragments = ex.inputs.fragments;
      if (ex.params) for (const k of AS_SETTING_KEYS) if (k in ex.params) AS[k] = ex.params[k];
      ASX.asmRes = null; ASX.asmEv = null; ASX.asmEvErr = null; ASX.asmJob = null; ASX.asmKey = "";
    }
    ASX.runSeq += 1;
    ASX.err = null;
    asSave();
  } catch (e) {
    ASX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    ASX.busy = false;
    if (S.view === "assembly") renderAssembly();
  }
}

function asLoadTemplate(fasta) {
  AS.template = String(fasta == null ? "" : fasta);
  AS.step = "pcr";
  ASX.runSeq += 1;
  ASX.err = null;
  ASX.pcrRes = null; ASX.pcrEv = null; ASX.pcrEvErr = null;
  ASX.pcrJob = null;
  ASX.pcrKey = "";
}

function asAppendFragment(fasta) {
  AS.fragments = (AS.fragments ? AS.fragments.replace(/\s*$/, "\n") : "") + String(fasta == null ? "" : fasta);
  AS.step = "assembly";
  ASX.runSeq += 1;
  ASX.err = null;
  ASX.asmRes = null; ASX.asmEv = null; ASX.asmEvErr = null;
  ASX.asmJob = null;
  ASX.asmKey = "";
}

function asPullWorkbench() {
  if (ASX.busy) { toast("Koşu sürerken yeni dizi yüklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  if (d.type !== "dna") { toast("Tezgâhtaki etkin belge DNA değil."); return; }
  const n = (d.seq || "").length;
  if (AS.step === "pcr") {
    if (!n || n > AS_MAX_TEMPLATE) { toast(`Tezgâhtaki dizi ${n} bp; kalıp sınırı ${AS_MAX_TEMPLATE} bp.`); return; }
    asLoadTemplate(`>${d.name || "tezgah_kalip"}\n${d.seq}\n`);
    if (d.circular) AS.template_circular = true;
  } else {
    if (n < AS_MIN_FRAGMENT || n > AS_MAX_FRAGMENT) {
      toast(`Tezgâhtaki dizi ${n} bp; parça ${AS_MIN_FRAGMENT}–${AS_MAX_FRAGMENT} bp olmalı.`);
      return;
    }
    // appended, because an assembly needs at least two fragments and they usually arrive one at a time
    asAppendFragment(`>${d.name || "tezgah_parca"}\n${d.seq}\n`);
  }
  asSave();
  toast(`${d.name} tezgâhtan alındı.`);
  if (S.view === "assembly") renderAssembly();
}

async function asPullInventory(id) {
  if (!id || ASX.busy) return;
  ASX.busy = true;
  if (S.view === "assembly") renderAssembly();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    const fasta = rec.fasta || `>${rec.name}\n${rec.sequence}\n`;
    if (AS.step === "pcr") {
      asLoadTemplate(fasta);
      if (rec.circular) AS.template_circular = true;
    } else {
      asAppendFragment(fasta);
      if (rec.circular) AS.fragments_circular = true;
    }
    asSave();
    toast(`${rec.name} envanterden yüklendi.`);
  } catch (e) {
    ASX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    ASX.busy = false;
    if (S.view === "assembly") renderAssembly();
  }
}

/* The point of one shared panel: the amplicons become the assembly's fragments without a round trip. */
function asSendAmpliconsToAssembly() {
  const fasta = asAmpliconsToFasta(ASX.pcrRes);
  if (!fasta) { toast("Önce amplikon üretin."); return; }
  const n = (ASX.pcrRes.products || []).filter(p => p.sequence).length;
  asAppendFragment(fasta);
  AS.fragments_circular = false;      // an amplicon is always linear, whatever the template was
  asSave();
  toast(`${n} amplikon kurgu adımına eklendi.`);
  if (S.view === "assembly") renderAssembly();
}

function asSendPrimersToQc() {
  const pr = asFastaRecords(AS.primers, "primer");
  if (pr.length !== 2) { toast("Önce iki primer girin."); return; }
  if (typeof pqLoadSequence !== "function") { toast("Primer QC paneli yüklü değil."); return; }
  pqLoadSequence(asToFasta(pr));
  toast("Primer çifti ikincil yapı taramasına gönderildi.");
  if (typeof nav === "function") nav("primerqc");
}

function asCurrentKey(which) {
  if (which === "pcr") {
    const v = asValidatePcr(AS);
    return v.ok ? (v.inputs.template + "\u0000" + v.inputs.primers + "\u0000" + JSON.stringify(v.params)) : "";
  }
  const v = asValidateAssembly(AS);
  return v.ok ? (v.inputs.fragments + "\u0000" + JSON.stringify(v.params)) : "";
}

async function asRun(which) {
  if (ASX.busy) return;
  const isPcr = which === "pcr";
  const v = isPcr ? asValidatePcr(AS) : asValidateAssembly(AS);
  if (!v.ok) {
    ASX.err = { message: v.message, field: v.field };
    if (S.view === "assembly") renderAssembly();
    return;
  }
  const seq = ++ASX.runSeq;
  ASX.busy = true;
  ASX.err = null;
  if (S.view === "assembly") renderAssembly();
  const body = { tool: isPcr ? "native.pcr" : "native.assembly", mode: S.mode, params: v.params, inputs: v.inputs };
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
      if (seq !== ASX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== ASX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    if (isPcr) {
      ASX.pcrRes = j.results;
      ASX.pcrEv = j.evidence || null;
      ASX.pcrEvErr = j.evidence_error || null;
      ASX.pcrJob = j.id;
      ASX.pcrKey = v.inputs.template + "\u0000" + v.inputs.primers + "\u0000" + JSON.stringify(v.params);
    } else {
      ASX.asmRes = j.results;
      ASX.asmEv = j.evidence || null;
      ASX.asmEvErr = j.evidence_error || null;
      ASX.asmJob = j.id;
      ASX.asmKey = v.inputs.fragments + "\u0000" + JSON.stringify(v.params);
    }
    ASX.err = null;
  } catch (e) {
    if (seq !== ASX.runSeq) return;
    if (isPcr) { ASX.pcrRes = null; ASX.pcrEv = null; ASX.pcrEvErr = null; ASX.pcrJob = null; ASX.pcrKey = ""; }
    else { ASX.asmRes = null; ASX.asmEv = null; ASX.asmEvErr = null; ASX.asmJob = null; ASX.asmKey = ""; }
    ASX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === ASX.runSeq) {
      ASX.busy = false;
      if (S.view === "assembly") renderAssembly();
    }
  }
}

async function asSaveToInventory() {
  if (ASX.saving) return;
  const isPcr = AS.step === "pcr";
  const res = isPcr ? ASX.pcrRes : ASX.asmRes;
  if (!res) return;
  ASX.saving = true;
  const btn = $("#as-save-inv");
  if (btn) btn.disabled = true;
  try {
    let n = 0;
    if (isPcr) {
      for (const p of (res.products || [])) {
        if (!p.sequence) continue;
        await api("/api/inventory", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: `${(res.template || {}).name || "kalip"}_${p.id}_${p.length}bp`,
            kind: "dna",
            circular: false,
            tags: ["pcr", "amplikon", res.clean ? "temiz" : "uyarili"].join(","),
            notes: `In-silico PCR (${(res.template || {}).name}): ${p.length} bp, ` +
              `${p.forward_primer}×${p.reverse_primer}, 3' uçlar ${p.forward_3prime}/${p.reverse_3prime}, ` +
              `ayak izi Tm ${asNum(p.tm_forward_footprint, 1)}/${asNum(p.tm_reverse_footprint, 1)} °C, ` +
              `iş ${ASX.pcrJob || "-"}`,
            sequence: p.sequence,
            source: "native.pcr",
          }),
        });
        n += 1;
      }
    } else {
      const asms = res.assemblies || [];
      for (let i = 0; i < asms.length; i++) {
        const a = asms[i];
        if (!a.sequence) continue;
        await api("/api/inventory", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: `kurgu_A${i + 1}_${a.length}bp`,
            kind: a.topology === "circular" ? "plasmid" : "dna",
            circular: a.topology === "circular",
            tags: [res.method, a.topology === "circular" ? "dairesel" : "dogrusal",
                   res.clean ? "temiz" : "riskli"].join(","),
            notes: `${AS_METHODS[res.method] || res.method}: ${a.length} bp, sıra ` +
              (a.order || []).map(o => `${o.name}(${o.orientation})`).join("→") +
              `, ${(a.junctions || []).length} birleşme noktası, ${res.n_assemblies} mümkün kurgu, ` +
              `iş ${ASX.asmJob || "-"}`,
            sequence: a.sequence,
            source: "native.assembly",
          }),
        });
        n += 1;
      }
    }
    ASX.invList = null;
    if (typeof INVX === "object" && INVX) INVX.data = null;
    toast(n ? `${n} kayıt envantere kaydedildi (var/state.db).` : "Kaydedilecek dizi yok.");
    if (S.view === "assembly") asLoadInventory();
  } catch (e) {
    toast("Envantere kaydedilemedi: " + (e.message || e));
  } finally {
    ASX.saving = false;
    const b2 = $("#as-save-inv");
    if (b2) b2.disabled = false;
  }
}

/* ---------------------------------------------------------------- view fragments */
function asSyncRunBtn() {
  const b = $("#as-run");
  if (b) b.disabled = ASX.busy || !(AS.step === "pcr" ? asPcrReady() : asAsmReady());
}

function asSiteRows(res) {
  return (res.sites || []).map(s => `<tr>
    <td class="mono">${asEsc(s.id)}</td>
    <td>${asEsc(s.primer_name)}</td>
    <td class="mono">${asEsc(s.strand)}</td>
    <td class="mono">${asEsc(s.three_prime)}</td>
    <td class="mono">${asEsc(s.footprint)}</td>
    <td class="mono">${asEsc(s.tail)}</td>
    <td class="mono muted">${asEsc(s.footprint_seq)}</td>
    <td class="muted">${s.wraps ? "başlangıç noktasını aşıyor" : "—"}</td>
  </tr>`).join("");
}

function asProductCard(p, intended) {
  return `<div class="as-pcard${p.id === intended ? " as-intended" : ""}">
    <div class="as-phead">
      <h4>${asEsc(p.id)} — ${asEsc(p.length)} bp${p.id === intended ? ' <span class="badge ok">amaçlanan ürün</span>' : ""}</h4>
      <span class="muted mono">${asEsc(p.forward_primer)} × ${asEsc(p.reverse_primer)}</span>
    </div>
    <div class="as-kpis">
      <div><span class="muted">İleri 3' ucu</span><strong class="mono">${asEsc(p.forward_3prime)}</strong></div>
      <div><span class="muted">Geri 3' ucu</span><strong class="mono">${asEsc(p.reverse_3prime)}</strong></div>
      <div><span class="muted">Ayak izleri</span><strong class="mono">${asEsc(p.forward_footprint)}/${asEsc(p.reverse_footprint)} nt</strong></div>
      <div><span class="muted">Kuyruklar</span><strong class="mono">${asEsc(p.forward_tail)}/${asEsc(p.reverse_tail)} nt</strong></div>
      <div><span class="muted">Ayak izi Tm</span><strong>${asNum(p.tm_forward_footprint, 1)} / ${asNum(p.tm_reverse_footprint, 1)} °C</strong></div>
      <div><span class="muted">GC</span><strong>%${asNum(p.gc_percent, 1)}</strong></div>
      <div><span class="muted">Önerilen Ta aralığı</span><strong>${asNum(p.suggested_annealing_from_c, 1)}–${asNum(p.suggested_annealing_to_c, 1)} °C</strong></div>
      <div><span class="muted">Kalıp üzerindeki aralık</span><strong class="mono">${asEsc(p.template_span)} bp</strong></div>
    </div>
    ${p.wraps_origin ? `<p class="muted">Bu ürün dairesel kalıbın başlangıç noktasının üzerinden geçiyor; doğrusal bir dizide çıkmaz.</p>` : ""}
    ${p.sequence_omitted ? `<p class="muted">Ürün dizisi sonuç dosyasına yazılamayacak kadar uzun; uzunluk ve bölgeler bildirildi.</p>` : ""}
  </div>`;
}

function asJunctionHead(method) {
  return method === "gibson"
    ? `<tr><th>#</th><th>Yukarı</th><th>Aşağı</th><th>Homoloji kolu</th><th>Uzunluk</th><th>GC</th><th>Tm (°C)</th><th>Üründe</th></tr>`
    : `<tr><th>#</th><th>Yukarı</th><th>Aşağı</th><th>Çıkıntı</th><th>Uç</th><th>Enzim</th><th>Uyum</th><th>Yeniden oluşan bölge</th></tr>`;
}

function asJunctionRows(res) {
  const p = res.product;
  if (!p) return "";
  const names = asFragmentNames(res);
  const side = (id, orient, part) => {
    const head = names[id] ? asEsc(names[id]) : asEsc(id);
    const sub = [names[id] ? asEsc(id) : "", orient ? asEsc(orient) : "", part ? asEsc(part) : ""]
      .filter(Boolean).join(" ");
    return sub ? `${head} <span class="muted mono">${sub}</span>` : head;
  };
  const gibson = res.method === "gibson";
  return (p.junctions || []).map((j, k) => `<tr>
    <td class="mono">${asEsc(k + 1)}</td>
    <td>${side(j.upstream, j.upstream_orientation, j.upstream_part)}</td>
    <td>${side(j.downstream, j.downstream_orientation, j.downstream_part)}</td>
    <td class="mono">${asEsc(gibson ? (j.overlap_seq || "") : (j.overhang_seq || ""))}</td>
    ${gibson
      ? `<td class="mono">${asEsc(j.overlap)} bp</td>
         <td class="mono">${j.gc_percent != null ? "%" + asNum(j.gc_percent, 1) : "—"}</td>
         <td class="mono">${j.tm_c != null ? asNum(j.tm_c, 1) : "—"}</td>
         <td class="mono">${j.copies_in_product != null ? asEsc(j.copies_in_product) + "×" : "—"}</td>`
      : `<td class="mono">${asEsc(j.overhang)} nt ${asEsc(j.end || "")}</td>
         <td class="mono">${asEsc(j.upstream_enzyme || "")}</td>
         <td><span class="badge ${j.ok ? "ok" : "warn"}">${j.ok ? "uyumlu" : asEsc(j.reason || "uyumsuz")}</span></td>
         <td class="mono">${(j.regenerates || []).length ? asEsc(j.regenerates.join(", ")) : "—"}</td>`}
  </tr>`).join("");
}

/* advise() writes one sentence per risk first, in risk order, then sentences that have no risk record
   (why nothing assembled, list truncated). Only the first group carries a severity colour. */
function asAdvisoryItems(res) {
  const adv = (res && res.advisories) || [];
  const risks = (res && res.risks) || [];
  return adv.map((text, i) =>
    `<li class="as-risk-${i < risks.length ? asRiskClass(risks[i].severity) : "info"}">${asEsc(text)}</li>`
  ).join("");
}

/* ---------------------------------------------------------------- view */
function renderAssembly() {
  const el = $("#assembly");
  if (!el) return;
  if (ASX.enzymes === null) asLoadEnzymes();
  if (ASX.invList === null) asLoadInventory();

  const errField = f => (ASX.err && ASX.err.field === f) ? " err" : "";
  const isPcr = AS.step === "pcr";
  const res = isPcr ? ASX.pcrRes : ASX.asmRes;
  const job = isPcr ? ASX.pcrJob : ASX.asmJob;
  const ev = isPcr ? ASX.pcrEv : ASX.asmEv;
  const evErr = isPcr ? ASX.pcrEvErr : ASX.asmEvErr;
  const key = isPcr ? ASX.pcrKey : ASX.asmKey;
  const stale = !!(res && key && key !== asCurrentKey(AS.step));
  const jobUrl = encodeURIComponent(job || "");
  const d = typeof doc === "function" ? doc() : null;
  const wbLen = d && d.type === "dna" ? (d.seq || "").length : 0;
  const wbOk = isPcr ? (wbLen > 0 && wbLen <= AS_MAX_TEMPLATE)
                     : (wbLen >= AS_MIN_FRAGMENT && wbLen <= AS_MAX_FRAGMENT);

  let body = "";
  if (res && isPcr) {
    const t = res.template || {};
    body = `
      ${stale ? `<div class="warns" role="status">Girdiler ya da parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      <div class="as-head">
        <div>
          <h3>${asEsc(t.name || "kalıp")} — ${asEsc(t.length)} bp ${t.circular ? "dairesel" : "doğrusal"}</h3>
          <p class="muted">${asEsc(res.n_sites)} bağlanma bölgesi · ${asEsc(res.n_products)} amplikon · tasarlanan yönde ${asEsc(res.n_designed_products)} ürün</p>
        </div>
        <div class="as-badges">
          <span class="badge ${res.clean ? "ok" : "warn"}">${res.clean ? "✓ Tek ve amaçlanan ürün" : `${asEsc(res.n_advisories)} uyarı`}</span>
        </div>
      </div>
      ${verifStrip(job, ev, evErr)}


      ${(res.products || []).map(p => asProductCard(p, res.intended)).join("")
        || `<p class="muted">Bu çift bu kalıpta ürün vermiyor.</p>`}

      ${(res.advisories || []).length ? `<ul class="as-adv">${res.advisories.map(a => `<li class="as-risk-info">${asEsc(a)}</li>`).join("")}</ul>` : ""}

      <details class="as-sec"><summary>Bağlanma bölgeleri (${asEsc(res.n_sites)})</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Bölge</th><th>Primer</th><th>İplik</th><th>3' ucu</th><th>Ayak izi</th><th>Kuyruk</th><th>Eşleşen dizi</th><th>Not</th></tr></thead>
          <tbody>${asSiteRows(res)}</tbody>
        </table></div>
        <p class="muted">Koordinatlar üst iplik ve 1 tabanlıdır. Ayak izi, primerin kalıba tam oturan 3' sonekidir; kuyruk kalıba oturmaz ve ürünün içine kopyalanır.</p>
      </details>

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="as-to-asm">Amplikonları kurgu adımına gönder</button>
        <button type="button" class="btn ghost sm" id="as-save-inv" ${ASX.saving ? "disabled" : ""}>Amplikonları envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="as-to-qc">Primerleri ikincil yapı taramasına gönder</button>
        <button type="button" class="btn ghost sm" id="as-copy">Özeti kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/file/products.fasta" download>Amplikonlar (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/export/csv" download>Ürün tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${asEsc(job)}</span>
      </div>`;
  } else if (res) {
    const p = res.product;
    body = `
      ${stale ? `<div class="warns" role="status">Girdiler ya da parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      <div class="as-head">
        <div>
          <h3>${asEsc(AS_METHODS[res.method] || res.method)}${p ? ` — ${asEsc(p.length)} bp ${p.topology === "circular" ? "dairesel" : "doğrusal"}` : ""}</h3>
          <p class="muted">${asEsc(res.n_fragments)} parça · ${asEsc(res.n_assemblies)} mümkün kurgu${res.truncated ? " (liste kesildi)" : ""}${res.method === "goldengate" && p ? ` · üründe kalan enzim bölgesi ${asEsc(p.remaining_sites)}` : ""}</p>
        </div>
        <div class="as-badges">
          <span class="badge ${res.unique ? "ok" : "warn"}">${res.unique ? "✓ Tek kurgu" : `${asEsc(res.n_assemblies)} kurgu`}</span>
          <span class="badge ${res.clean ? "ok" : "warn"}">${res.clean ? "✓ Risk işaretlenmedi" : `${asEsc((res.risks || []).length)} risk`}</span>
        </div>
      </div>
      ${verifStrip(job, ev, evErr)}


      ${p ? `<div class="as-order">${(p.order || []).map(o =>
        `<span class="as-part">${asEsc(o.name)} <span class="muted mono">${asEsc(o.orientation)} ${asEsc(o.length)} bp</span></span>`
      ).join('<span class="as-arrow">→</span>')}${p.topology === "circular" ? '<span class="as-arrow" title="Dairesel ürün: son parça ilkine bağlanır">↺</span>' : ""}</div>` : ""}

      ${p ? `<div class="pr-wl-tblwrap"><table class="lc-tbl">
        <thead>${asJunctionHead(res.method)}</thead>
        <tbody>${asJunctionRows(res)}</tbody>
      </table></div>` : `<p class="muted">Bu parçalardan bir ürün kurulamadı.</p>`}

      ${(res.advisories || []).length ? `<ul class="as-adv">${asAdvisoryItems(res)}</ul>` : ""}

      ${res.method === "goldengate" && (res.digest || []).length ? `<details class="as-sec"><summary>Kesim raporu (${asEsc(res.conditions.enzyme)})</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Girdi</th><th>bp</th><th>Bölge</th><th>Parça</th><th>Kullanılabilir parça</th><th>Not</th></tr></thead>
          <tbody>${res.digest.map(x => `<tr>
            <td>${asEsc(x.name)} <span class="muted mono">${asEsc(x.fragment)}</span></td>
            <td class="mono">${asEsc(x.length)}</td><td class="mono">${asEsc(x.sites)}</td>
            <td class="mono">${asEsc(x.pieces)}</td>
            <td class="mono">${asEsc((x.part_lengths || []).join(", ") || "—")}</td>
            <td class="muted">${asEsc(x.reason || "—")}</td></tr>`).join("")}</tbody>
        </table></div>
        <p class="muted">Yalnız iki ucu da kesilmiş parçalar kurguya girer; tek uçtan kesilmiş uçlar ve kesilmemiş girdiler burada görünür.</p>
      </details>` : ""}

      ${res.method === "goldengate" && (res.parts || []).length ? `<details class="as-sec"><summary>Parça çıkıntıları (${asEsc(res.parts.length)})</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Parça</th><th>Geldiği girdi</th><th>bp</th><th>Sol çıkıntı</th><th>Sağ çıkıntı</th></tr></thead>
          <tbody>${res.parts.map(x => `<tr>
            <td class="mono">${asEsc(x.id)}</td><td>${asEsc(x.name)}</td><td class="mono">${asEsc(x.length)}</td>
            <td class="mono">${asEsc(x.left_overhang)} <span class="muted">${asEsc(x.left_end)}</span></td>
            <td class="mono">${asEsc(x.right_overhang)} <span class="muted">${asEsc(x.right_end)}</span></td></tr>`).join("")}</tbody>
        </table></div>
      </details>` : ""}

      ${res.method === "gibson" && (res.fragment_ends || []).length ? `<details class="as-sec"><summary>Parça uçları</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Parça</th><th>bp</th><th>Kendinden sonra gelebilen</th><th>Kendinden önce gelebilen</th></tr></thead>
          <tbody>${res.fragment_ends.map(x => `<tr>
            <td>${asEsc(x.name)} <span class="muted mono">${asEsc(x.fragment)}</span></td>
            <td class="mono">${asEsc(x.length)}</td>
            <td class="mono muted">${asEsc((x.downstream_partners || []).join(", ") || "—")}</td>
            <td class="mono muted">${asEsc((x.upstream_partners || []).join(", ") || "—")}</td></tr>`).join("")}</tbody>
        </table></div>
        <p class="muted">Bir parçanın iki sütunu da boşsa homoloji kolu eksiktir; kolları primer kuyruğu olarak ekleyin.</p>
      </details>` : ""}

      ${(res.assemblies || []).length > 1 ? `<details class="as-sec"><summary>Diğer mümkün kurgular (${asEsc(res.assemblies.length - 1)})</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Kurgu</th><th>bp</th><th>Sıra</th></tr></thead>
          <tbody>${res.assemblies.slice(1).map((a, i) => `<tr>
            <td class="mono">A${asEsc(i + 2)}</td><td class="mono">${asEsc(a.length)}</td>
            <td class="mono muted">${asEsc((a.order || []).map(o => `${o.name}(${o.orientation})`).join(" → "))}</td></tr>`).join("")}</tbody>
        </table></div>
        <p class="muted">Tek bir ürün vermek bu yöntemlerin amacıdır; ikinci bir kurgu gizlenmez.</p>
      </details>` : ""}

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="as-save-inv" ${ASX.saving ? "disabled" : ""}>Ürünleri envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="as-copy">Özeti kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/file/assembly.fasta" download>Ürün (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/file/junctions.txt" download>Birleşme raporu (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/export/csv" download>Birleşme tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${asEsc(jobUrl)}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${asEsc(job)}</span>
      </div>`;
  } else {
    body = isPcr
      ? `<p class="muted">Bir kalıp dizisi ve tam iki primer (önce ileri, sonra geri) yapıştırın. Motor her iki iplikte tam eşleşen 3' ayak izlerini arar, birbirine bakan her çiftten çıkacak amplikonu primerlerin yazıldığı haliyle kurar (5' kuyruklar ürünün içindedir) ve her koşuda pydna ile karşılaştırır.</p>`
      : `<p class="muted">İki ya da daha çok parçayı FASTA olarak yapıştırın. Gibson'da parçaların uçları en az seçtiğiniz kadar baz paylaşmalıdır; Golden Gate'te her parça seçtiğiniz Tip IIS enzimiyle iki ucundan kesilmelidir. Motor <b>kaç ayrı kurgunun mümkün olduğunu</b> da bildirir.</p>`;
  }

  const invOpts = (ASX.invList || []).map(it =>
    `<option value="${asEsc(it.id)}">${asEsc(it.name)} (${asEsc(it.length)} bp)</option>`
  ).join("");
  const enzOpts = (ASX.enzymes || []).map(e =>
    `<option value="${asEsc(e.name)}" ${AS.enzyme === e.name ? "selected" : ""}>${asEsc(e.name)}${e.site ? ` (${asEsc(e.site)})` : ""}</option>`
  ).join("");
  const tplRec = asFastaRecords(AS.template, "kalip")[0];
  const fragRecs = asFastaRecords(AS.fragments, "parca");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">In-silico PCR ve çok parçalı kurgu (Gibson / Golden Gate)</h2>
    <p class="nt-lead"><b>Önce primerlerin kalıpta gerçekten nereye bağlandığını ve çıkacak amplikonu bulur, sonra parçaları bir ürüne dizer.</b>
      İki adım da kaç ayrı ürünün mümkün olduğunu bildirir ve her koşuda pydna ile çapraz kontrol edilir.</p>
    <div class="as-steps" role="tablist" aria-label="Adım">
      <button type="button" class="btn ${isPcr ? "primary" : "ghost"} sm" id="as-step-pcr" role="tab" aria-selected="${isPcr}">1 · In-silico PCR</button>
      <button type="button" class="btn ${isPcr ? "ghost" : "primary"} sm" id="as-step-asm" role="tab" aria-selected="${!isPcr}">2 · Kurgu (Gibson / Golden Gate)</button>
    </div>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="${isPcr ? "PCR girdileri" : "Kurgu girdileri"}">
        <div class="cd-srcbar">
          ${isPcr
            ? `<button type="button" class="btn ghost sm" id="as-ex-pcr" ${ASX.busy ? "disabled" : ""}>PCR örneği</button>
               <button type="button" class="btn ghost sm" id="as-ex-tailed" ${ASX.busy ? "disabled" : ""}>Kuyruklu primer örneği</button>`
            : `<button type="button" class="btn ghost sm" id="as-ex-gib" ${ASX.busy ? "disabled" : ""}>Gibson örneği</button>
               <button type="button" class="btn ghost sm" id="as-ex-gg" ${ASX.busy ? "disabled" : ""}>Golden Gate örneği</button>`}
          <button type="button" class="btn ghost sm" id="as-wb" ${!wbOk || ASX.busy ? "disabled" : ""} title="${wbOk ? "Tezgâhtaki etkin DNA belgesini al" : "Tezgâhta uygun DNA belgesi yok"}">Tezgâhtan al</button>
          ${invOpts ? `<select class="in cd-invsel" id="as-inv-pick" aria-label="Envanterden dizi seç" ${ASX.busy ? "disabled" : ""}><option value="">Envanterden ${isPcr ? "kalıp" : "parça"} yükle…</option>${invOpts}</select>` : ""}
        </div>

        ${isPcr ? `
        <label class="dg-f">Kalıp DNA (FASTA ya da düz ACGT)${tplRec ? ` <span class="muted">— ${asEsc(tplRec.len)} bp</span>` : ""}
          <textarea id="as-template" class="in mono cl-in${errField("template")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder=">plazmit&#10;ATGC…">${asEsc(AS.template)}</textarea></label>
        <label class="dg-f">Primerler (iki FASTA kaydı: ileri, geri)
          <textarea id="as-primers" class="in mono cl-in${errField("primers")}" rows="4" spellcheck="false"
            autocomplete="off" placeholder=">ileri&#10;GAATTCATGCATGCAGCTAGC&#10;>geri&#10;AAGCTTGCTAGCTGCATGCAT">${asEsc(AS.primers)}</textarea></label>
        <p class="muted">5' kuyruklar (kesim bölgesi, homoloji kolu, etiket) serbesttir ve ürünün içine girer.</p>

        <div class="cd-grid">
          <label class="dg-f">En kısa 3' ayak izi (nt)
            <input id="as-anneal" type="number" min="8" max="60" step="1" class="in mono${errField("min_anneal")}" value="${asEsc(AS.min_anneal)}">
          </label>
          <label class="dg-f">En uzun amplikon (bp)
            <input id="as-maxprod" type="number" min="50" max="${AS_MAX_TEMPLATE}" step="100" class="in mono${errField("max_product")}" value="${asEsc(AS.max_product)}">
          </label>
        </div>
        <label class="dg-f as-chk"><input type="checkbox" id="as-tcirc" ${AS.template_circular ? "checked" : ""}> Kalıp dairesel (plazmit) — başlangıç noktasını aşan çiftler de denenir</label>
        <div class="cd-grid">
          <label class="dg-f">Na+ (mM)
            <input id="as-na" type="number" min="1" max="1000" step="5" class="in mono${errField("na_mm")}" value="${asEsc(AS.na_mm)}">
          </label>
          <label class="dg-f">Primer derişimi (nM)
            <input id="as-dnac1" type="number" min="0.01" max="1000000" step="5" class="in mono${errField("dnac1_nm")}" value="${asEsc(AS.dnac1_nm)}">
          </label>
        </div>
        ` : `
        <label class="dg-f">Parçalar (çoklu FASTA, 2–${AS_MAX_PARTS} kayıt)${fragRecs.length ? ` <span class="muted">— ${asEsc(fragRecs.length)} kayıt, ${asEsc(fragRecs.reduce((a, r) => a + r.len, 0))} bp</span>` : ""}
          <textarea id="as-fragments" class="in mono cl-in${errField("fragments")}" rows="8" spellcheck="false"
            autocomplete="off" placeholder=">parca1&#10;ATGC…&#10;>parca2&#10;GCTA…">${asEsc(AS.fragments)}</textarea></label>

        <div class="cd-grid">
          <label class="dg-f">Yöntem
            <select id="as-method" class="in${errField("method")}">
              ${Object.keys(AS_METHODS).map(k => `<option value="${k}" ${AS.method === k ? "selected" : ""}>${asEsc(AS_METHODS[k])}</option>`).join("")}
            </select>
          </label>
          <label class="dg-f">Ürün
            <select id="as-topo" class="in${errField("product_topology")}">
              ${Object.keys(AS_TOPOLOGY).map(k => `<option value="${k}" ${AS.product_topology === k ? "selected" : ""}>${asEsc(AS_TOPOLOGY[k])}</option>`).join("")}
            </select>
          </label>
        </div>

        <div class="cd-grid">
          ${AS.method === "gibson"
            ? `<label class="dg-f">En kısa homoloji kolu (bp)
                 <input id="as-overlap" type="number" min="8" max="200" step="1" class="in mono${errField("min_overlap")}" value="${asEsc(AS.min_overlap)}">
               </label>`
            : `<label class="dg-f">Tip IIS enzimi
                 <select id="as-enzyme" class="in${errField("enzyme")}">${enzOpts}</select>
               </label>`}
          <label class="dg-f">Na+ (mM)
            <input id="as-na" type="number" min="1" max="1000" step="5" class="in mono${errField("na_mm")}" value="${asEsc(AS.na_mm)}">
          </label>
        </div>
        <label class="dg-f as-chk"><input type="checkbox" id="as-fcirc" ${AS.fragments_circular ? "checked" : ""}> Parçalar dairesel (plazmit) — bölgeler ve parçalar başlangıç noktasını aşabilir</label>
        <label class="dg-f as-chk"><input type="checkbox" id="as-flip" ${AS.allow_flip ? "checked" : ""}> Parçaları her iki yönde de dene</label>
        `}

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="as-run" ${ASX.busy || !(isPcr ? asPcrReady() : asAsmReady()) ? "disabled" : ""}>${ASX.busy ? "Çalışıyor…" : (isPcr ? "Amplikonları bul" : "Kurguyu planla")}</button>
        </div>
        ${ASX.err ? `<div class="warns err" role="alert">${asEsc(ASX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca yöntem tercihleri <code>localStorage</code>'da tutulur; kalıp, primer, parça ve ürün dizileri tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <h4 class="cd-refh">In-silico PCR</h4>
          <ul class="pm-lims">${AS_PCR_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Gibson / Golden Gate</h4>
          <ul class="pm-lims">${AS_ASM_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${AS_REFS.map(x => `<li>${asEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, k) => on(id, "oninput", e => {
    AS[k] = e.target.value === "" ? "" : Number(e.target.value);
    asSave();
    asSyncRunBtn();
  });
  on("#as-step-pcr", "onclick", () => { AS.step = "pcr"; ASX.err = null; asSave(); renderAssembly(); });
  on("#as-step-asm", "onclick", () => { AS.step = "assembly"; ASX.err = null; asSave(); renderAssembly(); });
  on("#as-template", "oninput", e => { AS.template = e.target.value; asSyncRunBtn(); });
  on("#as-primers", "oninput", e => { AS.primers = e.target.value; asSyncRunBtn(); });
  on("#as-fragments", "oninput", e => { AS.fragments = e.target.value; asSyncRunBtn(); });
  on("#as-method", "onchange", e => { AS.method = e.target.value; asSave(); renderAssembly(); });
  on("#as-topo", "onchange", e => { AS.product_topology = e.target.value; asSave(); asSyncRunBtn(); });
  on("#as-enzyme", "onchange", e => { AS.enzyme = e.target.value; asSave(); asSyncRunBtn(); });
  on("#as-tcirc", "onchange", e => { AS.template_circular = !!e.target.checked; asSave(); asSyncRunBtn(); });
  on("#as-fcirc", "onchange", e => { AS.fragments_circular = !!e.target.checked; asSave(); asSyncRunBtn(); });
  on("#as-flip", "onchange", e => { AS.allow_flip = !!e.target.checked; asSave(); asSyncRunBtn(); });
  numIn("#as-anneal", "min_anneal");
  numIn("#as-maxprod", "max_product");
  numIn("#as-overlap", "min_overlap");
  numIn("#as-na", "na_mm");
  numIn("#as-dnac1", "dnac1_nm");
  on("#as-run", "onclick", () => asRun(AS.step));
  on("#as-ex-pcr", "onclick", () => asLoadExample("pcr"));
  on("#as-ex-tailed", "onclick", () => asLoadExample("tailed"));
  on("#as-ex-gib", "onclick", () => asLoadExample("gibson"));
  on("#as-ex-gg", "onclick", () => asLoadExample("goldengate"));
  on("#as-wb", "onclick", () => asPullWorkbench());
  on("#as-inv-pick", "onchange", e => { if (e.target.value) asPullInventory(e.target.value); });
  on("#as-to-asm", "onclick", () => asSendAmpliconsToAssembly());
  on("#as-to-qc", "onclick", () => asSendPrimersToQc());
  on("#as-save-inv", "onclick", () => asSaveToInventory());
  on("#as-copy", "onclick", () => {
    const text = isPcr ? asPcrSummary(ASX.pcrRes) : asAssemblySummary(ASX.asmRes);
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Özet panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için raporu indirin.");
    }
  });
}

function assemblyCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const n = d && d.type === "dna" ? (d.seq || "").length : 0;
  const dna = n > 0 && n <= AS_MAX_TEMPLATE;
  const haveAmp = !!asAmpliconsToFasta(ASX.pcrRes);
  return [
    { l: "In-silico PCR — primerlerin kalıpta nereye bağlandığını bul",
      run: () => { AS.step = "pcr"; asSave(); nav("assembly"); } },
    { l: "Kurgu — Gibson / Golden Gate planla",
      run: () => { AS.step = "assembly"; asSave(); nav("assembly"); } },
    { l: "In-silico PCR — tezgâhtaki diziyi kalıp al", off: dna ? null : "tezgâhta uygun DNA yok",
      run: () => { AS.step = "pcr"; asPullWorkbench(); nav("assembly"); } },
    { l: "Kurgu — amplikonları parça olarak aktar", off: haveAmp ? null : "üretilmiş amplikon yok",
      run: () => { asSendAmpliconsToAssembly(); nav("assembly"); } },
    { l: "Kurgu — sentetik Gibson örneğini yükle", run: () => { nav("assembly"); asLoadExample("gibson"); } },
  ];
}
