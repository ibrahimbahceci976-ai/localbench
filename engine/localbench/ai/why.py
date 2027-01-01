"""The "Neden?" explainer: a local model may explain an evidence card, and nothing else. Standard library only.

The problem
-----------
A language model asked about a primer will happily invent a melting temperature, a thermodynamic rule or an
experimental verdict. In a tool whose whole point is that every number carries its provenance, that is not a
rough edge, it is a defect. So the model here is not a source of facts. It is a *reader* of one document: the
``localbench.evidence`` card that the engine produced for one finished job.

How the lock works (three layers, all in code)
----------------------------------------------
1. **Only the card is sent.** ``build_prompt`` turns the card into a numbered list of claims — results (``R``),
   parameters (``P``), warnings (``W``), limitations (``L``) and the verification verdict (``V``) — and sends
   nothing else. No sequence, no file, no project, no web page, no chat history. The sequence itself is not in
   the prompt: the card identifies inputs by sha256 and length only.
2. **Every sentence must cite.** The answer is split into sentences, and each sentence is one *claim segment*
   carrying whatever ``[R3]``-style ids appear anywhere inside it. Position does not matter: a small model
   writes ``[R1] Tm 59,83 °C'dir.`` as readily as ``Tm 59,83 °C'dir [R1].`` and both are the same claim. What
   matters is that the sentence states its source at all.
3. **Every segment is re-checked.** ``check`` drops a segment when it cites an id the card does not contain,
   when it carries no citation at all, when it has no words of its own (a bare run of ids is not a sentence),
   when it cites more than ``MAX_CITATIONS_PER_CLAIM`` lines at once (citing the whole card would whitelist
   every number in it), or when it contains a number that does not appear in the claims it cites. A number may
   be rounded (``59,83`` -> ``59,8``) but never invented. One last guard is lexical and says so: a verdict word
   ("çalışır", "ideal", "öneririm") is a prediction about an experiment, and a card never predicts one, so the
   sentence goes even if its citation is real. That list narrows the failure; it cannot close it.

A dropped segment is reported, not hidden: the interface shows how many sentences were refused and why, which
is the honest outcome and also the measurement the evaluation set (validation/ai_eval) scores.

What this is not
----------------
There is no tool calling here, no multi-step agent and no laboratory context file; those are later items of
Phase 3.3. The scope is one button on the primer surface, over one finished job, with one local model.
"""
from __future__ import annotations

import re
from typing import Optional

from . import connector

# The surface this button is wired to. Enforced by the server as well: a card from another tool is refused
# rather than explained, because each tool's card needs its own prompt and its own evaluation set.
ALLOWED_TOOLS = ("native.primer", "native.primerqc")

# The prompt budget is a performance decision, measured: on the machine in use (4 physical cores / 8 threads,
# no accelerator) a 3B Q4 model writes a couple of tokens per second, so every claim line and every generated
# sentence costs whole seconds. validation/ai_eval/REPORT.md carries the numbers these caps produce there.
MAX_CLAIM_CHARS = 140            # one claim line in the prompt; a long limitation is cut at a sentence end
MAX_RESULTS = 24                 # a primerqc card for two primers has 17; the cap is a guard, not a filter
MAX_WARNINGS = 4
MAX_LIMITATIONS = 2              # the card keeps all of them; the prompt carries the first few, shortened
MAX_UNKNOWNS = 2
MAX_CITATIONS_PER_CLAIM = 3      # one sentence leaning on the whole card would whitelist every number in it
MAX_ANSWER_TOKENS = 160          # four short cited sentences fit; a model that rambles is cut off, not awaited
# Measured, not assumed: a blank-line stop looked like a cheap way to cut a rambling answer short, but a 3B
# model often opens with an uncited lead-in, a blank line and only then the cited sentences — so the stop threw
# away the part that survives the check. Rambling is paid for by MAX_ANSWER_TOKENS instead.
ANSWER_STOP: Optional[list] = None
MAX_ANSWER_CHARS = 4000
MAX_QUESTION_CHARS = 300
NO_EVIDENCE = "KANIT YOK"        # the exact string the model must answer when the card cannot answer

# The three questions are worded to point at rows the card actually has (results, the verification row,
# warnings and limitations). A wider wording — "Bu sonuç ne kadar güvenilir?" — made the 3B model restate the
# question and then answer it without citations, which the check then dropped in full. The interface keeps the
# reader-facing labels ("Ne kadar güvenilir?"); these are what goes to the model.
QUESTIONS = {
    "neden": "Kartta hangi değerler ölçüldü? Sonuç satırlarını yaz.",
    "guven": "Kartın doğrulama satırı ne diyor? Kaç bağımsız kontrol çalıştı ve kaçı uyumlu?",
    "eksik": "Kartta hangi uyarı ve sınır satırları var?",
}
DEFAULT_QUESTION = "neden"

