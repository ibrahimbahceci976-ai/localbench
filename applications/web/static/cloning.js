/* LocalBench — restriction-ligation cloning planner view ("Klonlama").

   Who computes what:
     - Every fragment, product, junction, regenerated site and risk comes from the engine (native.ligation)
       through the normal job API, so each line on screen has a job record and an evidence record behind it.
       This module never cuts a sequence, never matches an overhang and never decides what can ligate; it
       builds the two FASTA inputs from the text boxes and displays what the job returned.
     - The enzyme list and its 20-enzyme ceiling come from /api/native/enzymes (digest.js already fetches and
       caches the same catalogue; dgParseEnzymes is reused so the two panels cannot drift apart).
     - "Mümkün" on this screen always means "the ends match", never "it will work at the bench": efficiency,
       methylation, star activity and transformation are not modelled. The limits are listed under the panel
       and come from the engine's own limitation list (engine/localbench/evidence.py).

   Junction windows: the engine returns `window` as "<tail>|<head>", 12 bases either side of the ligation
   point, and `regenerates` as the enzymes whose site the rebuilt window reads again. This module only splits
   on the "|" and marks the site; it does not search for a site itself.

   Pure helpers (clFasta, clName, clSummary, clOrient, clWindowParts, clProductRows, clRiskText, clReady)
   are tested in node: tests/test_cloning_panel.py. */

