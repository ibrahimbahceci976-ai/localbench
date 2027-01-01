/* LocalBench primer Tm panel (lives inside the map view).

   Who computes what:
     - Every Tm, deltaH/deltaS, GC value and the pair Tm difference comes from the engine (native.primer) through
       the normal job API. This module only builds the FASTA input from two text boxes and displays the result.
     - Conditions are fixed to the tool defaults in the panel: 50 mM Na+, 25/25 nM strands (= 50 nM total),
       max pair Tm difference 5 C. The API accepts other values; the panel says which conditions were used.

   Pure helpers (prmBuildInput, prmSummary, prmPairVerdict, prmNum) are tested in node: tests/test_primer_panel.py. */
const PRM_KEY = "localbench-primer-v1";
/* A primer is somebody's data, so it stays out of lasting storage: the two boxes live in memory for this
   visit only and this panel keeps no preference worth saving. An earlier build wrote `fwd` and `rev` into
   PRM_KEY; that record is removed here, so a primer left by that build cannot survive this load.
   tests/test_primer_panel.py enforces this. */
const PRM = { fwd: "", rev: "" };
try { localStorage.removeItem(PRM_KEY); } catch (e) { /* no lasting storage: nothing to clear */ }
const PRMX = { busy: false, err: null, res: null, job: null, key: "" };

function prmSave() { /* nothing is persisted: see the privacy note above */ }

/* ---------------------------------------------------------------- pure helpers */
function prmNum(v, digits) {
  const n = Number(v);
  if (!isFinite(n)) return String(v == null ? "" : v);
  return n.toFixed(digits == null ? 2 : digits).replace(".", ",");
}
/* Plain sequences become FASTA records with readable names; pasted FASTA is kept as typed. */
function prmBuildInput(fwd, rev) {
  const out = [];
  const add = (text, fallback) => {
    const t = String(text == null ? "" : text).trim();
    if (!t) return;
    if (t.startsWith(">")) { out.push(t.replace(/\r\n/g, "\n").trim()); return; }
    out.push(">" + fallback + "\n" + t.replace(/\s+/g, "").toUpperCase());
  };
  add(fwd, "forward_primer");
  add(rev, "reverse_primer");
  return out.length ? out.join("\n") + "\n" : "";
}
function prmRole(role) {
  return role === "forward" ? "İleri" : role === "reverse" ? "Geri" : String(role || "");
}
function prmSummary(res) {
  if (!res) return "";
  const c = res.conditions || {};
  let s = `${res.n_primers} primer · ${prmNum(c.na_mm, 0)} mM Na⁺ · ${prmNum(c.dnac1_nm, 0)}/${prmNum(c.dnac2_nm, 0)} nM iplik`;
  if (res.pair) s += ` · ΔTm ${prmNum(res.pair.tm_diff_c)} °C (sınır ${prmNum(res.pair.max_tm_diff_c)} °C)`;
  if (c.selfcomp) s += " · kendine tümleyen düzeltme açık";
  return s;
}
function prmPairVerdict(pair) {
  if (!pair) return null;
  if (pair.within_tm_diff) {
    return { cls: "ok", text: `Tm uyumu sınır içinde: ΔTm ${prmNum(pair.tm_diff_c)} °C ≤ ${prmNum(pair.max_tm_diff_c)} °C` };
  }
  return { cls: "warn", text: `Tm farkı sınırı aşıyor: ΔTm ${prmNum(pair.tm_diff_c)} °C > ${prmNum(pair.max_tm_diff_c)} °C (uyarı)` };
}