# Measured on the machine in use: a rule list alone made a 3B model answer "KANIT YOK" to every question,
# including the ones its own card answers (18/18 refusals, validation/ai_eval). A worked example of the output
# shape fixed that, so the example is part of the contract, not decoration. The rules the interface relies on
# are enforced by check() in code regardless of what the model does with them.
SYSTEM_PROMPT = """Sen bir KANIT KARTI okuyucususun. Kartın satırlarını aktarırsın, yorum katmazsın.

Örnek kart:
[R1] tm_c = 59.83 °C — fwd (20 nt, forward)
[R2] gc_percent = 55.0 % — fwd (20 nt, forward)
[V1] doğrulama durumu = cross-checked; bu çalışmada 1 bağımsız kontrol çalıştı, 1 tanesi uyumlu
Örnek soru: Bu kanıt kartındaki sonuçlar ne anlama geliyor?
Örnek cevap:
fwd primerinin erime sıcaklığı 59.83 °C ölçüldü [R1].
fwd primerinin GC oranı 55.0 yüzdedir [R2].

Örnek soru: Bu sonuç ne kadar güvenilir?
Örnek cevap:
Doğrulama durumu cross-checked [V1].
Bu çalışmada 1 bağımsız kontrol çalıştı ve 1 tanesi uyumlu çıktı [V1].

Kurallar:
1. Giriş cümlesi, başlık ve madde işareti yazma; doğrudan cevapla.
2. Her cümle tek satır olsun ve sonunda dayandığı satırın kimliği bulunsun.
3. Bir cümlede yazdığın her sayı, o cümlede andığın satırlarda geçmelidir.
4. Kartta geçmeyen sayı, eşik veya biyolojik iddia ekleme. Tavsiye verme, yargı kurma.
5. En çok 3 satır. Türkçe yaz.
6. Kartta soruya dair hiçbir satır yoksa sadece şunu yaz: KANIT YOK"""


