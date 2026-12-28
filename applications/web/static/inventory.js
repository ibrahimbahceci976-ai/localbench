/* LocalBench yerel envanter görünümü (var/state.db üzerinde).
   Kayıtlı plazmit, primer, DNA/protein dizileri, dizili artefaktlar ve tamamlanmış iş girdileri:
     GET  /api/inventory                  listeleme, arama (?q=), tür filtresi (?kind=)
     GET  /api/inventory/<id>             kayıtlı öğenin tam dizisi + FASTA
     GET  /api/inventory/artifact/<id>    state.db artefakt dosyasından dizi
     GET  /api/inventory/job/<id>         tamamlanmış işin birincil girdi dizisi
     POST /api/inventory                  yeni kayıt oluştur / güncelle (yalnız localhost + JSON)
     POST /api/inventory/<id>/delete      kullanıcı kaydını sil
   Gizlilik: localStorage'a yalnız etkin filtre seçimi yazılır; DNA/primer/protein dizileri asla yazılmaz.
   Tamamı çevrimdışı çalışır, dış ağ isteği yoktur. */

const INV_KEY = "localbench-inventory-v1";
const INV_KINDS = [
  { id: "all", label: "Tümü" },
  { id: "plasmid", label: "Plazmit" },
  { id: "primer", label: "Primer" },
  { id: "dna", label: "DNA" },
  { id: "protein", label: "Protein" },
  { id: "artifact", label: "Artefakt" },
  { id: "job", label: "İş geçmişi" },
];
const INV_KIND_LABEL = {
  plasmid: "Plazmit", primer: "Primer", dna: "DNA", protein: "Protein",
  artifact: "Artefakt", job: "İş kaydı",
};

const INV_PREFS = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem(INV_KEY) || "{}");
    const kind = INV_KINDS.some(k => k.id === saved.kind) ? saved.kind : "all";
    return { kind };
  } catch (e) { return { kind: "all" }; }
})();

const INVX = {
  data: null,
  loading: false,
  err: null,
  query: "",
  showAdd: false,
  busy: false,
  form: { name: "", kind: "plasmid", circular: true, tags: "", notes: "", sequence: "", source: "elle" },
};

function invSetBusy(flag) {
  INVX.busy = !!flag;
  if (typeof $ === "function") {
    const saveBtn = $("#inv-f-save");
    if (saveBtn) saveBtn.disabled = INVX.busy;
    const docBtn = $("#inv-save-doc");
    if (docBtn) docBtn.disabled = INVX.busy || !(typeof doc === "function" && doc());
  }
  if (typeof $$ === "function") {
    $$("[data-invdel]").forEach(b => { b.disabled = INVX.busy; });
  }
}

function invSavePrefs() {
  try {
    // Yalnızca filtre tercihi saklanır; diziler, etiketler ve notlar localStorage'a yazılmaz.
    localStorage.setItem(INV_KEY, JSON.stringify({ kind: INV_PREFS.kind }));
  } catch (e) { /* depolama kapalıysa oturum içi çalışır */ }
}

function invEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function invKindLabel(k) { return INV_KIND_LABEL[k] || k || "Kayıt"; }

function invUnit(k) {
  if (k === "plasmid") return "bç";
  if (k === "protein") return "aa";
  return "nt";
}

function invFilterRecords(data, query, kind) {
  const q = String(query || "").trim().toLowerCase();
  const k = String(kind || "all").toLowerCase();
  const hit = vals => !q || vals.some(v => v != null && String(v).toLowerCase().includes(q));
  const items = (data && data.items || []).filter(x =>
    (k === "all" || x.kind === k) &&
    hit([x.name, x.kind, (x.tags || []).join(" "), x.notes, x.source, x.sha256])
  );
  const artifacts = (data && data.artifacts || []).filter(x =>
    (k === "all" || k === "artifact") &&
    hit([x.name, x.tool, x.path, x.sha256, x.artifact_kind])
  );
  const jobs = (data && data.jobs || []).filter(x =>
    (k === "all" || k === "job") &&
    hit([x.id, x.name, x.tool, (x.input_files || []).join(" ")])
  );
  return { items, artifacts, jobs };
}

