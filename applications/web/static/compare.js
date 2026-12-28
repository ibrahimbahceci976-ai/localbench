/* LocalBench "Karşılaştır" view: same input, two engines, tolerance table.

   What this module does — and does not do:
     - It reads finished jobs (GET /api/jobs, /api/jobs/<id>) and shows the independent second-engine checks
       that were recorded in the job's localbench.evidence record. Nothing is recomputed or rounded here.
     - Quick-run buttons execute the existing synthetic examples (native.primer, native.orf, native.superpose)
       through the normal POST /api/jobs path; the runtime Biopython cross-check then fills the tolerance table.
     - Every job has a one-click standalone HTML run report at /api/jobs/<id>/report (inline) and
       /api/jobs/<id>/report?download=1 (attachment).
   Pure helpers (cmpFmt, cmpStatus, cmpCheckRow, cmpSummary, cmpJobLabel) are tested in tests/test_compare_panel.py. */

const CMP_JST = { queued: "kuyrukta", running: "çalışıyor", done: "tamamlandı", failed: "başarısız", cancelled: "iptal edildi" };
const CMP_STATUS = {
  "cross-checked": { cls: "ok", label: "Bağımsız ikinci motorla doğrulandı (cross-checked)",
    note: "Bağımsız ikinci motor aynı girdi üzerinde bu süreçte çalıştı ve tüm yürütülen denetimler belirtilen tolerans içinde uyuştu." },
  "disagreement": { cls: "bad", label: "İkinci motorla uyuşmazlık (disagreement)",
    note: "Bağımsız ikinci motor çalıştı ancak en az bir denetim belirtilen toleransın dışında kaldı; sonuç doğrulanmış sayılmaz." },
  "reference-only": { cls: "warn", label: "Yalnız referans motor (reference-only)",
    note: "Referans motor çalıştı; bu sonuç için bağımsız ikinci bir motor aynı süreçte çalışmadı." },
  "not-run": { cls: "muted", label: "Doğrulama çalışmadı (not-run)",
    note: "Bu iş için hiçbir doğrulama çalışmadı; sonuç yalnız kayıt olarak durur." }
};
const CMP_EXAMPLES = [
  { tool: "native.primer", key: "pair", label: "Primer Tm · Biopython Tm_NN", hint: "Sentetik 20 nt'lik çift; Tm ve ΔTm" },
  { tool: "native.orf", key: "demo", label: "ORF çevirisi · Biopython Seq.translate", hint: "Sentetik 285 nt; 94 aa ORF" },
  { tool: "native.superpose", key: "dimer", label: "Süperpozisyon · Biopython SVD", hint: "Sentetik dimer; B → A RMSD" }
];
const CMP = { selected: null, jobs: [], job: null, examples: null, loading: false, err: null, busy: null, pollT: null };

/* ---------------------------------------------------------------- pure helpers */
function cmpFmt(v) {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "number") return isFinite(v) ? String(v).replace(".", ",") : String(v);
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
function cmpStatus(status) {
  const s = CMP_STATUS[status];
  return s ? Object.assign({ status: status }, s)
           : { status: status || "—", cls: "muted", label: String(status || "bilinmiyor"), note: "Tanınmayan doğrulama durumu." };
}
function cmpJobStatus(status) { return CMP_JST[status] || String(status || ""); }
function cmpCheckRow(c) {
  c = c || {};
  const executed = !!c.executed, agree = !!c.agree;
  return {
    name: String(c.name == null ? "" : c.name), subject: String(c.subject == null || c.subject === "" ? "—" : c.subject),
    engine: cmpFmt(c.engine_value), reference_value: cmpFmt(c.reference_value),
    reference: String(c.reference == null || c.reference === "" ? "—" : c.reference),
    tolerance: c.tolerance == null || c.tolerance === "" ? "—" : String(c.tolerance),
    difference: cmpFmt(c.difference), executed: executed, agree: executed ? agree : null,
    verdict: executed ? (agree ? "uyuştu" : "ayrıldı") : "çalışmadı",
    cls: executed ? (agree ? "ok" : "bad") : "warn", reason: String(c.reason || "")
  };
}
function cmpSummary(evidence) {
  const ver = (evidence && evidence.verification) || {}, checks = ver.checks || [];
  const st = cmpStatus(ver.status || "not-run");
  const rows = checks.map(cmpCheckRow);
  const executed = rows.filter(r => r.executed);
  const agreed = executed.filter(r => r.agree === true);
  return { status: st.status, cls: st.cls, label: st.label, note: st.note, total: rows.length,
    executed: executed.length, agreed: agreed.length, disagreed: executed.length - agreed.length,
    not_run: rows.length - executed.length, rows: rows,
    evidence_id: (evidence && evidence.evidence_id) || null,
    release: ver.release_validation || null };
}
function cmpJobLabel(j) {
  if (!j) return "";
  return `${j.tool || "?"} · ${cmpJobStatus(j.status)} · ${j.id || "?"}`;
}