/* ---------------------------------------------------------------- run (engine does the science) */
async function prmRun() {
  if (PRMX.busy) return;
  const text = prmBuildInput(PRM.fwd, PRM.rev);
  if (!text) {
    PRMX.err = { message: "En az bir primer dizisi girin (ileri primer zorunlu, geri primer isteğe bağlı).", field: "primers" };
    PRMX.res = null; PRMX.ev = null; PRMX.evErr = null; PRMX.job = null; PRMX.key = ""; renderPlasmid(); return;
  }
  PRMX.busy = true; PRMX.err = null;
  renderPlasmid();
  const body = { tool: "native.primer", mode: S.mode, params: {}, inputs: { primers: text } };
  try {
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(trMsg(posted.error || r.statusText)), { field: posted.field || null });
    let j = posted;
    for (let i = 0; i < 300 && (j.status === "queued" || j.status === "running"); i++) {
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + posted.id);
    }
    if (j.status !== "done") {
      throw Object.assign(new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null });
    }
    PRMX.res = j.results;
    PRMX.ev = j.evidence || null;
    PRMX.evErr = j.evidence_error || null; PRMX.job = j.id; PRMX.key = text; PRMX.err = null;
  } catch (e) {
    PRMX.res = null; PRMX.ev = null; PRMX.evErr = null; PRMX.job = null; PRMX.key = "";
    PRMX.err = { message: e.message, field: e.field || null };
  } finally {
    PRMX.busy = false;
    if (S.view === "map") renderPlasmid();
  }
}