# ---------------------------------------------------------------- claims
def _short(text: str, limit: int = MAX_CLAIM_CHARS) -> str:
    """Cut a long claim at the first sentence end past half the limit, else hard-cut. Never mid-number."""
    t = " ".join(str(text).split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    m = list(re.finditer(r"(?<!\d)\.(?=\s|$)", cut))
    if m and m[-1].end() > limit // 2:
        return cut[:m[-1].end()]
    return cut.rstrip() + " …"


def _value_text(r: dict) -> str:
    v = r.get("value")
    if isinstance(v, bool):
        v = "evet" if v else "hayır"
    elif v is None:
        v = "yok (yapı bulunamadı)"
    unit = r.get("unit")
    return f"{v} {unit}".strip() if unit else str(v)


def claims(record: dict) -> list:
    """Numbered claim lines for one evidence card. The ids are what a sentence must cite.

    Result rows keep the engine's own names (``tm_c``, ``self_dimer_dg_kcal``) because those names are what the
    interface shows in its table, so a citation can be followed by eye.
    """
    out: list = []
    for i, r in enumerate((record.get("results") or [])[:MAX_RESULTS], 1):
        subject = r.get("subject")
        text = f"{r['name']} = {_value_text(r)}" + (f" — {subject}" if subject else "")
        out.append({"id": f"R{i}", "kind": "result", "text": _short(text), "name": r["name"],
                    "value": r.get("value"), "unit": r.get("unit"), "subject": subject})
    for i, (k, v) in enumerate(sorted((record.get("parameters") or {}).items()), 1):
        out.append({"id": f"P{i}", "kind": "parameter", "text": _short(f"{k} = {v}"), "name": k, "value": v})
    for i, w in enumerate((record.get("warnings") or [])[:MAX_WARNINGS], 1):
        out.append({"id": f"W{i}", "kind": "warning", "text": _short(w)})
    for i, lim in enumerate((record.get("limitations") or [])[:MAX_LIMITATIONS], 1):
        out.append({"id": f"L{i}", "kind": "limitation", "text": _short(lim)})
    ver = record.get("verification") or {}
    if ver:
        ran = [c for c in (ver.get("checks") or []) if c.get("executed")]
        agree = [c for c in ran if c.get("agree")]
        refs = sorted({c.get("reference", "").split(" ")[0] for c in ran if c.get("reference")})
        out.append({"id": "V1", "kind": "verification",
                    "text": _short(f"doğrulama durumu = {ver.get('status')}; bu çalışmada {len(ran)} bağımsız "
                                   f"kontrol çalıştı, {len(agree)} tanesi uyumlu"
                                   + (f"; ikinci uygulama: {', '.join(refs)}" if refs else ""))})
    for i, u in enumerate((record.get("unknowns") or [])[:MAX_UNKNOWNS], 1):
        out.append({"id": f"U{i}", "kind": "unknown", "text": _short(u)})
    return out


def build_prompt(record: dict, question_key: str = DEFAULT_QUESTION,
                 question_text: Optional[str] = None) -> list:
    """The two messages sent to the local model: the rules, and the card as numbered claims."""
    q = question_text if question_text is not None else QUESTIONS.get(question_key, QUESTIONS[DEFAULT_QUESTION])
    q = " ".join(str(q).split())[:MAX_QUESTION_CHARS]
    cl = claims(record)
    lines = "\n".join(f"[{c['id']}] {c['text']}" for c in cl)
    card = (f"KANIT KARTI (kimlik {record.get('evidence_id', '?')})\n"
            f"Araç: {record.get('tool', {}).get('id', '?')} — {record.get('tool', {}).get('engine', '?')}\n\n"
            f"{lines}\n")
    # The trailing "CEVAP:" is a cue, not decoration: without it a 3B model opens with an uncited lead-in
    # ("Bu kanıt kartındaki sonuçlar ... gösteriyor") or writes itself a fresh SORU/CEVAP pair. Measured on the
    # machine in use; the lead-in is dropped by check() either way, but it costs seconds of generation.
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{card}\nSORU: {q}\nCEVAP:"}]


# ---------------------------------------------------------------- answer checking
_CITE_GROUP = re.compile(r"(?:\[[^\[\]]{1,40}\]\s*)+")
_CITE_ID = re.compile(r"\[([^\[\]]{1,40})\]")
# A sentence ends at .!?… followed by space or end of text, or at a line break: a small model writes its claims
# as lines of a list as often as as sentences of a paragraph. A full stop between digits is a decimal point.
_SENT_SPLIT = re.compile(r"(?<!\d)[.!?…](?=\s|$)|\n+")
_LIST_MARK = re.compile(r"^(?:[-–—•*]|\d{1,2}[.)])\s+")
# 5'->3' orientation marks carry digits that are notation, not measurements; they are removed before the
# numbers of a sentence are read. Covers 5', 3', 5′, 3′, 5'->3' and the Turkish "5' ucu". A Turkish suffix is
# written with the same apostrophe ("%65'tir", "50'dir"), so a digit that follows another digit or that is
# glued to a letter through the apostrophe is a measurement, not an orientation mark.
_PRIMES = re.compile(r"(?<![\d.,])[35]\s*['′’](?![^\W\d_])")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")

# A *partial* guard, and reported as partial. The number rule above cannot catch a verdict that carries no
# number: "Bu primer sorunsuz çalışır [R1]" cites a real row and states nothing measurable, so only its wording
# gives it away. An evidence card never predicts an experiment, so these words never belong in a restatement of
# one. The list is lexical and therefore incomplete by construction — it narrows the failure, it does not close
# it, and validation/ai_eval/REPORT.md says so. Forms are explicit rather than stemmed, because the stem
# "çalış-" also appears in the verification row ("bu çalışmada 1 bağımsız kontrol çalıştı").
VERDICT_WORDS = (
    "çalışır", "çalışacak", "çalışacaktır", "çalışmaz", "çalışmayacak", "başarılı", "başarısız",
    "uygundur", "uygun", "ideal", "mükemmel", "sorunsuz", "güvenli", "garanti", "kesinlikle",
    "öneririm", "öneri", "önerilir", "tavsiye", "tercih", "kullanılabilir", "kullanmayın", "iyidir", "kötüdür",
)
_VERDICT = re.compile(r"(?<![^\W\d_])(?:" + "|".join(VERDICT_WORDS) + r")(?![^\W\d_])", re.IGNORECASE)


def _numbers(text: str) -> list:
    """Numbers a sentence states, as (written, value). Orientation marks (5', 3') are not numbers."""
    out = []
    for m in _NUMBER.finditer(_PRIMES.sub(" ", text)):
        raw = m.group(0)
        try:
            out.append((raw, float(raw.replace(",", "."))))
        except ValueError:                                    # pragma: no cover - regex cannot produce this
            continue
    return out


def _allowed_numbers(cited: list) -> list:
    """Every number that appears in the cited claim lines, value fields included."""
    vals: list = []
    for c in cited:
        vals.extend(v for _, v in _numbers(c["text"]))
        v = c.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            vals.append(float(v))
    return vals


def _number_ok(written: str, value: float, allowed: list) -> bool:
    """A stated number must be one of the cited numbers, possibly rounded to fewer decimals."""
    decimals = len(written.partition(".")[2]) if "." in written else len(written.partition(",")[2])
    for a in allowed:
        if a == value:
            return True
        if round(a, decimals) == round(value, decimals):
            return True
    return False


def _split_sentences(text: str) -> list:
    """One entry per sentence or list line, punctuation included, empty pieces dropped."""
    out, start = [], 0
    for m in _SENT_SPLIT.finditer(text):
        piece = text[start:m.end()]
        if piece.strip():
            out.append(piece)
        start = m.end()
    if text[start:].strip():
        out.append(text[start:])
    return out


def segments(answer: str) -> list:
    """Split an answer into claim segments: one sentence each, with the ids cited anywhere inside it.

    The ids are taken out of the text before it is checked, so ``[R1] Tm 59,83 °C'dir.`` and
    ``Tm 59,83 °C'dir [R1].`` produce the same segment. A segment whose text is empty once the ids are removed
    is a bare run of citations; it is kept in the list so ``check`` can report it, not silently discarded.
    """
    text = (answer or "").strip()[:MAX_ANSWER_CHARS]
    out = []
    for piece in _split_sentences(text):
        ids = [i.strip() for i in _CITE_ID.findall(piece)]
        body = " ".join(_CITE_GROUP.sub(" ", piece).split())
        body = _LIST_MARK.sub("", body).strip().strip(".!?…;:,").strip()
        out.append({"text": body, "citations": ids})
    return out


def check(answer: str, card_claims: list) -> dict:
    """Re-check an answer against the card. Returns the kept text and every reason a segment was dropped."""
    by_id = {c["id"]: c for c in card_claims}
    raw = (answer or "").strip()
    if raw.upper().startswith(NO_EVIDENCE) or raw.upper() == NO_EVIDENCE:
        return {"status": "no_evidence", "text": NO_EVIDENCE, "segments": [], "kept": 0, "dropped": 0,
                "citations": []}
    segs = []
    for s in segments(raw):
        problems: list = []
        unknown = [i for i in s["citations"] if i not in by_id]
        cited = [by_id[i] for i in s["citations"] if i in by_id]
        if not s["text"]:
            problems.append("empty_claim")
        if not s["citations"]:
            problems.append("no_citation")
        if unknown:
            problems.append("unknown_citation:" + ",".join(unknown))
        if len(s["citations"]) > MAX_CITATIONS_PER_CLAIM:
            problems.append(f"too_many_citations:{len(s['citations'])}")
        verdict = sorted({w.lower() for w in _VERDICT.findall(s["text"])})
        if verdict:
            problems.append("verdict_not_in_evidence:" + ",".join(verdict))
        if cited:
            allowed = _allowed_numbers(cited)
            bad = [w for w, v in _numbers(s["text"]) if not _number_ok(w, v, allowed)]
            if bad:
                problems.append("number_not_in_evidence:" + ",".join(bad))
        elif _numbers(s["text"]):
            problems.append("number_without_citation")
        segs.append({"text": s["text"], "citations": s["citations"], "kept": not problems,
                     "problems": problems})
    kept = [s for s in segs if s["kept"]]
    text = " ".join(f"{s['text']} {''.join('[' + c + ']' for c in s['citations'])}".strip() for s in kept)
    return {"status": "ok" if kept else "refused", "text": text, "segments": segs, "kept": len(kept),
            "dropped": len(segs) - len(kept),
            "citations": sorted({c for s in kept for c in s["citations"]})}


# ---------------------------------------------------------------- run
def explain(record: dict, *, question: str = DEFAULT_QUESTION, model: Optional[connector.LocalModel] = None,
            question_text: Optional[str] = None) -> dict:
    """Explain one evidence card with the local model. Never raises for a missing or broken model server.

    ``status``: ``ok`` (at least one checked sentence), ``refused`` (every sentence failed the check),
    ``no_evidence`` (the model said the card cannot answer) or ``unavailable`` (no local model answered).
    """
    tool_id = (record.get("tool") or {}).get("id")
    if tool_id not in ALLOWED_TOOLS:
        return {"status": "unsupported", "reason": "tool_not_allowed",
                "message": f"the 'Neden?' assistant is wired to {', '.join(ALLOWED_TOOLS)} only; "
                           f"{tool_id!r} has no checked prompt yet",
                "tool": tool_id, "claims": [], "segments": []}
    card_claims = claims(record)
    base = {"evidence_id": record.get("evidence_id"), "tool": tool_id, "question": question,
            "claims": card_claims}
    try:
        m = model or connector.LocalModel.from_config()
        messages = build_prompt(record, question, question_text)
        out = m.chat(messages, max_tokens=MAX_ANSWER_TOKENS, stop=ANSWER_STOP)
    except (connector.AIError, ValueError) as e:
        return {**base, "status": "unavailable", "reason": getattr(e, "reason", "not_configured"),
                "message": str(e), "segments": [], "text": "", "kept": 0, "dropped": 0}
    verdict = check(out["text"], card_claims)
    return {**base, **verdict, "model": out["model"], "latency_s": out["latency_s"],
            "finish_reason": out.get("finish_reason"), "usage": out.get("usage", {}),
            "raw_text": out["text"]}