const CL_KEY = "localbench-cloning-v1";
const CL_SETTING_KEYS = ["enzymes", "vector_circular", "insert_circular", "dephosphorylated", "allow_blunt"];
const CL = Object.assign({ vector: "", insert: "", enzymes: "EcoRI,HindIII", vector_circular: true,
  insert_circular: false, dephosphorylated: true, allow_blunt: false },
  (() => {
    try {
      const raw = JSON.parse(localStorage.getItem(CL_KEY)) || {};
      const safe = {};
      for (const k of CL_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
      return safe;
    } catch (e) { return {}; }
  })());
// not persisted
const CLX = { busy: false, err: null, res: null, job: null, key: "", enzymes: null, fetching: false, ex: null };

const CL_MAX_ENZYMES = 20;                    // mirrors restriction.MAX_ENZYMES (pinned by the test suite)
const CL_LIMITS = [
  "Bir ürün tam olarak bir vektör parçası ve bir insert parçasıdır. Kısmi sindirim, üç parçalı ligasyon, " +
    "Gibson/HiFi ve Golden Gate kurgusu ile PCR ile eklenen uçlar bu ekranda planlanmaz.",
  "“Mümkün” demek, iki ucun birbirine oturduğu demektir; ligasyonun tutacağı demek değildir. Molar oran, " +
    "ligaz, süre, insert:vektör dengesi ve transformasyon verimi modellenmez.",
  "Kör uç ligasyonu varsayılan olarak kapalıdır: yönsüzdür ve yapışkan uca göre çok daha verimsizdir.",
  "Metilasyon (Dam/Dcm/CpG), star aktivitesi, tampon uyumu ve ısıl inaktivasyon modellenmez: gerçek bir " +
    "konakta kapanmış bir site burada yine de kesilir. Fosfataz tam etkili sayılır; gerçekte bu bir azaltmadır.",
  "Ürünler, pydna kurulu olduğunda çalışma zamanında pydna restriction_ligation_assembly ile yeniden kurulup " +
    "karşılaştırılır; kesim yerleri Biopython ile doğrulanmış native.restriction'dan gelir.",
];
const CL_RISK = {
  "vector religation": "Vektörün kendi üzerine kapanması (boş vektör zemini)",
  "vector reassembly": "Kesilip çıkan vektör parçasının geri girmesi",
  "insert self-circle / tandem": "Insert'in kendi üzerine halkalanması veya art arda dizilmesi",
  "non-directional": "Yönsüz klonlama: insert iki yönde de girer",
};

function clSave() {
  try {
    // Only preferences go to localStorage; pasted DNA sequences stay in memory for this visit only (privacy rule).
    localStorage.setItem(CL_KEY, JSON.stringify({ enzymes: CL.enzymes,
      vector_circular: CL.vector_circular, insert_circular: CL.insert_circular,
      dephosphorylated: CL.dephosphorylated, allow_blunt: CL.allow_blunt }));
  } catch (e) { /* storage full: the panel still works for this visit */ }
}

/* ---------------------------------------------------------------- pure helpers */
function clNum(v) { return String(v == null ? "" : v).replace(".", ","); }
function clName(text, fallback) {
  const first = String(text == null ? "" : text).trim().split(/\r?\n/)[0] || "";
  if (!first.startsWith(">")) return fallback;
  return first.slice(1).trim().split(/\s+/)[0] || fallback;
}
/* Plain DNA becomes a FASTA record; pasted FASTA is kept as typed (the engine parses both). */
function clFasta(text, fallback) {
  const t = String(text == null ? "" : text).trim();
  if (!t) return "";
  if (t.startsWith(">")) return t.replace(/\r\n/g, "\n").trim() + "\n";
  return ">" + fallback + "\n" + t.replace(/\s+/g, "").toUpperCase() + "\n";
}
function clReady(state) {
  const s = state || CL;
  return !!(clFasta(s.vector, "v") && clFasta(s.insert, "i") && String(s.enzymes || "").trim());
}
function clOrient(p) {
  if (!p) return "";
  const dir = p.directional ? "yönlü" : "iki yönde de olur";
  return `${p.orientation === "-" ? "ters (−)" : "düz (+)"} · ${dir}`;
}
function clSummary(res) {
  if (!res) return "";
  const v = res.vector || {}, i = res.insert || {};
  const parts = [`${res.n_products} dairesel ürün`,
    `vektör ${v.length} bp (${v.circular ? "dairesel" : "doğrusal"}, ${v.n_cuts} kesim)`,
    `insert ${i.length} bp (${i.n_cuts} kesim)`,
    `enzimler ${(res.enzymes || []).join(" + ")}`];
  if (res.recommended) {
    const best = (res.products || []).find(p => p.id === res.recommended);
    if (best) parts.splice(1, 0, `önerilen ${best.id}: ${best.length} bp`);
  }
  if (res.dephosphorylated) parts.push("vektör fosfatazlanmış");
  if (res.allow_blunt) parts.push("kör uç açık");
  return parts.join(" · ");
}
/* "<tail>|<head>" -> the two halves plus the site the engine says is rebuilt across the join. */
function clWindowParts(j) {
  const raw = String((j && j.window) || "");
  const cut = raw.indexOf("|");
  const left = cut < 0 ? raw : raw.slice(0, cut), right = cut < 0 ? "" : raw.slice(cut + 1);
  return { left, right, regenerates: (j && j.regenerates) || [] };
}
function clProductRows(res) {
  return ((res && res.products) || []).map(p => {
    const j = p.junctions || [];
    return { id: p.id, length: p.length, backbone: `${p.backbone} (${p.backbone_bp} bp)`,
      insert: `${p.insert} (${p.insert_bp} bp)`, orientation: clOrient(p),
      recommended: !!(res && res.recommended === p.id), blunt: !!p.blunt,
      junctions: j.map(x => ({ side: x.side === "vector -> insert" ? "vektör → insert" : "insert → vektör",
        enzymes: [x.upstream_enzyme, x.downstream_enzyme].filter(Boolean).join(" / "),
        overhang: x.overhang_seq || "kör uç", parts: clWindowParts(x) })) };
  });
}
function clRiskText(r) {
  if (!r) return "";
  const head = CL_RISK[r.kind] || r.kind;
  const state = r.active ? "etkin" : (r.suppressed_by ? `bastırılmış: ${r.suppressed_by}` : "etkin değil");
  return `${head} — ${state}`;
}

/* ---------------------------------------------------------------- run (engine does the science) */
async function clLoadCatalogue() {
  if (CLX.enzymes || CLX.fetching) return;
  CLX.fetching = true;
  try { CLX.enzymes = await api("/api/native/enzymes"); }
  catch (e) { CLX.enzymes = null; }                 // the server still validates; the panel just cannot pre-check
  finally { CLX.fetching = false; if (S.view === "cloning") renderCloning(); }
}
async function clLoadExample() {
  try {
    CLX.ex = CLX.ex || await api("/api/native/examples");
    const ex = (CLX.ex["native.ligation"] || {}).directional;
    if (!ex) throw new Error("örnek bulunamadı");
    CL.vector = ex.inputs.vector; CL.insert = ex.inputs.insert;
    CL.enzymes = ex.params.enzymes; CL.vector_circular = !!ex.params.vector_circular;
    CL.insert_circular = !!ex.params.insert_circular; CL.dephosphorylated = !!ex.params.dephosphorylated;
    CL.allow_blunt = !!ex.params.allow_blunt;
    CLX.err = null; clSave();
  } catch (e) { CLX.err = { message: "Örnek yüklenemedi: " + e.message, field: null }; }
  if (S.view === "cloning") renderCloning();
}
function clEnzymeCheck() {
  const known = CLX.enzymes ? (CLX.enzymes.enzymes || []).map(e => e.name) : null;
  if (typeof dgParseEnzymes === "function") return dgParseEnzymes(CL.enzymes, known);
  const names = String(CL.enzymes || "").split(/[,\s;]+/).filter(Boolean);
  return { names, unknown: [], tooMany: names.length > CL_MAX_ENZYMES };
}
async function clRun() {
  if (CLX.busy) return;
  const vector = clFasta(CL.vector, "vektor"), insert = clFasta(CL.insert, "insert");
  if (!vector || !insert) {
    CLX.err = { message: "Vektör ve insert dizilerinin ikisi de gerekli.", field: vector ? "insert" : "vector" };
    CLX.res = null; CLX.ev = null; CLX.evErr = null; CLX.job = null; CLX.key = ""; renderCloning(); return;
  }
  const enz = clEnzymeCheck();
  if (enz.unknown.length || enz.tooMany || !enz.names.length) {
    CLX.err = { field: "enzymes", message: !enz.names.length ? "En az bir enzim seçin."
      : enz.tooMany ? `En fazla ${CL_MAX_ENZYMES} enzim seçilebilir.`
        : `Katalogda olmayan enzim: ${enz.unknown.join(", ")}` };
    renderCloning(); return;
  }
  CLX.busy = true; CLX.err = null;
  renderCloning();
  const params = { enzymes: enz.names.join(","), vector_circular: !!CL.vector_circular,
    insert_circular: !!CL.insert_circular, dephosphorylated: !!CL.dephosphorylated,
    allow_blunt: !!CL.allow_blunt };
  const body = { tool: "native.ligation", mode: S.mode, params, inputs: { vector, insert } };
  try {
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(trMsg(posted.error || r.statusText)), { field: posted.field || null });
    let j = posted;
    for (let i = 0; i < 400 && (j.status === "queued" || j.status === "running"); i++) {
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + posted.id);
    }
    if (j.status !== "done") {
      throw Object.assign(new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null });
    }
    CLX.res = j.results;
    CLX.ev = j.evidence || null;
    CLX.evErr = j.evidence_error || null; CLX.job = j.id; CLX.key = vector + "\u0000" + insert + "\u0000" + JSON.stringify(params);
    CLX.err = null;
  } catch (e) {
    CLX.res = null; CLX.ev = null; CLX.evErr = null; CLX.job = null; CLX.key = "";
    CLX.err = { message: e.message, field: e.field || null };
  } finally {
    CLX.busy = false;
    if (S.view === "cloning") renderCloning();
  }
}