/* ---------------------------------------------------------------- data loading */
async function cmpLoadJob(id, quiet) {
  clearTimeout(CMP.pollT);
  CMP.selected = id;
  if (!quiet) { CMP.job = null; CMP.loading = true; CMP.err = null; if (S.view === "compare") renderCompare(); }
  try {
    const j = await api("/api/jobs/" + encodeURIComponent(id));
    CMP.job = j; CMP.loading = false;
    if (j.status === "queued" || j.status === "running") {
      CMP.pollT = setTimeout(() => { if (CMP.selected === id && S.view === "compare") cmpLoadJob(id, true); }, 400);
    } else {
      if (!j.evidence && j.status !== "cancelled") {
        try { j.evidence = await api("/api/jobs/" + encodeURIComponent(id) + "/evidence"); }
        catch (e) { j.evidence_error = e.message || String(e); }
      }
      try { CMP.jobs = await api("/api/jobs"); } catch (e) { /* list refresh is optional */ }
    }
  } catch (e) { CMP.job = null; CMP.loading = false; CMP.err = e.message || String(e); }
  if (S.view === "compare") renderCompare();
}
async function cmpLoadJobs(quiet) {
  if (!quiet) { CMP.loading = true; CMP.err = null; if (S.view === "compare") renderCompare(); }
  try {
    CMP.jobs = await api("/api/jobs");
    if (!CMP.selected || !CMP.jobs.some(j => j.id === CMP.selected)) CMP.selected = CMP.jobs.length ? CMP.jobs[0].id : null;
    if (CMP.selected) { await cmpLoadJob(CMP.selected, quiet); return; }
    CMP.job = null; CMP.loading = false;
  } catch (e) { CMP.loading = false; CMP.err = e.message || String(e); }
  if (S.view === "compare") renderCompare();
}
async function cmpRunExample(tool, key) {
  if (CMP.busy) return;
  CMP.busy = tool + ":" + key; CMP.err = null; if (S.view === "compare") renderCompare();
  try {
    if (!CMP.examples) CMP.examples = await api("/api/native/examples");
    const ex = (CMP.examples || {})[tool] && CMP.examples[tool][key];
    if (!ex) throw new Error("Örnek bulunamadı: " + tool + "/" + key);
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tool: tool, mode: S.mode, params: ex.params || {}, inputs: ex.inputs || {} }) });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(trMsg(posted.error || r.statusText));
    let j = posted;
    for (let i = 0; i < 750 && (j.status === "queued" || j.status === "running"); i++) {
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    CMP.job = j; CMP.selected = posted.id; CMP.loading = false;
    try { CMP.jobs = await api("/api/jobs"); } catch (e) { /* list refresh is optional */ }
  } catch (e) { CMP.err = e.message || String(e); }
  CMP.busy = null; if (S.view === "compare") renderCompare();
}