async function invLoad() {
  INVX.loading = true;
  try {
    INVX.data = await api("/api/inventory");
    INVX.err = null;
  } catch (e) {
    INVX.err = e.message || "Envanter yüklenemedi.";
  } finally {
    INVX.loading = false;
  }
}

async function invFetchRecord(source, id) {
  if (source === "item") return api(`/api/inventory/${encodeURIComponent(id)}`);
  if (source === "artifact") return api(`/api/inventory/artifact/${encodeURIComponent(id)}`);
  return api(`/api/inventory/job/${encodeURIComponent(id)}`);
}

async function invOpenIn(source, id, target) {
  try {
    const rec = await invFetchRecord(source, id);
    const fasta = rec.fasta || `>${rec.name}\n${rec.sequence}\n`;
    const label = `envanter: ${rec.name}`;
    if (target === "workbench") {
      openFasta(fasta, label); S.view = "workbench"; save(); render();
      toast(`${rec.name} tezgâhta açıldı.`);
      return;
    }
    if (target === "map") {
      openFasta(fasta, label); S.view = "map"; save(); render();
      toast(`${rec.name} plazmit haritasında açıldı.`);
      return;
    }
    if (target === "cloning-vector" || target === "cloning-insert") {
      if (typeof CL === "object" && CL) {
        if (target === "cloning-vector") { CL.vector = fasta; CL.vector_circular = rec.kind === "plasmid" ? true : !!rec.circular; }
        else { CL.insert = fasta; CL.insert_circular = !!rec.circular; }
      }
      if (typeof nav === "function") nav("cloning");
      toast(`${rec.name} klonlama paneline ${target === "cloning-vector" ? "vektör" : "insert"} olarak aktarıldı.`);
      return;
    }
    if (target === "codon") {
      if (typeof CDX === "object" && CDX && CDX.busy) {
        toast("Kodon optimizasyonu sürerken yeni dizi aktarılamaz.");
        return;
      }
      if (typeof cdLoadSequence === "function") cdLoadSequence(fasta, rec.name);
      else if (typeof CD === "object" && CD) { CD.sequence = fasta; }
      if (typeof nav === "function") nav("codon");
      toast(`${rec.name} Kodon optimizasyonu paneline aktarıldı.`);
      return;
    }
    if (target === "primerqc") {
      if (typeof PQX === "object" && PQX && PQX.busy) {
        toast("Primer taraması sürerken yeni dizi aktarılamaz.");
        return;
      }
      if ((rec.sequence || "").length > 100) {
        toast(`${rec.name} ${(rec.sequence || "").length} nt; primer ikincil yapı taraması için sınır 100 nt.`);
        return;
      }
      if (typeof pqLoadSequence === "function") pqLoadSequence(fasta);
      else if (typeof PQ === "object" && PQ) { PQ.primers = fasta; }
      if (typeof nav === "function") nav("primerqc");
      toast(`${rec.name} Primer QC paneline aktarıldı.`);
      return;
    }
    if (target === "mutagenesis") {
      if (typeof MGX === "object" && MGX && MGX.busy) {
        toast("Mutagenez tasarımı sürerken yeni dizi aktarılamaz.");
        return;
      }
      const n = (rec.sequence || "").length;
      if (n < 30 || n > 200000) {
        toast(`${rec.name} ${n} nt; mutagenez kalıbı 30–200000 nt olmalı.`);
        return;
      }
      if (typeof mgLoadSequence === "function") mgLoadSequence(fasta);
      else if (typeof MG === "object" && MG) { MG.sequence = fasta; }
      if (typeof nav === "function") nav("mutagenesis");
      toast(`${rec.name} Mutagenez paneline aktarıldı.`);
      return;
    }
    if (target === "sanger") {
      if (typeof SGX === "object" && SGX && SGX.busy) {
        toast("İz okuması sürerken yeni referans aktarılamaz.");
        return;
      }
      const n = (rec.sequence || "").length;
      if (n < 20 || n > 60000) {
        toast(`${rec.name} ${n} nt; Sanger referansı 20–60000 nt olmalı.`);
        return;
      }
      if (typeof SGX === "object" && SGX) { SGX.reference = fasta; SGX.refName = "envanter: " + rec.name; SGX.res = null; SGX.job = null; SGX.key = ""; }
      if (typeof nav === "function") nav("sanger");
      toast(`${rec.name} Sanger panelinde referans olarak ayarlandı.`);
      return;
    }
    if (target === "pcr" || target === "assembly") {
      if (typeof ASX === "object" && ASX && ASX.busy) {
        toast("Koşu sürerken yeni dizi aktarılamaz.");
        return;
      }
      if (typeof AS !== "object" || !AS) { toast("PCR / Kurgu paneli yüklü değil."); return; }
      const n = (rec.sequence || "").length;
      if (target === "pcr") {
        if (n < 1 || n > 1000000) { toast(`${rec.name} ${n} nt; PCR kalıbı en çok 1000000 bp olabilir.`); return; }
        if (typeof asLoadTemplate === "function") asLoadTemplate(fasta);
        else { AS.step = "pcr"; AS.template = fasta; }
        if (rec.circular) AS.template_circular = true;
        toast(`${rec.name} PCR kalıbı olarak ayarlandı.`);
      } else {
        if (n < 20 || n > 500000) { toast(`${rec.name} ${n} nt; kurgu parçası 20–500000 bp olmalı.`); return; }
        // appended rather than replaced: an assembly needs at least two fragments
        if (typeof asAppendFragment === "function") asAppendFragment(fasta);
        else { AS.step = "assembly"; AS.fragments = (AS.fragments || "") + fasta; }
        if (rec.circular) AS.fragments_circular = true;
        toast(`${rec.name} kurgu parçalarına eklendi.`);
      }
      if (typeof asSave === "function") asSave();
      if (typeof nav === "function") nav("assembly");
      return;
    }
    if (target === "msa") {
      if (typeof MSX === "object" && MSX && MSX.busy) {
        toast("Hizalama sürerken yeni dizi aktarılamaz.");
        return;
      }
      if (typeof MS !== "object" || !MS) { toast("Hizalama paneli yüklü değil."); return; }
      const n = (rec.sequence || "").length;
      if (n < 10 || n > 2000) { toast(`${rec.name} ${n} kalıntı; hizalama girdisi 10–2000 olmalı.`); return; }
      // appended rather than replaced: an alignment needs at least two sequences
      if (typeof msLoadSequence === "function") msLoadSequence(fasta, true);
      else MS.sequences = (MS.sequences || "") + fasta;
      if (typeof nav === "function") nav("msa");
      toast(`${rec.name} hizalama listesine eklendi.`);
      return;
    }
    if (target === "blast") {
      if (typeof BLX === "object" && BLX && BLX.busy) {
        toast("Arama sürerken yeni dizi aktarılamaz.");
        return;
      }
      if (typeof BL !== "object" || !BL) { toast("BLAST paneli yüklü değil."); return; }
      const n = (rec.sequence || "").length;
      if (n < 10) { toast(`${rec.name} ${n} kalıntı; BLAST hedefi en az 10 olmalı.`); return; }
      if (n > 1000000) { toast(`${rec.name} ${n} kalıntı; BLAST hedef sınırı 1.000.000.`); return; }
      // appended to the database side: the inventory holds what you search *in*, not what you search for
      if (typeof blLoadSequence === "function") blLoadSequence(fasta, "subject", true);
      else BL.subject = (BL.subject || "") + fasta;
      if (typeof nav === "function") nav("blast");
      toast(`${rec.name} BLAST hedef listesine eklendi.`);
      return;
    }
    if (target === "accession") {
      if (typeof ACX === "object" && ACX && ACX.busy) {
        toast("Denetim sürerken yeni accession aktarılamaz.");
        return;
      }
      if (typeof AC !== "object" || !AC) { toast("Accession paneli yüklü değil."); return; }
      // The sequence is not what this panel needs: it reads the record's own text (name, source, notes)
      // for accession-like strings and lets the engine decide which of them are real accessions.
      if (typeof acPullInventory === "function") acPullInventory(rec.id);
      else {
        const found = typeof acScanText === "function"
          ? acScanText([rec.name, rec.source, rec.notes].filter(Boolean).join(" ")) : [];
        if (!found.length) { toast(`${rec.name} içinde accession benzeri bir dizgi yok.`); return; }
        AC.accessions = (AC.accessions && AC.accessions.trim() ? AC.accessions.trim() + "\n" : "") + found.join("\n");
      }
      if (typeof nav === "function") nav("accession");
      return;
    }
    if (target === "calc") {
      if (typeof LC_STATE === "object" && LC_STATE) {
        LC_STATE.tab = "ngpmol";
        if (rec.kind === "primer") {
          LC_STATE.ngpmol.kind = "oligo";
          LC_STATE.ngpmol.seq = rec.sequence;
        } else {
          LC_STATE.ngpmol.kind = "dsdna";
          LC_STATE.ngpmol.bp = String(rec.length || (rec.sequence || "").length);
        }
        if (typeof lcSaveTab === "function") lcSaveTab();
      }
      if (typeof nav === "function") nav("calc");
      toast(`${rec.name} Hesaplar (ng↔pmol) paneline aktarıldı.`);
    }
  } catch (e) {
    toast("Kayıt açılamadı: " + (e.message || e));
  }
}