/* ---------------------------------------------------------------- view */
function clCurrentKey() {
  return clFasta(CL.vector, "vektor") + "\u0000" + clFasta(CL.insert, "insert") + "\u0000"
    + JSON.stringify({ enzymes: clEnzymeCheck().names.join(","), vector_circular: !!CL.vector_circular,
      insert_circular: !!CL.insert_circular, dephosphorylated: !!CL.dephosphorylated,
      allow_blunt: !!CL.allow_blunt });
}
function clJunctionHtml(jx) {
  return `<div class="cl-j">
    <div class="cl-j-head"><b>${esc(jx.side)}</b> <span class="muted">${esc(jx.enzymes)}</span>
      <span class="chip">${esc(jx.overhang)}</span>
      ${jx.parts.regenerates.length ? `<span class="chip ok" title="birleşme noktası siteyi yeniden oluşturuyor">${esc(jx.parts.regenerates.join(", "))} yeniden oluşuyor</span>` : ""}</div>
    <div class="mono cl-win"><span>${esc(jx.parts.left)}</span><i aria-label="birleşme noktası">▸</i><span>${esc(jx.parts.right)}</span></div>
  </div>`;
}
function clProductHtml(row) {
  return `<article class="cl-prod${row.recommended ? " best" : ""}">
    <header><b>${esc(row.id)}</b> <span class="cl-bp">${esc(clNum(row.length))} bp</span>
      ${row.recommended ? `<span class="chip ok">önerilen</span>` : ""}
      ${row.blunt ? `<span class="chip warn">kör uç</span>` : ""}
      <span class="sp"></span><span class="muted">${esc(row.orientation)}</span></header>
    <p class="muted cl-parts">İskelet ${esc(row.backbone)} + insert ${esc(row.insert)}</p>
    ${row.junctions.map(clJunctionHtml).join("")}
  </article>`;
}
function clFragmentTable(sum, title) {
  if (!sum) return "";
  const sizes = (sum.fragment_sizes || []).map(n => `${clNum(n)} bp`).join(" · ");
  return `<p class="cl-frag"><b>${esc(title)}</b> ${esc(sum.length)} bp ·
    ${esc(sum.n_cuts)} kesim · ${esc(sum.n_fragments)} parça <span class="mono">${esc(sizes)}</span></p>`;
}
function renderCloning() {
  const el = $("#cloning"); if (!el) return;
  if (!CLX.enzymes && !CLX.fetching) clLoadCatalogue();
  const res = CLX.res, enz = clEnzymeCheck();
  const stale = !!(res && CLX.key && CLX.key !== clCurrentKey());
  const errField = f => (CLX.err && CLX.err.field === f ? " bad" : "");
  const rows = clProductRows(res);
  let body = "";
  if (res) {
    body = `<p class="dg-sum">${esc(clSummary(res))}</p>
      ${stale ? `<div class="warns" role="status">Gösterilen sonuç önceki girdiye ait; güncellemek için yeniden
        “Klonlamayı planla”ya basın.</div>` : ""}
      ${verifStrip(CLX.job, CLX.ev, CLX.evErr)}
      ${clFragmentTable(res.vector, "Vektör sindirimi:")}${clFragmentTable(res.insert, "Insert sindirimi:")}
      ${rows.length ? `<div class="cl-prods">${rows.map(clProductHtml).join("")}</div>`
    : `<div class="empty">Bu enzimlerle dairesel ürün kurulamıyor. Nedeni aşağıdaki uyarılarda yazıyor.</div>`}
      ${(res.risks || []).length ? `<section class="cl-risks" aria-label="Yan reaksiyonlar"><h4>Yan reaksiyonlar</h4>
        <ul>${res.risks.map(r => `<li class="${r.active ? "on" : "off"}"><b>${esc(clRiskText(r))}</b>
          <span class="muted">${esc(r.detail || "")}</span></li>`).join("")}</ul></section>` : ""}
      ${(res.warnings || []).length ? `<div class="warns" role="status"><ul>
        ${res.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join("")}</ul></div>` : ""}
      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${esc(CLX.job)}/export/csv" download>Ürün tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${esc(CLX.job)}/export/json" download>Sonuç (JSON)</a>
        ${(res.products || []).some(p => !p.sequence_omitted) ? `<a class="btn ghost sm" href="/api/jobs/${esc(CLX.job)}/file/products.fasta" download>Ürün dizileri (FASTA)</a>` : ""}
        <a class="btn ghost sm" href="/api/jobs/${esc(CLX.job)}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${esc(CLX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Vektör ve insert dizilerini yapıştırın, enzimleri yazın ve planı çalıştırın. Motor
      hangi parçaların birleşebileceğini, insert'in hangi yönde gireceğini, birleşme noktalarının siteyi yeniden
      oluşturup oluşturmadığını ve hangi yan reaksiyonların beklendiğini raporlar. Denemek için sentetik örneği
      yükleyebilirsiniz.</p>`;
  }
  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Kesim–ligasyon klonlaması planla</h2>
    <p class="nt-lead"><b>Vektör ve insert aynı enzimlerle kesilir; uyumlu uçlar eşleşirse dairesel ürün kurulur.</b>
      Hesabın tamamı bu bilgisayarda, motor tarafında yapılır.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Girdiler ve ayarlar">
        <label class="dg-f">Vektör (FASTA veya düz DNA)
          <textarea id="cl-vector" class="in mono cl-in${errField("vector")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder=">vektor&#10;GAATTC…">${esc(CL.vector)}</textarea></label>
        <label class="dg-f">Insert (FASTA veya düz DNA)
          <textarea id="cl-insert" class="in mono cl-in${errField("insert")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder=">insert&#10;GAATTC…">${esc(CL.insert)}</textarea></label>
        <label class="dg-f">Enzimler (virgülle)
          <input id="cl-enz" class="in mono${errField("enzymes")}" value="${esc(CL.enzymes)}" spellcheck="false"
            autocomplete="off"></label>
        <p class="muted cl-enzinfo">${CLX.enzymes
      ? `${esc(CLX.enzymes.enzymes.length)} enzim katalogda · sindirim başına en fazla ${esc(CLX.enzymes.max_per_digest)}`
      : "Enzim kataloğu yükleniyor…"}${enz.unknown.length ? ` · <span class="err-t">bilinmeyen: ${esc(enz.unknown.join(", "))}</span>` : ""}</p>
        <div class="cl-switches">
          <label><input type="checkbox" id="cl-vc" ${CL.vector_circular ? "checked" : ""}> Vektör dairesel (plazmit)</label>
          <label><input type="checkbox" id="cl-ic" ${CL.insert_circular ? "checked" : ""}> Insert dairesel</label>
          <label><input type="checkbox" id="cl-dp" ${CL.dephosphorylated ? "checked" : ""}> Vektör fosfatazlanmış</label>
          <label><input type="checkbox" id="cl-ab" ${CL.allow_blunt ? "checked" : ""}> Kör uç ligasyonuna izin ver</label>
        </div>
        <div class="dg-form pr-bar">
          <button class="btn primary" id="cl-run" ${CLX.busy || !clReady() ? "disabled" : ""}>${CLX.busy ? "Planlanıyor…" : "Klonlamayı planla"}</button>
          <button class="btn ghost sm" id="cl-ex">Sentetik örneği yükle</button>
        </div>
        ${CLX.err ? `<div class="warns err" role="alert">${esc(CLX.err.message)}</div>` : ""}
      </section>
      <section class="nt-out" aria-live="polite"><div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar</summary>
          <ul class="pm-lims">${CL_LIMITS.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>
      </section>
    </div>
  </div>`;
  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  on("#cl-vector", "oninput", e => { CL.vector = e.target.value; clSave(); clRunStatus(); });
  on("#cl-insert", "oninput", e => { CL.insert = e.target.value; clSave(); clRunStatus(); });
  on("#cl-enz", "oninput", e => { CL.enzymes = e.target.value; clSave(); clRunStatus(); });
  on("#cl-vc", "onchange", e => { CL.vector_circular = e.target.checked; clSave(); renderCloning(); });
  on("#cl-ic", "onchange", e => { CL.insert_circular = e.target.checked; clSave(); renderCloning(); });
  on("#cl-dp", "onchange", e => { CL.dephosphorylated = e.target.checked; clSave(); renderCloning(); });
  on("#cl-ab", "onchange", e => { CL.allow_blunt = e.target.checked; clSave(); renderCloning(); });
  on("#cl-run", "onclick", () => clRun());
  on("#cl-ex", "onclick", () => clLoadExample());
}
function clRunStatus() {
  const run = $("#cl-run");
  if (run) run.disabled = CLX.busy || !clReady();
}
