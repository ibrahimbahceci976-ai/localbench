/* LocalBench — "next" layer (2026-12-06): safe file preview, evidence card, project / OpenCloning exchange and the
   lazily loaded Mol* structure viewer. Loaded after app.js and uses its globals (S, JD, api, esc, toast, …).
   Kept separate on purpose: the scientific views stay in app.js, the evidence layer lives here. */
"use strict";

/* ---------------------------------------------------------------- file preview (P0) */
const FILE_ACCEPT = ".fa,.fasta,.faa,.fna,.txt,.gb,.gbk,.genbank,.dna,.pdb,.cif,.mmcif,.json";
const KIND_TR = { dna: "DNA", rna: "RNA", protein: "Protein", ambiguous: "belirsiz", invalid: "geçersiz" };
const FMT_TR = { fasta: "FASTA", genbank: "GenBank", snapgene: "SnapGene .dna (salt okunur)", pdb: "PDB", mmcif: "mmCIF",
  raw: "düz dizi", binary: "ikili dosya", unknown: "bilinmiyor" };
let STRUCT = null;
// engine messages stay English (tests, exports); the preview shows them in Turkish like the rest of the UI
MSG_TR.push(
  [/^record (\d+) \('(.+)'\) has no sequence$/, (m, i, n) => `${i}. kayıt ('${n}') boş: dizi yok.`],
  [/^record (\d+) \('(.+)'\) contains invalid characters: (.+)$/, (m, i, n, c) => `${i}. kayıt ('${n}') geçersiz karakter içeriyor: ${c}`],
  [/^duplicate header '(.+)':.*$/, (m, n) => `Yinelenen başlık '${n}': sonraki kayıtlar '${n}__2', '${n}__3' … kimliğini alır; özgün başlık metni değişmez.`],
  [/^file mixes nucleotide and protein records$/, () => "Dosya hem nükleotit hem protein kayıtları içeriyor."],
  [/^shorter than (\d+) residues and uses only nucleotide letters.*$/, (m, k) => `${k} harften kısa ve yalnızca nükleotit harfleri içeriyor: DNA da olabilir peptit de; türü siz seçin.`],
  [/^text before the first '>' header \(line (\d+)\).*$/, (m, l) => `İlk '>' başlığından önce metin var (satır ${l}): dosya bozuk; bu satırlar hiçbir kayda ait değil.`],
  [/^binary file .*$/, () => "İkili (binary) dosya ve tanınan bir SnapGene dosyası değil."],
  [/^file is not valid UTF-8.*$/, () => "Dosya geçerli UTF-8 değil; Latin-1 olarak okundu (başlık metni yanlış olabilir)."],
  [/^SnapGene file read with Biopython's read-only parser.*$/, () => "SnapGene dosyası Biopython'un salt-okunur ayrıştırıcısıyla okundu; LocalBench .dna dosyası yazmaz."],
  [/^(.+): (\d+) feature\(s\) with join\/order\/fuzzy locations.*$/, (m, n, k) => `${n}: ${k} özellik birleşik/bulanık konuma sahip; metin olarak korunur, yalnızca toplam aralık gösterilir.`],
  [/^(.+): LOCUS declares (\d+) but ORIGIN has (\d+) letters$/, (m, n, a, b) => `${n}: LOCUS ${a} diyor, ORIGIN'de ${b} harf var.`],
  [/^malformed (\S+) file: (.+)$/, (m, f, e) => `Bozuk ${f} dosyası: ${e}`],
  [/^file is empty$/, () => "Dosya boş."],
  [/^empty sequence$/, () => "boş dizi"],
  [/^invalid characters: (.+)$/, (m, c) => `geçersiz karakter: ${c}`]);    // last previewed structure {name, text, fmt, info} — memory only, never in localStorage

function b64(buf) {
  let s = ""; const u = new Uint8Array(buf);
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return btoa(s);
}
async function previewFiles(files) {
  const fs = [...files]; if (!fs.length) return;
  const json = fs.filter(f => /\.json$/i.test(f.name));
  for (const f of json) await importJsonFile(f);
  const rest = fs.filter(f => !/\.json$/i.test(f.name));
  if (!rest.length) return;
  try {
    const out = await Promise.all(rest.map(async f => {
      const buf = await f.arrayBuffer();
      const p = await api("/api/files/preview", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: f.name, data_b64: b64(buf) }) });
      if (p.structure) p._text = new TextDecoder().decode(buf);
      return p;
    }));
    showPreview(out);
  } catch (e) { toast("Dosya okunamadı: " + e.message); }
}
function fieldList(title, items, cls) {
  return items && items.length ? `<div class="fr ${cls}"><b>${title}</b><ul>${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
}
function showPreview(list) {
  const back = document.createElement("div");
  back.className = "pal-back pv-back";
  back.innerHTML = `<div class="pv" role="dialog" aria-modal="true" aria-label="Dosya önizlemesi">
    <header><b>Dosya önizlemesi</b><span class="muted">Orijinal dosya değiştirilmez; yalnızca seçtiğiniz kayıtlar açılır.</span><span class="sp"></span><button class="btn sm ghost" data-x>Kapat</button></header>
    <div class="pv-body">${list.map((p, fi) => `<section class="pv-file">
      <div class="pv-title"><b>${esc(p.file.name)}</b><span class="chip plain">${esc(FMT_TR[p.format] || p.format)}</span>
        <span class="muted mono" title="SHA-256 (orijinal dosya)">${esc(p.file.sha256.slice(0, 12))}… · ${p.file.bytes} bayt</span></div>
      ${p.errors.length ? `<ul class="warns err">${p.errors.map(x => `<li>${esc(trMsg(x))}</li>`).join("")}</ul>` : ""}
      ${p.warnings.length ? `<ul class="warns">${p.warnings.map(x => `<li>${esc(trMsg(x))}</li>`).join("")}</ul>` : ""}
      ${p.structure ? structSummary(p) : ""}
      ${p.records.length ? `<table class="pv-tab"><thead><tr><th></th><th>Kimlik</th><th>Başlık</th><th>Tür</th><th>Uzunluk</th><th>Durum</th></tr></thead><tbody>
        ${p.records.map((r, ri) => { const ok = !r.problems.some(x => /empty|invalid/.test(x)) && r.type !== "invalid";
          return `<tr class="${ok ? "" : "bad"}"><td><input type="checkbox" data-pick="${fi}:${ri}" ${ok && !p.structure && r.type !== "ambiguous" ? "checked" : ""} ${ok ? "" : "disabled"} aria-label="${esc(r.id)} aç"></td>
          <td class="mono">${esc(r.id)}</td><td>${esc(r.description || "")}${r.circular ? ' <span class="chip plain">dairesel</span>' : ""}${r.features?.length ? ` <span class="muted">${r.features.length} özellik</span>` : ""}</td>
          <td>${esc(KIND_TR[r.type] || r.type)}</td><td class="mono">${r.length}</td><td class="muted">${esc(r.problems.map(trMsg).join("; ") || "uygun")}</td></tr>`; }).join("")}</tbody></table>
        <p class="pv-note muted">Uzunluk, boşluklar ve rakamlar (konum numaraları) çıkarıldıktan sonra kalan karakter sayısıdır. Geçersiz karakterler de bu sayıya girer, “Durum” sütununda gösterilir ve böyle bir kayıt açılamaz.</p>` : ""}
      <details class="pv-fields"><summary>Alan raporu: korunan / desteklenmeyen / bilinmeyen / kaybolan</summary>
        ${fieldList("Korunan", p.fields.preserved, "ok")}${fieldList("Desteklenmeyen (ham olarak saklanır, yorumlanmaz)", p.fields.unsupported, "un")}
        ${fieldList("Bilinmeyen", p.fields.unknown, "unk")}${fieldList("Kaybolan", p.fields.lost, "lost")}</details>
      ${p.structure ? `<div class="pv-act"><button class="btn sm sage" data-struct="${fi}">3B aç (Mol*)</button>
        <span class="muted">Yalnızca görüntüler; seçim gerekmez. Zincir dizilerini düzenlemek için yukarıdaki tablodan zincir seçip “Seçili zincirleri tezgâha al”ı kullanın.</span></div>` : ""}
    </section>`).join("")}</div>
    <footer><span class="muted" id="pv-n"></span><span class="sp"></span><button class="btn" data-x>Vazgeç</button><button class="btn primary" id="pv-open">${list.some(p => p.structure) ? "Seçili zincirleri tezgâha al" : "Seçilenleri tezgâhta aç"}</button></footer></div>`;
  document.body.appendChild(back);
  const close = () => back.remove();
  const count = () => { const n = $$("[data-pick]:checked", back).length, st = list.some(p => p.structure);
    $("#pv-n", back).textContent = n ? `${n} ${st ? "kayıt/zincir" : "kayıt"} seçili` : `Tezgâha almak için tablodan en az bir ${st ? "zincir" : "kayıt"} seçin${st ? " (3B görüntüleme için seçim gerekmez)" : ""}.`;
    $("#pv-open", back).disabled = !n; };
  $$("[data-x]", back).forEach(b => b.onclick = close);
  back.onclick = e => { if (e.target === back) close(); };
  back.onkeydown = e => { if (e.key === "Escape") close(); };
  $$("[data-pick]", back).forEach(c => c.onchange = count);
  $$("[data-struct]", back).forEach(b => b.onclick = () => { const p = list[+b.dataset.struct]; close();
    openStructure({ name: p.file.name, text: p._text, fmt: p.format, info: p.structure }); });
  $("#pv-open", back).onclick = () => {
    const picks = $$("[data-pick]:checked", back).map(c => c.dataset.pick.split(":").map(Number));
    close();
    enterBench(() => {
      let first = null;
      for (const [fi, ri] of picks) {
        const p = list[fi], r = p.records[ri];
        const type = r.type === "protein" ? "protein" : r.type === "ambiguous" ? T.detectType(r.sequence) : "dna";
        const id = addDoc({ name: r.id, desc: r.description, seq: r.sequence, type, source: "dosya: " + p.file.name });
        Object.assign(S.docs[id], { circular: !!r.circular, features: r.features || [], annotations: r.annotations || {},
          origin: { file_name: p.file.name, format: p.format, sha256: p.file.sha256, record_index: ri, fields: p.fields } });
        first = first || id;
      }
      if (first) { S.active = first; S.view = "workbench"; save(); }
    });
  };
  count();
  $("#pv-open", back).focus();
}

/* ---------------------------------------------------------------- structure viewer (P2, Mol* loaded on demand) */
function structSummary(p) {
  const s = p.structure, c = s.confidence;
  return `<dl class="kv pv-struct"><dt>Kimlik</dt><dd>${esc(s.id || "–")}</dd><dt>Başlık</dt><dd>${esc(s.title || "–")}</dd>
    <dt>Yöntem</dt><dd>${esc(s.method || "belirtilmemiş")}</dd><dt>Çözünürlük</dt><dd>${s.resolution_A ? esc(s.resolution_A) + " Å" : "–"}</dd>
    <dt>Zincirler</dt><dd>${s.chains.map(x => `${esc(x.chain)} (${x.kind === "protein" ? "protein" : "nükleotit"}, ${x.sequence.length})`).join(", ") || "–"}</dd>
    <dt>Güven ölçütü</dt><dd>${c ? `${c.metrics.map(m => `${esc(m.name || m.type)}: ort. ${esc(m.per_residue.mean)} (${esc(m.per_residue.min)}–${esc(m.per_residue.max)})`).join("; ")} <span class="muted">— dosyada ${esc(c.declared_by)} ile beyan edilmiş</span>`
      : `<span class="muted">Dosyada beyan edilmiş güven ölçütü yok; B-faktörleri güven değeri olarak gösterilmez.</span>`}</dd></dl>
    ${s.hints.map(h => `<div class="muted" style="font-size:12px">${esc(h)}</div>`).join("")}`;
}
let MOLSTAR = null;
function loadMolstar() {
  if (MOLSTAR) return MOLSTAR;
  MOLSTAR = new Promise((res, rej) => {
    const css = document.createElement("link"); css.rel = "stylesheet"; css.href = "/static/vendor/molstar/molstar.css";
    document.head.appendChild(css);
    const s = document.createElement("script"); s.src = "/static/vendor/molstar/molstar.js";
    s.onload = () => window.molstar ? res(window.molstar) : rej(new Error("Mol* yüklenemedi"));
    s.onerror = () => { MOLSTAR = null; rej(new Error("Mol* bu kurulumda yok. Kurmak için: .venv\\Scripts\\python.exe tools/fetch_molstar.py")); };
    document.head.appendChild(s);
  });
  return MOLSTAR;
}
/* SeqViz (plasmid map, vendored by tools/fetch_seqviz.py). It is created ONLY through drawSeqMap: the bundle contains
   code that would load Roboto Mono from fonts.googleapis.com on render() and fetch an NCBI/iGEM record when an
   `accession` is given, so disableExternalFonts is forced on and `accession` is dropped (the server CSP blocks both
   anyway). No sequence ever leaves this computer. */
let SEQVIZ = null;
function loadSeqViz() {
  if (SEQVIZ) return SEQVIZ;
  SEQVIZ = new Promise((res, rej) => {
    const s = document.createElement("script"); s.src = "/static/vendor/seqviz/seqviz.min.js";
    s.onload = () => window.seqviz ? res(window.seqviz) : rej(new Error("SeqViz yüklenemedi"));
    s.onerror = () => { SEQVIZ = null; rej(new Error("SeqViz bu kurulumda yok. Kurmak için: .venv\\Scripts\\python.exe tools/fetch_seqviz.py")); };
    document.head.appendChild(s);
  });
  return SEQVIZ;
}
function seqVizOptions(opts) {          // pure, testable: what is actually handed to SeqViz
  const o = Object.assign({}, opts);
  delete o.accession;                  // would make SeqViz fetch from NCBI / iGEM
  o.disableExternalFonts = true;       // would make SeqViz load Google Fonts
  return o;
}
async function drawSeqMap(el, opts) {
  const sv = await loadSeqViz();
  const viewer = sv.Viewer(el, seqVizOptions(opts));
  viewer.render();                     // nothing is mounted (or drawn) before render()
  return viewer;
}
/* Open Vector Editor (full editor, vendored by tools/fetch_ove.py). Opened ONLY through drawSeqEditor. The bundle has a
   sequence-alignment tool that POSTs to http://j5server.teselagen.com; nothing here enables it, and the server CSP
   (connect-src 'self') would refuse the request anyway. */
let OVE = null;
function loadOVE() {
  if (OVE) return OVE;
  OVE = new Promise((res, rej) => {
    const css = document.createElement("link"); css.rel = "stylesheet"; css.href = "/static/vendor/ove/main.css";
    document.head.appendChild(css);
    const s = document.createElement("script"); s.src = "/static/vendor/ove/open-vector-editor.min.js";
    s.onload = () => window.createVectorEditor ? res(window.createVectorEditor) : rej(new Error("Open Vector Editor yüklenemedi"));
    s.onerror = () => { OVE = null; rej(new Error("Open Vector Editor bu kurulumda yok. Kurmak için: .venv\\Scripts\\python.exe tools/fetch_ove.py")); };
    document.head.appendChild(s);
  });
  return OVE;
}
async function drawSeqEditor(el, seqData) {
  const create = await loadOVE();
  const editor = create(el, { editorName: "rea", doNotUseAbsolutePositioning: true });
  editor.updateEditor({ sequenceData: seqData, annotationVisibility: { features: true, translations: false, parts: false, orfs: false, cutsites: false, primers: false } });
  return editor;
}
async function openStructure(st) {
  STRUCT = st;
  const back = document.createElement("div");
  back.className = "pal-back pv-back";
  back.innerHTML = `<div class="pv sv-struct" role="dialog" aria-modal="true" aria-label="Yapı görüntüleyici">
    <header><b>${esc(st.name)}</b><span class="chip plain">${esc(FMT_TR[st.fmt])}</span><span class="muted">Mol* · yalnızca görüntüleme; LocalBench yapı tahmini yapmaz</span><span class="sp"></span><button class="btn sm ghost" data-x>Kapat</button></header>
    <div class="ms-wrap"><div id="ms-app" class="ms-app"><div class="muted" style="padding:20px">Mol* yükleniyor… (ilk açılışta ~5 MB)</div></div>
      <aside class="ms-side">${structSummary({ structure: st.info })}
        <div class="label" style="margin-top:10px">Zincir dizileri</div>
        ${st.info.chains.filter(c => c.sequence).map((c, i) => `<button class="btn sm" data-chain="${i}">${esc(c.chain)} zincirini tezgâhta aç</button>`).join(" ") || '<span class="muted">yok</span>'}
        <div class="muted" style="font-size:11.5px;margin-top:8px">Dizi kaynağı: ${esc(st.info.chains[0]?.source || "–")}</div></aside></div></div>`;
  document.body.appendChild(back);
  let viewer = null;
  const close = () => { try { viewer && viewer.dispose && viewer.dispose(); } catch (e) { /* ignore */ } back.remove(); };
  $$("[data-x]", back).forEach(b => b.onclick = close);
  back.onkeydown = e => { if (e.key === "Escape") close(); };
  $$("[data-chain]", back).forEach(b => b.onclick = () => {
    const c = st.info.chains[+b.dataset.chain]; close();
    enterBench(() => { const id = addDoc({ name: `${st.info.id || "yapi"}_${c.chain}`, desc: `zincir ${c.chain} · ${c.source}`, seq: c.sequence,
      type: c.kind === "protein" ? "protein" : "dna", source: "yapı: " + st.name });
      S.docs[id].origin = { file_name: st.name, format: st.fmt, chain: c.chain }; S.view = "workbench"; save(); });
  });
  try {
    const t0 = performance.now();
    const molstar = await loadMolstar();
    const el = $("#ms-app", back); if (!el) return;
    el.innerHTML = "";
    viewer = await molstar.Viewer.create(el, { layoutIsExpanded: false, layoutShowControls: false, layoutShowRemoteState: false,
      layoutShowSequence: true, layoutShowLog: false, layoutShowLeftPanel: false, viewportShowExpand: false,
      viewportShowSelectionMode: false, viewportShowAnimation: false, collapseLeftPanel: true });
    await viewer.loadStructureFromData(st.text, st.fmt, false);
    console.info(`[LB] Mol* ready in ${Math.round(performance.now() - t0)} ms`);
  } catch (e) {
    const el = $("#ms-app", back);
    if (el) el.innerHTML = `<div class="warns err" style="padding:16px">${esc(e.message)}</div>`;
  }
}

/* ---------------------------------------------------------------- evidence card (P1) — separate from the science */
const EV_TR = { "cross-checked": ["st-done", "bağımsız kontrol: uyumlu"], disagreement: ["st-failed", "bağımsız kontrol: UYUMSUZ"],
  "reference-only": ["st-preview", "ikinci kontrol yok · yalnızca referans motor"], "not-run": ["st-unsupported", "çalıştırılmadı"] };
/* plain-language scope of the evidence status: what was (and was not) checked for THIS run */
function evidenceScope(v, label) {
  const ran = v.checks.filter(c => c.executed), refs = [...new Set(ran.map(c => c.reference.split(/[ (:]/)[0]))].join(", ");
  const who = label ? ` (girdi: ${label})` : "";
  const by = {
    "cross-checked": `Bu çalışmanın sonucu${who}, aynı girdiyle bağımsız ikinci bir uygulamada (${refs}) yeniden hesaplandı ve tolerans içinde uyuştu: ${ran.map(c => c.name).join(", ")}. Kontrol edilmeyen değerler aşağıda “çalıştırılmadı” olarak listelenir.`,
    disagreement: `Bu çalışmanın sonucu${who} bağımsız ikinci uygulamada (${refs}) yeniden hesaplandı ve en az bir değer UYUŞMADI. Uyuşmayan değeri aşağıda görün; sonucu kullanmadan önce inceleyin.`,
    "reference-only": `Bu çalışma${who} için ikinci bağımsız hesap yapılmadı; değerler yalnızca referans motordan geliyor. Motorun bu sürümü önceden doğrulandı (aşağıda), ama bu doğrulama bu çalışmayı değil yazılım sürümünü kapsar.`,
    "not-run": `Çalışma tamamlanmadığı için${who} hiçbir kontrol yapılmadı.`,
  };
  return by[v.status] || "";
}
function evidenceBlock(ref, j, label) {
  const e = j.evidence;
  if (!e) return j.evidence_error ? `<div class="muted" style="font-size:11.5px">Kanıt kaydı oluşturulamadı: ${esc(j.evidence_error)}</div>` : "";
  const v = e.verification, st = EV_TR[v.status] || ["", v.status];
  if (label === undefined && typeof srcLabel === "function" && ref.docId) label = srcLabel(ref);
  const checks = v.checks.map(c => c.executed
    ? `<li>${esc(c.name)}${c.subject ? ` (${esc(c.subject)})` : ""}: motor ${esc(c.engine_value)} · referans ${esc(c.reference_value)} · tolerans ${esc(c.tolerance)} → <b>${c.agree ? "uyumlu" : "uyumsuz"}</b><br><span class="muted">${esc(c.reference)}</span></li>`
    : `<li class="muted">${esc(c.name)}: çalıştırılmadı — ${esc(c.reason)}</li>`).join("");
  return `<details class="evid"><summary><span class="label">Kanıt kartı</span><span class="chip ${st[0]}" title="${esc(evidenceScope(v, label))}">${st[1]}</span><span class="muted evid-more">ne kontrol edildi?</span><span class="muted mono" style="font-size:11px">${esc(e.evidence_id)}</span></summary>
    <div class="evid-scope"><b>Bu çalışmada ne kontrol edildi?</b> ${esc(evidenceScope(v, label))}</div>
    <dl class="kv"><dt>Araç</dt><dd>${esc(e.tool.id)} · ${esc(e.tool.engine)}</dd>
      <dt>Girdi</dt><dd class="mono">${Object.entries(e.input).map(([k, x]) => `${esc(k)}: ${esc((x.sha256 || "").slice(0, 16))}… ${x.records != null ? `(${x.records} kayıt, ${x.residues} harf)` : `(${x.bytes} bayt)`}`).join("<br>")}</dd>
      <dt>Parametreler</dt><dd class="mono">${esc(JSON.stringify(e.parameters))}</dd>
      <dt>Doğrulama</dt><dd>${checks ? `<ul>${checks}</ul>` : '<span class="muted">Bu sonuç için bağımsız ikinci referans yok.</span>'}
        <div class="muted" style="font-size:11.5px">${esc(v.release_validation.description)} — bu çalıştırmayı doğrulamaz.</div></dd>
      ${e.limitations.length ? `<dt>Sınırlılıklar</dt><dd><ul>${e.limitations.map(x => `<li>${esc(x)}</li>`).join("")}</ul></dd>` : ""}
      ${e.unknowns.length ? `<dt>Bilinmeyenler</dt><dd>${e.unknowns.map(esc).join("<br>")}</dd>` : ""}
      <dt>Kaynak</dt><dd>${e.provenance.sources.map(esc).join("<br>")}</dd></dl>
    <a class="btn sm" href="/api/jobs/${ref.id}/evidence" download>Kanıt JSON</a></details>`;
}

/* ---------------------------------------------------------------- project record + OpenCloning (P1) */
function projectFromState() {
  const t = new Date().toISOString();
  const kindOf = d => d.type === "protein" ? "protein" : /U/.test(d.seq) && !/T/.test(d.seq) ? "rna" : "dna";
  const ents = S.order.filter(id => S.docs[id]).map(id => { const d = S.docs[id];
    return { id: d.id, kind: kindOf(d), name: d.name, description: d.desc || "", sequence: d.seq, circular: !!d.circular,
      features: d.features || [], annotations: d.annotations || {},
      origin: Object.assign({ source: d.source || "", version: d.ver, demo: !!d.demo }, d.origin || {}) }; });
  const ids = new Set(ents.map(e => e.id));
  const evidence = [], links = [];
  for (const ref of S.jobs) {
    const e = JD[ref.id]?.evidence; if (!e) continue;
    if (!evidence.some(x => x.evidence_id === e.evidence_id)) evidence.push(e);
    for (const did of [ref.docId, ref.partner?.docId]) if (did && ids.has(did)) links.push({ from: did, to: e.evidence_id, relation: "analysed_by" });
  }
  for (const e of ents) { const d = S.docs[e.id]; if (d.parent && ids.has(d.parent)) links.push({ from: e.id, to: d.parent, relation: "derived_from" }); }
  return { schema: "localbench.project", schema_version: "1.0.0", id: S.projectId ||= "prj-" + uid(""), title: "LocalBench projesi",
    created: S.projectCreated ||= t, modified: t, entities: ents, evidence, links, extensions: S.projectExt || {} };
}
async function exportProject() {
  const p = await api("/api/projects/validate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project: projectFromState() }) });
  download("localbench-project.json", JSON.stringify(p, null, 1), "application/json");
  toast(`Proje kaydedildi: ${p.entities.length} varlık, ${p.evidence.length} kanıt kaydı.`);
}
async function exportOpenCloning() {
  const r = await api("/api/opencloning/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project: projectFromState() }) });
  download("opencloning.json", JSON.stringify(r.opencloning, null, 1), "application/json");
  toast(r.report.lost.length ? "OpenCloning JSON indirildi. Aktarılamayan: " + r.report.lost.join("; ") : "OpenCloning JSON indirildi.");
}
function loadProject(p, label) {
  for (const e of p.entities) {
    if (e.kind === "structure") continue;
    const id = addDoc({ name: e.name || e.id, desc: e.description, seq: e.sequence, type: e.kind === "protein" ? "protein" : "dna", source: label });
    Object.assign(S.docs[id], { circular: e.circular, features: e.features, annotations: e.annotations, origin: e.origin });
  }
  S.projectExt = p.extensions || {};
  S.view = "workbench"; save(); render();
}
async function importJsonFile(f) {
  try {
    const d = JSON.parse(await f.text());
    if (d.schema === "localbench.project") {
      const p = await api("/api/projects/validate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project: d }) });
      loadProject(p, "proje: " + f.name);
      toast(`Proje açıldı: ${p.entities.length} varlık. Kanıt kayıtları dosyada korunur; işler yeniden çalıştırılmaz.`);
    } else if (Array.isArray(d.sequences) && Array.isArray(d.sources)) {
      const r = await api("/api/opencloning/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ data: d, title: f.name }) });
      loadProject(r.project, "OpenCloning: " + f.name);
      toast(`OpenCloning içe aktarıldı: ${r.project.entities.length} DNA. ${r.report.unsupported.join("; ")}`);
    } else toast("Tanınmayan JSON: ne LocalBench projesi ne OpenCloning dosyası.");
  } catch (e) { toast("JSON açılamadı: " + e.message); }
}
function pickFile(accept, fn) {
  const i = document.createElement("input"); i.type = "file"; i.accept = accept; i.multiple = true;
  i.onchange = () => fn(i.files); i.click();
}
function nextCommands() {
  const has = S.order.some(id => S.docs[id]);
  return [
    { l: "Dosya aç (FASTA, GenBank, SnapGene, PDB, mmCIF) — önizlemeli", run: () => pickFile(FILE_ACCEPT, previewFiles) },
    { l: "Projeyi kaydet (LocalBench JSON)", off: has ? null : "önce bir belge açın", run: () => exportProject().catch(e => toast(e.message)) },
    { l: "OpenCloning JSON olarak dışa aktar (yalnızca DNA)", off: has ? null : "önce bir belge açın", run: () => exportOpenCloning().catch(e => toast(e.message)) },
    { l: "Proje ya da OpenCloning JSON aç", run: () => pickFile(".json", fs => [...fs].forEach(importJsonFile)) },
    { l: "Son yapıyı yeniden görüntüle", off: STRUCT ? null : "yapı açılmadı", run: () => openStructure(STRUCT) },
  ];
}

/* ---------------------------------------------------------------- verification banner (P1)
   evidenceBlock() keeps the full record in a collapsed <details>; this renders the same verification as a first-class
   part of the result: what was recomputed, by which independent implementation, with both numbers side by side.
   A check that did not run is shown with its reason, never hidden — the honesty is the point, not a caveat. */
const CHECK_TR = {
  alignment_score: "hizalama puanı", amplicon_sequences: "amplikon dizileri", assembly_sequences: "kurgu dizileri",
  base_calls: "baz çağrıları", gc_after_pct: "optimizasyon sonrası GC", helix_dh_kcal: "sarmal ΔH (kcal/mol)",
  hit_identity: "isabet benzerliği", hit_letters: "isabet harf sayısı", molecular_weight: "molekül ağırlığı",
  pair_tm_diff_c: "primer çifti ΔTm", pairwise_score: "ikili hizalama puanı", product_sequences: "ürün dizileri",
  protein_translation: "protein çevirisi", quality_window_mean_qv: "pencere ortalama kalitesi",
  record_crc64: "kayıt sağlaması (CRC64)", record_fields: "kayıt alanları", residues: "kalıntı sayısı",
  reverse_primer_sequence: "ters primer dizisi", rmsd: "RMSD (Å)", score: "hizalama puanı",
  sequences_preserved: "dizi korunumu", tm_c: "erime sıcaklığı (Tm)", tm_nn_c: "erime sıcaklığı (en yakın komşu)",
  translation_identity: "çeviri benzerliği", trim_window: "kırpma penceresi",
};
function verifName(n) { return CHECK_TR[n] || String(n).replace(/_/g, " "); }
/* Only a named package WITH a version is an outside reference. Some checks compare against the input itself or
   against the search's own alignment: those are self-consistency, not a second implementation, and saying otherwise
   would overstate the central claim. verifSelf names them for what they are. */
function verifRef(s) {
  const m = /^([A-Za-z0-9_+.-]+)\s+([\d][\w.]*)/.exec(String(s || "").trim());
  return m ? m[1] + " " + m[2] : "";
}
function verifSelf(s) {
  const t = String(s || "").trim();
  if (/^identity, alignment length/.test(t)) return "aramanın kendi hizalaması";
  if (/^the input sequences?\b|^length of parsed input/.test(t)) return "girdinin kendisi";
  return t ? "kayıtlı referans" : "";
}
function verifVal(x) {
  if (x === null || x === undefined) return "—";
  const s = typeof x === "object" ? JSON.stringify(x) : String(x);
  return s.length > 30 ? s.slice(0, 28) + "…" : s;
}
/* The evidence JSON stays in English: it is a machine-readable record and must not drift with the interface language.
   These read that record out loud in Turkish. Tolerances are a closed set, so they translate exactly. A skip reason is
   not: many carry a library's own exception text. So the row shows a plain Turkish category and keeps the engine's own
   sentence verbatim underneath — the reader gets both the gist and the exact record. */
const TOL_TR = {
  "0.01 Q": "0,01 Q", "0.02 %": "%0,02", "absolute 0.02 °C": "mutlak 0,02 °C", "absolute 0.05 °C": "mutlak 0,05 °C",
  "both sides must reject the whole read": "iki taraf da okumanın tamamını reddetmeli",
  "exact": "birebir", "exact (16 hex digits)": "birebir (16 onaltılık basamak)",
  "exact (accession, version and every sequence letter)": "birebir (erişim no, sürüm ve her dizi harfi)",
  "exact (initiator M, stop codon excluded, no internal stop)": "birebir (başlatıcı M, stop kodonu hariç, iç stop yok)",
  "exact (integer scores)": "birebir (tam sayı puanlar)", "exact (residue by residue)": "birebir (kalıntı kalıntı)",
  "exact circular sequence": "birebir halkasal dizi",
  "exact circular sequence (rotation and strand free)": "birebir halkasal dizi (dönme ve zincir serbest)",
  "exact input identity and amino-acid identity (NCBI Table 1)": "birebir girdi ve amino asit özdeşliği (NCBI Tablo 1)",
  "exact sequence": "birebir dizi", "exact sequence identity": "birebir dizi özdeşliği",
  "exact sequence (5' tails included)": "birebir dizi (5' kuyruklar dahil)",
  "identity 0.1 percentage points, counts exact": "benzerlik 0,1 puan, sayılar birebir",
  "prefix identity, length difference exactly 1 base": "ön ek özdeş, uzunluk farkı tam 1 baz",
};
const TOL_PREFIX = [["absolute 0.005 after rounding", "iki tarafı 2 ondalığa yuvarladıktan sonra mutlak 0,005"]];
function verifTol(s) {
  if (!s) return "";
  if (TOL_TR[s]) return TOL_TR[s];
  for (const [p, t] of TOL_PREFIX) if (s.startsWith(p)) return t;
  return s;
}
const WHY_TR = [
  [/^no reference sequence was given/i, "referans dizi verilmedi"],
  [/not installed|unavailable:/i, "referans kütüphane bu kurulumda yok"],
  [/refused/i, "referans uygulama bu girdiyi kabul etmedi"],
  [/could not be re-?parsed|could not re-parse|not an ABIF|not base64|could not be parsed/i, "girdi referans uygulamaca okunamadı"],
  [/not mapped|no Biopython equivalent|has no reader for|has no matrix|does not know|one pair only|no defined mass/i,
    "bu durumun referansta karşılığı yok"],
  [/^no |^fewer than|not given|not available|nothing to verify|does not match|not found|shorter than/i,
    "karşılaştırılacak veri yok"],
];
function verifWhy(r) { const s = String(r || ""); for (const [re, t] of WHY_TR) if (re.test(s)) return t; return "çalıştırılmadı"; }
/* One line in the result, not a panel: the page keeps its calm and the verdict is still the first thing under the
   headline. The comparison itself is one click away, never a download. A disagreement is the exception — that one
   opens itself and takes the loud styling, because a result the reference contradicts must not read as a footnote. */
function verifRows(v) {
  /* A tool that checks every primer or every ORF can produce dozens of rows, and a wall of "uyumlu" teaches nothing.
     Agreeing rows are capped; a row that DISAGREED or did not run is never summarised away. The JSON has them all. */
  const bad = v.checks.filter(c => c.executed && !c.agree);
  const skipped = v.checks.filter(c => !c.executed);
  const good = v.checks.filter(c => c.executed && c.agree);
  const GOOD_MAX = 5, shown = good.slice(0, GOOD_MAX);
  const rows = [...bad, ...shown, ...skipped].map(c => c.executed
    ? `<tr>
        <td><span class="verif-name">${esc(verifName(c.name))}</span>
          ${c.subject ? `<span class="verif-sub">${esc(c.subject)}</span>` : ""}</td>
        <td class="verif-val">${esc(verifVal(c.engine_value))}</td>
        <td class="verif-val">${esc(verifVal(c.reference_value))}
          <span class="verif-sub">${esc(verifRef(c.reference) || verifSelf(c.reference))}</span></td>
        <td>${c.agree ? `<span class="verif-y">uyumlu</span>` : `<span class="verif-n">UYUMSUZ</span>`}
          <span class="verif-sub">kabul payı: ${esc(verifTol(c.tolerance))}</span></td>
      </tr>`
    : `<tr class="verif-skip">
        <td><span class="verif-name">${esc(verifName(c.name))}</span></td>
        <td colspan="2">${esc(verifWhy(c.reason))}
          ${c.reason ? `<span class="verif-sub">${esc(c.reason)}</span>` : ""}</td>
        <td>çalıştırılmadı</td>
      </tr>`).join("");
  return { rows, hidden: good.length - shown.length };
}
/* the strip says the verdict in one word; EV_TR's longer wording stays for the full card in evidenceBlock */
const STRIP_TR = { "cross-checked": ["st-done", "uyumlu"], disagreement: ["st-failed", "UYUMSUZ"],
  "reference-only": ["st-preview", "ikinci kontrol yok"], "not-run": ["st-unsupported", "çalıştırılmadı"] };
/* the one-line sentence: what was recomputed, by what, and what was left out — no adjectives */
function verifOneLine(v) {
  const ran = v.checks.filter(c => c.executed), skipped = v.checks.length - ran.length;
  const ext = ran.filter(c => verifRef(c.reference));            // checked by an outside implementation
  const own = ran.length - ext.length;                            // checked against the input itself
  const refs = [...new Set(ext.map(c => verifRef(c.reference)))].join(", ");
  const left = skipped ? ` · ${skipped} çalıştırılmadı` : "";
  const self = own ? ` · ${own} değer girdiyle tutarlı` : "";
  if (v.status === "cross-checked") return ext.length
    ? `${ext.length} değer ${esc(refs)} ile bağımsız olarak doğrulandı${self}${left}`
    : `${ran.length} değer girdiyle tutarlı — bu çalışmada ikinci uygulama çalışmadı${left}`;
  if (v.status === "disagreement") return `en az bir değer uyuşmadı — sonucu kullanmadan önce bakın`;
  if (v.status === "reference-only") return `ikinci bağımsız hesap yapılmadı; değerler yalnızca referans motordan`;
  return `çalışma tamamlanmadığı için kontrol yapılmadı`;
}
function verifStrip(jobId, ev, evErr) {
  if (!ev) return evErr ? `<p class="muted verifs-none">Kanıt kaydı oluşturulamadı: ${esc(evErr)}</p>` : "";
  const v = ev.verification, st = STRIP_TR[v.status] || ["", v.status], loud = v.status === "disagreement";
  const { rows, hidden } = verifRows(v);
  const dl = jobId ? `<a class="btn ghost sm" href="/api/jobs/${esc(encodeURIComponent(jobId))}/evidence" download>Kanıt kartı (JSON)</a>` : "";
  return `<details class="verifs${loud ? " verifs-bad" : ""}"${loud ? " open" : ""}>
    <summary><span class="chip ${st[0]}">${st[1]}</span>
      <span class="verifs-line">${verifOneLine(v)}</span>
      <span class="verifs-more">ayrıntı</span></summary>
    ${rows ? `<div class="verif-wrap"><table class="verif-tbl">
      <thead><tr><th>Değer</th><th>LocalBench</th><th>Bağımsız referans</th><th>Sonuç</th></tr></thead>
      <tbody>${rows}${hidden > 0 ? `<tr class="verif-more"><td colspan="4">
        ve ${hidden} değer daha — hepsi uyumlu. Tam liste kanıt kartının JSON dosyasında.</td></tr>` : ""}</tbody></table></div>` : ""}
    <div class="verifs-foot">${dl}
      <details class="verif-det"><summary>Girdi, parametreler ve sınırlılıklar</summary>
        <dl class="kv"><dt>Araç</dt><dd>${esc(ev.tool.id)} · ${esc(ev.tool.engine)}</dd>
          <dt>Girdi</dt><dd class="mono">${Object.entries(ev.input).map(([k, x]) =>
            `${esc(k)}: ${esc((x.sha256 || "").slice(0, 16))}… ${x.records != null
              ? `(${esc(x.records)} kayıt, ${esc(x.residues)} harf)` : `(${esc(x.bytes)} bayt)`}`).join("<br>")}</dd>
          <dt>Parametreler</dt><dd class="mono">${esc(JSON.stringify(ev.parameters))}</dd>
          <dt>Sürüm doğrulaması</dt><dd>${esc(v.release_validation.description)} — bu çalıştırmayı değil, yazılım sürümünü doğrular.</dd>
          ${ev.limitations.length ? `<dt>Sınırlılıklar</dt><dd><ul>${ev.limitations.map(x => `<li>${esc(x)}</li>`).join("")}</ul></dd>` : ""}
          ${ev.unknowns.length ? `<dt>Bilinmeyenler</dt><dd>${ev.unknowns.map(esc).join("<br>")}</dd>` : ""}
          <dt>Kaynak</dt><dd>${ev.provenance.sources.map(esc).join("<br>")}</dd></dl></details>
      <span class="verif-id">${esc(ev.evidence_id)}</span></div>
  </details>`;
}