/* ---------------------------------------------------------------- view */
function renderCompare() {
  const el = $("#compare"); if (!el) return;
  const job = CMP.job, ev = (job && job.evidence) || null, sum = cmpSummary(ev || {});
  const opts = CMP.jobs.length
    ? CMP.jobs.map(j => `<option value="${esc(j.id)}" ${j.id === CMP.selected ? "selected" : ""}>${esc(cmpJobLabel(j))}</option>`).join("")
    : `<option value="">Henüz iş kaydı yok</option>`;
  const quick = CMP_EXAMPLES.map(x => {
    const id = x.tool + ":" + x.key, on = CMP.busy === id;
    return `<button class="btn sm cmp-ex" data-cmp-run="${esc(id)}" ${CMP.busy ? "disabled" : ""} title="${esc(x.hint)}">${on ? "Çalışıyor…" : esc(x.label)}</button>`;
  }).join("");

  let out = `<div class="cmp-page">
    <section class="rcard cmp-head">
      <div class="cmp-headrow"><div><h2>Karşılaştır</h2>
        <p class="muted">Aynı girdi, iki motor: iş kaydındaki LocalBench sonucu ile bağımsız ikinci motorun (Biopython)
        aynı girdi ve koşullar üzerindeki sonucu; tolerans, fark ve karar kanıt kaydından okunur. Bu sekme bilimsel
        değer hesaplamaz.</p></div>
        <button class="btn ghost sm" id="cmp-refresh">İşleri yenile</button></div>
      <div class="cmp-quick"><span class="label">Hızlı karşılaştırmalı örnek</span>${quick}</div>
      <p class="small muted">Hızlı örnekler sentetik veriyi normal iş API'siyle (<code>POST /api/jobs</code>) koşturur;
      tamamlanınca kanıt kaydındaki iki motor denetimi aşağıdaki tabloya gelir.</p>
    </section>
    ${CMP.err ? `<div class="warns err" role="alert">${esc(CMP.err)}</div>` : ""}
    <section class="rcard cmp-pick">
      <label class="dg-f cmp-sel">İş kaydı
        <select id="cmp-job" class="in">${opts}</select></label>
      <span class="muted small">Son 50 iş · seçili işin kanıt kaydı görüntülenir</span>
    </section>`;

  if (CMP.loading && !job) {
    out += `<section class="rcard"><p class="muted">İş kaydı yükleniyor…</p></section>`;
  } else if (!job) {
    out += `<section class="rcard cmp-empty"><h3>Henüz karşılaştırılacak iş yok</h3>
      <p class="muted">Yukarıdaki hızlı örneklerden birini çalıştırın ya da Tezgâh / Harita / Yapı &amp; hizalama
      görünümlerinde bir araç koşturun; iş tamamlandığında burada seçilebilir.</p></section>`;
  } else {
    const liveJob = job.status === "queued" || job.status === "running";
    const reportUrl = `/api/jobs/${encodeURIComponent(job.id)}/report`;
    const statusLine = liveJob
      ? `<div class="statusbox muted"><strong>İş ${esc(cmpJobStatus(job.status))}…</strong> Sonuç ve kanıt kaydı hazır olduğunda tablo kendiliğinden güncellenir.</div>`
      : `<div class="statusbox ${esc(sum.cls)}" role="status"><strong>${esc(sum.label)}</strong> — ${esc(sum.note)}</div>`;
    out += `<section class="rcard cmp-job" data-job="${esc(job.id)}">
      <div class="cmp-jobhead">
        <div><h3>${esc(job.tool)}</h3>
          <p class="muted small">iş <span class="mono">${esc(job.id)}</span> · mod ${esc(job.mode || "—")} ·
          ${esc(job.status === "done" ? "tamamlandı" : cmpJobStatus(job.status))}${job.runtime_s != null ? ` · ${esc(cmpFmt(job.runtime_s))} s` : ""}${job.created ? ` · ${esc(job.created)}` : ""}</p></div>
        <div class="cmp-acts">
          <a class="btn sm primary" href="${reportUrl}" target="_blank" rel="noopener">Koşu raporu (HTML)</a>
          <a class="btn sm ghost" href="${reportUrl}?download=1" download>İndir</a>
          <a class="btn sm ghost" href="/api/jobs/${encodeURIComponent(job.id)}/evidence" download>Kanıt (JSON)</a>
        </div>
      </div>
      ${job.status === "failed" ? `<div class="warns err" role="alert">${esc(trMsg(job.error || "İş başarısız"))}${job.error_detail && job.error_detail.message && !job.error ? `: ${esc(job.error_detail.message)}` : ""}</div>` : ""}
      ${job.evidence_error ? `<div class="warns err" role="alert">Kanıt kaydı okunamadı: ${esc(job.evidence_error)}</div>` : ""}
      ${statusLine}`;
    if (!liveJob) {
      out += `<p class="cmp-count"><span class="badge ok">${sum.agreed} uyuştu</span> <span class="badge ${sum.disagreed ? "bad" : "muted"}">${sum.disagreed} ayrıldı</span> <span class="badge ${sum.not_run ? "warn" : "muted"}">${sum.not_run} çalışmadı</span> <span class="small muted">${sum.executed}/${sum.total} denetim yürütüldü${sum.evidence_id ? ` · kanıt ${esc(sum.evidence_id)}` : ""}</span></p>`;
      if (!ev) {
        out += `<p class="muted">Bu iş için kanıt kaydı bulunamadı.</p>`;
      } else {
        if (sum.rows.length) {
          out += `<div class="cmp-tabwrap"><table class="pv-tab pm-tbl cmp-tbl"><thead><tr>
            <th>Denetim</th><th>Konu</th><th>Motor değeri (LocalBench)</th><th>Referans değeri (ikinci motor)</th>
            <th>Tolerans</th><th>Fark</th><th>Sonuç</th></tr></thead><tbody>
            ${sum.rows.map(r => `<tr data-executed="${r.executed}"${r.executed ? ` data-agree="${r.agree}"` : ""}>
              <td><code>${esc(r.name)}</code></td><td>${esc(r.subject)}</td>
              <td class="mono cmp-num">${esc(r.engine)}</td>
              <td class="mono cmp-num">${esc(r.reference_value)}<div class="small muted cmp-ref">${esc(r.reference)}</div></td>
              <td>${esc(r.tolerance)}</td><td class="mono cmp-num">${esc(r.difference)}</td>
              <td><span class="badge ${esc(r.cls)}">${esc(r.verdict)}</span>${r.reason ? `<div class="small muted">${esc(r.reason)}</div>` : ""}</td></tr>`).join("")}
            </tbody></table></div>`;
        } else {
          out += `<p class="muted cmp-nocheck">Bu iş için bağımsız ikinci motor çalışmadı; karşılaştırılacak denetim kaydı yok (durum: ${esc(sum.label)}).</p>`;
        }
        if (sum.release) {
          out += `<p class="small muted">Sürüm doğrulaması (bu koşuya dahil değil, yalnız bağlam): ${esc(sum.release.suite || "—")} — ${esc(sum.release.description || "")} (${esc(sum.release.applies_to || "")}).</p>`;
        }
        const inputs = ev.input || {}, params = ev.parameters || {}, lims = ev.limitations || [], unk = ev.unknowns || [];
        const inRows = Object.keys(inputs).sort().map(n => `<tr><td><code>${esc(n)}</code></td><td class="mono">${esc((inputs[n] || {}).bytes)}</td><td class="mono cmp-hash">${esc((inputs[n] || {}).sha256 || "—")}</td></tr>`).join("");
        out += `<details class="cmp-same" open><summary>Aynı girdi ve koşullar</summary>
          <p class="small muted">İki motor da aşağıdaki girdi ve parametrelerle çalıştı; referans değeri motor sonucunun üzerine değil, ikinci motorun kendi hesabıdır.</p>
          ${inRows ? `<table class="pv-tab pm-tbl cmp-in"><thead><tr><th>Girdi</th><th>Bayt</th><th>SHA-256</th></tr></thead><tbody>${inRows}</tbody></table>` : `<p class="muted">Girdi özeti yok.</p>`}
          <div class="label">Parametreler</div><pre class="cmp-pre">${esc(JSON.stringify(params, null, 1))}</pre></details>`;
        if (lims.length) out += `<details class="cmp-lim" open><summary>Sınırlar (${lims.length})</summary><ul>${lims.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
        if (unk.length) out += `<details class="cmp-unk"><summary>Bilinmeyenler (${unk.length})</summary><ul>${unk.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
        out += `<p class="small muted cmp-foot">Tam sonuç, ham girdi/çıktı ve kaynaklar için tek tık <a href="${reportUrl}" target="_blank" rel="noopener">Koşu raporu (HTML)</a>.</p>`;
      }
    }
    out += `</section>`;
  }
  out += `</div>`;
  el.innerHTML = out;
  if ($("#cmp-refresh")) $("#cmp-refresh").onclick = () => { CMP.selected = null; cmpLoadJobs(false); };
  if ($("#cmp-job")) $("#cmp-job").onchange = e => { if (e.target.value) cmpLoadJob(e.target.value, false); };
  $$("[data-cmp-run]").forEach(b => b.onclick = () => {
    const [tool, key] = b.dataset.cmpRun.split(":");
    cmpRunExample(tool, key);
  });
}