function invSaveCurrentDoc() {
  if (INVX.busy) return;
  const d = typeof doc === "function" ? doc() : null;
  if (!d) return toast("Tezgâhta açık belge yok.");
  const kind = d.type === "dna"
    ? (d.seq.length <= 60 ? "primer" : (d.seq.length >= 1500 ? "plasmid" : "dna"))
    : "protein";
  INVX.form = {
    name: d.name || "tezgah_belgesi",
    kind,
    circular: kind === "plasmid",
    tags: d.type === "dna" ? "DNA" : "Protein",
    notes: d.source ? `Kaynak: ${d.source}` : "",
    sequence: d.seq || "",
    source: "tezgah",
  };
  INVX.showAdd = true;
  renderInventory();
  toast(`${d.name} kayıt formuna dolduruldu — türü/daireselliği kontrol edip kaydedin.`);
}

async function invSubmitForm() {
  if (INVX.busy) return;
  const f = INVX.form;
  invSetBusy(true);
  try {
    await api("/api/inventory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: f.name,
        kind: f.kind,
        circular: f.kind === "plasmid" ? !!f.circular : (f.kind === "dna" ? !!f.circular : false),
        tags: f.tags,
        notes: f.notes,
        sequence: f.sequence,
        source: f.source || "elle",
      }),
    });
    INVX.form = { name: "", kind: "plasmid", circular: true, tags: "", notes: "", sequence: "", source: "elle" };
    INVX.showAdd = false;
    await invLoad();
    toast("Envanter kaydı oluşturuldu (var/state.db).");
    renderInventory();
  } catch (e) {
    toast("Kaydedilemedi: " + (e.message || e));
  } finally {
    invSetBusy(false);
  }
}