/* ---------------------------------------------------------------- panel */
const PRM_LIMITS = [
  "Tm, çözeltide kusursuz bir DNA/DNA çifti için iki durumlu en-yakın-komşu modeliyle hesaplanır: Allawi ve " +
    "SantaLucia (1997) ile SantaLucia (1998) birleşik parametreleri (Biopython DNA_NN3) ve SantaLucia (1998) Na⁺ " +
    "entropi düzeltmesi. Yalnız monodeğerli Na⁺ modellenir; Mg²⁺, dNTP, K⁺ ve Tris hesaba katılmaz.",
  "Varsayılan koşullar 50 mM Na⁺ ve 25 + 25 nM ipliktir (toplam 50 nM oligo, Primer3 geleneği). Tm ancak tuz ve " +
    "derişim koşulları belirtilerek karşılaştırılabilir.",
  "Çift denetimi yalnız Tm farkını (ve GC/uzunluk farkını) karşılaştırır: hairpin, kendi kendine/çapraz dimer, 3' " +
    "uç tümleyenliği, amplikon boyu ve özgüllük değerlendirilmez. Uyum içinde olmak doğrulanmış bir PCR tahlili demek değildir.",
  "Uzunluk, GC ve homopolimer uyarıları öğüt niteliğindedir; geçti/kaldı kuralı değildir. Motor sonuçları çalışma " +
    "zamanında Biopython 1.85 Tm_NN ile 0,05 °C toleransla çapraz kontrol edilir."
];
function renderPrimer(d) {
  const el = $("#pm-primer"); if (!el) return;
  if (d && d.type === "protein") { el.innerHTML = ""; return; }
  const res = PRMX.res, c = (res && res.conditions) || {};
  const cur = prmBuildInput(PRM.fwd, PRM.rev), stale = !!(res && PRMX.key && PRMX.key !== cur);
  const errField = f => (PRMX.err && PRMX.err.field === f ? " bad" : "");
  let body = "";
  if (res) {
    const v = prmPairVerdict(res.pair);
    body = `<p class="dg-sum">${esc(prmSummary(res))}</p>
      ${stale ? `<div class="warns" role="status">Gösterilen sonuç önceki primer girdisine ait; güncellemek için
        yeniden "Tm hesapla"ya basın.</div>` : ""}
      ${v ? `<div class="pr-verdict ${v.cls}" role="status"><strong>${esc(v.text)}</strong>
        <div class="pr-meta">GC farkı ${prmNum(res.pair.gc_diff_percent, 1)} puan · uzunluk farkı
        ${prmNum(res.pair.length_diff_nt)} nt · Yalnız Tm uyumu; hairpin, homo/hetero dimer, 3' uç tümleyenliği\n        ve amplikon özgüllüğü değerlendirilmez.</div></div>` : ""}
      ${verifStrip(PRMX.job, PRMX.ev, PRMX.evErr)}
      <div class="pr-tabwrap"><table class="pv-tab pm-tbl pr-tbl"><thead><tr>
        <th>Primer</th><th>Rol</th><th>Uzunluk</th><th>GC %</th><th>Tm (°C)</th><th>ΔH (kcal/mol)</th>
        <th>ΔS (cal/mol·K)</th></tr></thead><tbody>
        ${res.primers.map(p => `<tr>
          <td><strong>${esc(p.name)}</strong><br><span class="mono pr-seq">${esc(p.sequence)}</span></td>
          <td>${esc(prmRole(p.role))}</td><td class="mono">${esc(p.length_nt)} nt</td>
          <td class="mono">${prmNum(p.gc_percent, 1)}</td><td class="mono"><strong>${prmNum(p.tm_c)}</strong></td>
          <td class="mono">${prmNum(p.delta_h_kcal, 1)}</td><td class="mono">${prmNum(p.delta_s_cal, 1)}</td></tr>`).join("")}
      </tbody></table></div>
      ${(res.warnings || []).length ? `<div class="warns" role="status"><ul>
        ${res.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join("")}</ul></div>` : ""}
      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${esc(PRMX.job)}/export/csv" download>Primer tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${esc(PRMX.job)}/export/json" download>Sonuç (JSON)</a>
        ${typeof whyOpen === "function" ? `<button class="btn ghost sm" id="pr-why">Neden?</button>` : ""}
        <span class="muted mono">iş ${esc(PRMX.job)}</span>
      </div>
      <p class="muted pr-model">Model: ${esc(c.nn_table || "")} · ${esc(c.salt_model || "")}</p>`;
  } else {
    body = `<p class="muted">İki primer (5'→3', ACGT) girin; motor Tm, GC ve ΔTm değerlerini hesaplar. Boş bırakılan geri
      primerle tek primer de hesaplanabilir. Deneme için sentetik örnek: ileri <span class="mono">GATCGATCGATGCATGCAGC</span>,
      geri <span class="mono">TATCGCGCTCTCGATATCGC</span>.</p>`;
  }
  el.innerHTML = `<section class="rcard primer" aria-label="Primer Tm ve çift uyumu">
    <div class="dg-head">
      <h3>Primer Tm ve çift uyumu</h3>
      <p class="muted">En-yakın-komşu Tm · Biopython 1.85 Tm_NN karşısında çalışma zamanı çapraz kontrolü</p>
    </div>
    <div class="pr-inputs">
      <label class="dg-f">İleri primer (5'→3')
        <textarea id="pr-fwd" class="in mono pr-in${errField("primers")}" rows="2" spellcheck="false" autocomplete="off"
          placeholder="Örn. GATCGATCGATGCATGCAGC">${esc(PRM.fwd)}</textarea></label>
      <label class="dg-f">Geri primer (5'→3', isteğe bağlı)
        <textarea id="pr-rev" class="in mono pr-in" rows="2" spellcheck="false" autocomplete="off"
          placeholder="Örn. TATCGCGCTCTCGATATCGC">${esc(PRM.rev)}</textarea></label>
    </div>
    <div class="dg-form pr-bar">
      <button class="btn" id="pr-run" ${PRMX.busy ? "disabled" : ""}>${PRMX.busy ? "Hesaplanıyor…" : "Tm hesapla"}</button>
      <span class="muted pr-cond">Varsayılan koşullar: 50 mM Na⁺ · 25/25 nM iplik · ΔTm sınırı 5 °C</span>
    </div>
    ${PRMX.err ? `<div class="warns err" role="alert">${esc(PRMX.err.message)}</div>` : ""}
    ${body}
    <details class="dg-lim"><summary>Sınırlar</summary>
      <ul class="pm-lims">${PRM_LIMITS.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>
  </section>`;
  if ($("#pr-fwd")) $("#pr-fwd").oninput = e => { PRM.fwd = e.target.value; prmSave(); };
  if ($("#pr-rev")) $("#pr-rev").oninput = e => { PRM.rev = e.target.value; prmSave(); };
  if ($("#pr-run")) $("#pr-run").onclick = () => prmRun();
  /* The explainer is optional: if why.js is not loaded the button is not drawn and the panel is unchanged. */
  if ($("#pr-why")) $("#pr-why").onclick = () => whyOpen(PRMX.job, "native.primer");
}