async function invDeleteItem(id, name) {
  if (INVX.busy) return;
  invSetBusy(true);
  try {
    await api(`/api/inventory/${encodeURIComponent(id)}/delete`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    await invLoad();
    toast(`${name || id} envanterden silindi.`);
    renderInventory();
  } catch (e) {
    toast("Silinemedi: " + (e.message || e));
  } finally {
    invSetBusy(false);
  }
}

function invRenderAddForm() {
  const f = INVX.form;
  const showCirc = f.kind === "plasmid" || f.kind === "dna";
  return `<section class="rcard inv-add" aria-label="Yeni envanter kaydı">
    <h3 class="pr-wl-h">Yeni plazmit, primer veya dizi kaydet</h3>
    <div class="lc-grid">
      <label class="dg-f">Kayıt adı<input class="in" id="inv-f-name" value="${invEsc(f.name)}" placeholder="ör. pUC19 veya M13_Fwd"></label>
      <label class="dg-f">Tür<select class="in" id="inv-f-kind">
        <option value="plasmid" ${f.kind === "plasmid" ? "selected" : ""}>Plazmit (dsDNA)</option>
        <option value="primer" ${f.kind === "primer" ? "selected" : ""}>Primer / Oligo</option>
        <option value="dna" ${f.kind === "dna" ? "selected" : ""}>DNA dizisi / insert</option>
        <option value="protein" ${f.kind === "protein" ? "selected" : ""}>Protein dizisi</option>
      </select></label>
      <label class="dg-f">Etiketler (virgülle)<input class="in" id="inv-f-tags" value="${invEsc(f.tags)}" placeholder="ör. AmpR, klonlama, pUC"></label>
      ${showCirc ? `<label class="dg-f inv-chk"><input type="checkbox" id="inv-f-circ" ${f.circular ? "checked" : ""}> Dairesel (circular) DNA</label>` : ""}
    </div>
    <label class="dg-f" style="margin-top:8px">Dizi (FASTA veya düz dizi)
      <textarea class="in mono" id="inv-f-seq" rows="3" spellcheck="false" placeholder=">pUC19&#10;TCGCGCGTTTCGGTGATGACGGTG…">${invEsc(f.sequence)}</textarea>
    </label>
    <label class="dg-f" style="margin-top:8px">Notlar (isteğe bağlı)
      <input class="in" id="inv-f-notes" value="${invEsc(f.notes)}" placeholder="ör. Direnç, kaynak, saklama kutusu">
    </label>
    <div class="inv-add-bar">
      <button type="button" class="btn" id="inv-f-save" ${INVX.busy ? "disabled" : ""}>Envantere kaydet</button>
      <label class="btn ghost sm">Dosyadan oku<input type="file" id="inv-f-file" accept=".fa,.fasta,.fna,.faa,.txt" hidden></label>
      <button type="button" class="btn ghost sm" id="inv-f-cancel">Vazgeç</button>
    </div>
  </section>`;
}

function invRenderSavedCard(x) {
  const isDna = x.kind === "plasmid" || x.kind === "dna" || x.kind === "primer";
  const tags = (x.tags || []).map(t => `<span class="chip">${invEsc(t)}</span>`).join("");
  const meta = [
    `${x.length} ${invUnit(x.kind)}`,
    x.gc_pct != null ? `GC %${String(x.gc_pct).replace(".", ",")}` : null,
    x.circular ? "dairesel" : null,
    x.sha256 ? `sha256 ${x.sha256.slice(0, 8)}` : null,
    x.updated ? x.updated.slice(0, 10) : null,
  ].filter(Boolean).join(" · ");
  return `<article class="rcard inv-card" data-invid="${invEsc(x.id)}">
    <div class="inv-card-head">
      <div>
        <span class="chip inv-k-${invEsc(x.kind)}">${invEsc(invKindLabel(x.kind))}</span>
        <b class="inv-name">${invEsc(x.name)}</b>
      </div>
      <span class="muted inv-meta">${invEsc(meta)}</span>
    </div>
    ${x.notes ? `<p class="inv-notes">${invEsc(x.notes)}</p>` : ""}
    ${tags ? `<div class="inv-tags">${tags}</div>` : ""}
    <div class="inv-preview mono muted">${invEsc(x.preview || "")}</div>
    <div class="pr-links">
      <button type="button" class="btn sm" data-invopen="item|${invEsc(x.id)}|workbench">Tezgâhta aç</button>
      ${(x.kind === "plasmid" || x.kind === "dna") ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|map">Harita</button>
        <button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|cloning-vector">Klonlama: Vektör</button>
        <button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|cloning-insert">Klonlama: İnsert</button>
        <button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|codon">Kodon</button>
        ${Number(x.length) >= 30 ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|mutagenesis">Mutagenez</button>` : ""}` : ""}
      ${isDna ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|calc">Hesaplar (ng↔pmol)</button>` : ""}
      ${(x.kind === "primer" || (x.kind === "dna" && Number(x.length) <= 100)) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|primerqc">Primer QC</button>` : ""}
      ${((x.kind === "dna" || x.kind === "plasmid") && Number(x.length) >= 20 && Number(x.length) <= 60000) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|sanger">Sanger referansı</button>` : ""}
      ${((x.kind === "dna" || x.kind === "plasmid") && Number(x.length) <= 1000000) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|pcr">PCR kalıbı</button>` : ""}
      ${((x.kind === "dna" || x.kind === "plasmid") && Number(x.length) >= 20 && Number(x.length) <= 500000) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|assembly">Kurgu parçası</button>` : ""}
      ${(Number(x.length) >= 10 && Number(x.length) <= 2000) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|msa">Hizalamaya ekle</button>` : ""}
      ${(Number(x.length) >= 10 && Number(x.length) <= 1000000) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|blast">BLAST hedefine ekle</button>` : ""}
      ${(typeof acScanText === "function" && acScanText([x.name, x.source, x.notes].filter(Boolean).join(" ")).length) ? `<button type="button" class="btn ghost sm" data-invopen="item|${invEsc(x.id)}|accession">Accession denetle</button>` : ""}
      <span class="grow"></span>
      <button type="button" class="btn ghost sm inv-del" data-invdel="${invEsc(x.id)}" data-invname="${invEsc(x.name)}" ${INVX.busy ? "disabled" : ""}>Sil</button>
    </div>
  </article>`;
}

function invRenderArtifactRow(a) {
  return `<article class="rcard inv-card inv-ro">
    <div class="inv-card-head">
      <div><span class="chip">Artefakt</span> <b class="inv-name">${invEsc(a.name)}</b></div>
      <span class="muted inv-meta">${invEsc(a.tool || a.artifact_kind)} · ${invEsc(a.size_bytes)} B · sha256 ${invEsc((a.sha256 || "").slice(0, 8))}</span>
    </div>
    <p class="muted inv-path"><code>${invEsc(a.path)}</code></p>
    <div class="pr-links">
      <button type="button" class="btn ghost sm" data-invopen="artifact|${invEsc(a.id)}|workbench">Tezgâhta aç</button>
    </div>
  </article>`;
}

function invRenderJobRow(j) {
  return `<article class="rcard inv-card inv-ro">
    <div class="inv-card-head">
      <div><span class="chip ok">İş kaydı</span> <b class="inv-name">${invEsc(j.tool)}</b> <code class="muted">${invEsc(j.id)}</code></div>
      <span class="muted inv-meta">${invEsc((j.created || "").slice(0, 16).replace("T", " "))}${j.runtime_s != null ? ` · ${invEsc(j.runtime_s.toFixed ? j.runtime_s.toFixed(2) : j.runtime_s)} s` : ""}</span>
    </div>
    <p class="muted inv-path">Girdi: ${invEsc((j.input_files || []).join(", "))}</p>
    <div class="pr-links">
      <button type="button" class="btn ghost sm" data-invopen="job|${invEsc(j.id)}|workbench">Girdiyi tezgâhta aç</button>
      <a class="btn ghost sm" href="/api/jobs/${invEsc(j.id)}/report" target="_blank" rel="noopener">Koşu raporu</a>
    </div>
  </article>`;
}

function invRenderBody() {
  const filtered = invFilterRecords(INVX.data, INVX.query, INV_PREFS.kind);
  const totalShown = filtered.items.length + filtered.artifacts.length + filtered.jobs.length;
  if (!totalShown) {
    return `<div class="empty">Eşleşen envanter kaydı yok. “+ Yeni kayıt ekle” ile ilk plazmit/primerinizi ekleyebilir veya filtreyi temizleyebilirsiniz.</div>`;
  }
  const parts = [];
  if (filtered.items.length) {
    parts.push(`<h3 class="inv-sec-h">Kayıtlı plazmit, primer ve diziler (${filtered.items.length})</h3>
      <div class="inv-list">${filtered.items.map(invRenderSavedCard).join("")}</div>`);
  }
  if (filtered.artifacts.length) {
    parts.push(`<h3 class="inv-sec-h">Dizi artefaktları (${filtered.artifacts.length})</h3>
      <div class="inv-list">${filtered.artifacts.map(invRenderArtifactRow).join("")}</div>`);
  }
  if (filtered.jobs.length) {
    parts.push(`<h3 class="inv-sec-h">Son tamamlanan iş girdileri (${filtered.jobs.length})</h3>
      <div class="inv-list">${filtered.jobs.map(invRenderJobRow).join("")}</div>`);
  }
  return parts.join("");
}

function renderInventory() {
  const el = typeof $ === "function" ? $("#inventory") : null;
  if (!el) return;
  if (!INVX.data && !INVX.err) {
    el.innerHTML = `<div class="pr"><div class="empty" role="status">Envanter yükleniyor (var/state.db)…</div></div>`;
    if (!INVX.loading) invLoad().then(() => S.view === "inventory" && renderInventory());
    return;
  }
  if (INVX.err) {
    el.innerHTML = `<div class="pr"><div class="warns err" role="alert">Envanter yüklenemedi: ${invEsc(INVX.err)}
      <button type="button" class="btn sm" id="inv-retry">Yeniden dene</button></div></div>`;
    $("#inv-retry") && ($("#inv-retry").onclick = () => { INVX.err = null; renderInventory(); });
    return;
  }
  const c = INVX.data.counts || {};
  const countMap = {
    all: c.total || 0, plasmid: c.plasmid || 0, primer: c.primer || 0,
    dna: c.dna || 0, protein: c.protein || 0, artifact: c.artifact || 0, job: c.job || 0,
  };
  const d = typeof doc === "function" ? doc() : null;
  const tabsHtml = INV_KINDS.map(k =>
    `<button type="button" role="tab" data-invkind="${invEsc(k.id)}" aria-selected="${INV_PREFS.kind === k.id}">${invEsc(k.label)} (${countMap[k.id]})</button>`
  ).join("");
  el.innerHTML = `<div class="pr">
    <div class="pr-head">
      <h2 class="pr-title">Laboratuvar Envanteri</h2>
      <p class="pr-lead">Kayıtlı plazmit, primer ve dizileriniz ile <code>var/state.db</code> içindeki dizi artefaktları ve geçmiş işler tek yerde, tamamen çevrimdışı.</p>
    </div>
    <div class="inv-toolbar">
      <input class="in inv-search" id="inv-q" type="search" value="${invEsc(INVX.query)}" placeholder="Ad, etiket, not, araç veya sha256 ile ara…" aria-label="Envanterde ara">
      <button type="button" class="btn" id="inv-toggle-add">${INVX.showAdd ? "Formu kapat" : "+ Yeni kayıt ekle"}</button>
      <button type="button" class="btn ghost" id="inv-save-doc" ${d && !INVX.busy ? "" : "disabled"} title="${d ? `Etkin belgeyi kaydetme formuna doldur: ${invEsc(d.name)}` : "Önce tezgâhta bir belge açın"}">Tezgâhtaki belgeyi kaydet</button>
      <button type="button" class="btn ghost sm" id="inv-refresh">Yenile</button>
    </div>
    <div class="seg pr-packtabs" role="tablist" aria-label="Envanter türü filtresi">${tabsHtml}</div>
    ${INVX.showAdd ? invRenderAddForm() : ""}
    <div id="inv-body">${invRenderBody()}</div>
    <p class="muted lc-caveat">Gizlilik: Envanter paneli dizileri tarayıcı kalıcı belleğine (<code>localStorage</code>) yazmaz ve dışarıya göndermez; kayıtlar yerel <code>var/state.db</code> veri tabanında tutulur.</p>
  </div>`;
  invBind();
}

function invBindList() {
  $$("[data-invopen]").forEach(b => b.onclick = () => {
    const [src, id, target] = b.dataset.invopen.split("|");
    invOpenIn(src, id, target);
  });
  $$("[data-invdel]").forEach(b => b.onclick = () => {
    invDeleteItem(b.dataset.invdel, b.dataset.invname);
  });
}

function invBind() {
  const qEl = $("#inv-q");
  if (qEl) qEl.oninput = e => {
    INVX.query = e.target.value;
    const body = $("#inv-body");
    if (body) { body.innerHTML = invRenderBody(); invBindList(); }
  };
  $$("[data-invkind]").forEach(b => b.onclick = () => {
    INV_PREFS.kind = b.dataset.invkind;
    invSavePrefs();
    renderInventory();
  });
  $("#inv-toggle-add") && ($("#inv-toggle-add").onclick = () => { INVX.showAdd = !INVX.showAdd; renderInventory(); });
  $("#inv-save-doc") && ($("#inv-save-doc").onclick = invSaveCurrentDoc);
  $("#inv-refresh") && ($("#inv-refresh").onclick = () => invLoad().then(renderInventory));
  if (INVX.showAdd) {
    $("#inv-f-name") && ($("#inv-f-name").oninput = e => { INVX.form.name = e.target.value; });
    $("#inv-f-kind") && ($("#inv-f-kind").onchange = e => {
      INVX.form.kind = e.target.value;
      INVX.form.circular = INVX.form.kind === "plasmid";
      renderInventory();
    });
    $("#inv-f-circ") && ($("#inv-f-circ").onchange = e => { INVX.form.circular = e.target.checked; });
    $("#inv-f-tags") && ($("#inv-f-tags").oninput = e => { INVX.form.tags = e.target.value; });
    $("#inv-f-notes") && ($("#inv-f-notes").oninput = e => { INVX.form.notes = e.target.value; });
    $("#inv-f-seq") && ($("#inv-f-seq").oninput = e => { INVX.form.sequence = e.target.value; });
    $("#inv-f-save") && ($("#inv-f-save").onclick = invSubmitForm);
    $("#inv-f-cancel") && ($("#inv-f-cancel").onclick = () => { INVX.showAdd = false; renderInventory(); });
    $("#inv-f-file") && ($("#inv-f-file").onchange = e => {
      const f = e.target.files[0]; if (!f) return;
      f.text().then(t => {
        INVX.form.sequence = t;
        if (!INVX.form.name) INVX.form.name = f.name.replace(/\.[^.]+$/, "");
        renderInventory();
        toast(`${f.name} okundu.`);
      }).catch(err => toast("Dosya okunamadı: " + err.message));
    });
  }
  invBindList();
}

function inventoryCommands() {
  return [
    { l: "Envanter — kayıtlı plazmit, primer ve diziler", run: () => nav("inventory") },
    { l: "Envanter — tezgâhtaki etkin belgeyi kaydet", off: typeof doc === "function" && doc() ? null : "belge yok",
      run: () => { nav("inventory"); invSaveCurrentDoc(); } },
  ];
}
