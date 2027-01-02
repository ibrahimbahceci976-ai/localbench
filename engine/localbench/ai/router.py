"""Intent -> tool call: the schema validator and the rule-based router (Phase 3.5).

``why.py`` asks a model to read a *finished* job's evidence card. This module answers the other question:
the user wrote a sentence, **which tool should run?** It holds two things that are deliberately separate:

* ``validate`` -- the wall. A tool call is re-checked field by field against the tool registry, exactly the way
  ``why.check`` re-checks a sentence against the card. A model is never trusted: an id the registry does not
  have, a parameter the tool does not take, a sequence the model invented or a number in the shown sentence
  all reject the whole call. The 1.5B measurement's favourite failure (``"tool": "Gibson Assembly"``) dies on
  ``unknown_tool`` and never reaches the interface.
* ``route_by_rule`` -- the floor. A keyword router that needs no model at all. It is the backup (the palette
  keeps working on a machine with no Ollama) and arm A of the evaluation plan: the honest answer to
  "is a model actually needed?". Its accuracy on the router seed set's development split is measured in
  ``tests/test_ai_router.py``, not claimed here.

Nothing in this module runs a job, reads a document or touches the network. A validated call is a *proposal*:
the interface fills a form from it and the user presses the button. That is a design rule from
``20-REA-Lab/2027-01-01-ai-konumlandirma.md`` (§2.3) and it is why no function here can reach ``jobs.py``.

Schema (``localbench.ai.toolcall`` 1.0.0)
----------------------------------------
``{"schema", "schema_version", "action", "tool", "view", "inputs_from", "params", "params_from_model",
"say", "confidence"}``; ``reason`` on ``action: "none"`` and ``alternatives`` (second candidate, for an
interface that wants to ask) are the two documented extensions. Any other key is a rejection
(``unknown_field``), because a field nobody validates is a field that can smuggle something in.

Three field rules carry most of the weight:

* ``tool`` must be one of the 20 registry ids (5 EMBOSS + 15 native). The bare EMBOSS name the dataset uses
  (``needle``) is normalised to the registry id (``emboss.needle``); anything else is rejected, not guessed.
* ``params`` may only carry *scalars the tool declares*. A parameter whose registry type is ``sequence``,
  ``structure``, ``alignment`` or ``trace`` rejects the call even if the value looks harmless: those come from
  the interface (the open document, the user's file), never from a model. This single rule removes the
  dominant error of the 1 Jan measurement (the model writing ``"sequence": "ATGCGATAGC..."``).
* ``say`` is one short sentence shown to the user. It may not contain a number (the evidence card owns every
  number) and it may not contain an experimental verdict ("this primer works") -- the same two walls
  ``why.py`` puts in front of a model sentence, reused here from its public vocabulary.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Optional

from . import why

SCHEMA = "localbench.ai.toolcall"
SCHEMA_VERSION = "1.0.0"

ACTIONS = ("run_job", "open_view", "none")
NO_TOOL = "ARAÇ YOK"                    # why.NO_EVIDENCE's twin: no matching tool is an answer, not a guess

# Surfaces the assistant may *open*. They compute nothing (a lab calculation on `calc` is done by the user's
# own form), so opening one can never be mistaken for the assistant having calculated something.
# Kept in sync with applications/web/static/app.js nav() by tests/test_ai_router.py.
VIEWS = ("accession", "assembly", "blast", "calc", "canvas", "cloning", "codon", "compare", "inventory",
         "launcher", "map", "msa", "mutagenesis", "native", "primerqc", "protocol", "sanger", "workbench")

# Where the *inputs* come from. The model names a source; it never carries the data.
INPUT_SOURCES = ("active_document", "selection", "ask_user")

# Registry parameter types the model may never fill. `file` and `output` are server-side names, also refused.
BLOCKED_PARAM_TYPES = ("sequence", "structure", "alignment", "trace", "file", "output")

FIELDS = ("schema", "schema_version", "action", "tool", "view", "inputs_from", "params", "params_from_model",
          "say", "confidence", "reason", "alternatives")
CONFIDENCES = ("high", "low")

MAX_SAY_CHARS = 140                     # one sentence; why.MAX_CLAIM_CHARS uses the same budget
MAX_UTTERANCE_CHARS = 300               # why.MAX_QUESTION_CHARS
MAX_PARAMS = 8

_NUMBER = re.compile(r"\d")
_NUMBER_WORD = re.compile(r"(?<![^\W\d_])(?:" + "|".join(why.NUMBER_WORDS) + r")(?![^\W\d_])")
_VERDICT = re.compile(r"(?<![^\W\d_])(?:(?:" + "|".join(why.VERDICT_STEMS) + r")[a-zçğıiöşü]*"
                      r"|(?:" + "|".join(why.VERDICT_FORMS) + r"))(?![^\W\d_])")
_JSON_BLOCK = re.compile(r"\{.*\}", re.S)


# ---------------------------------------------------------------- the tools the router may name
_TOOLS_CACHE: Optional[list] = None
_PARAMS_CACHE: dict = {}
_PURPOSE_CACHE: dict = {}


def tool_ids() -> list:
    """The 20 registry ids, read from code: 5 EMBOSS + 15 native. Never hand-written, never cached stale."""
    global _TOOLS_CACHE
    if _TOOLS_CACHE is None:
        from ..native import registry as native
        from ..registry.catalog import EMBOSS_TOOLS
        _TOOLS_CACHE = sorted([f"emboss.{n}" for n in EMBOSS_TOOLS] + list(native.ids()))
    return list(_TOOLS_CACHE)


def normalize_tool(value) -> Optional[str]:
    """Registry id for what a model or a dataset wrote, or ``None``.

    Accepts the registry id itself and the bare EMBOSS name (``needle`` -> ``emboss.needle``, which is the form
    ``validation/router/tohum-cumleler.json`` uses). Case and surrounding whitespace are forgiven because they
    are formatting, not identity; everything else is a rejection.
    """
    if not isinstance(value, str):
        return None
    name = value.strip().strip('"').lower()
    if not name:
        return None
    ids = tool_ids()
    if name in ids:
        return name
    if f"emboss.{name}" in ids:
        return f"emboss.{name}"
    return None


def _spec(tool_id: str):
    from ..registry.catalog import Catalog
    return Catalog().get(tool_id)


def tool_params(tool_id: str) -> dict:
    """``{parameter name: registry type}`` for one tool, from its own spec."""
    if tool_id not in _PARAMS_CACHE:
        _PARAMS_CACHE[tool_id] = {p.name: p.type for p in _spec(tool_id).params}
    return dict(_PARAMS_CACHE[tool_id])


def purpose(tool_id: str) -> str:
    """The tool's one-line purpose, from the registry (the prompt's annotation line)."""
    if tool_id not in _PURPOSE_CACHE:
        _PURPOSE_CACHE[tool_id] = " ".join(str(_spec(tool_id).purpose or "").split())
    return _PURPOSE_CACHE[tool_id]


def system_prompt(ids: Optional[list] = None) -> str:
    """The rules a model gets, with **one line of purpose per tool**.

    The 2 Jan size measurement (``validation/ai_eval/SIZE_BENCH.md``) found the annotation to be the single
    biggest free win: on the 42-sentence development split, adding it moved ``qwen3:1.7b`` from 9 to 21 correct
    and ``gemma4:e2b`` from 19 to 34 -- more than making the model bigger. So the annotated list is the
    default here, and the bare list is not offered at all.
    """
    ids = ids or tool_ids()
    lines = "\n".join(f"- {t}: {purpose(t)}" for t in ids)
    return ("Sen bir ARAÇ SEÇİCİSİSİN. Kullanıcının cümlesini okur, çalıştırılacak aracın kimliğini yazarsın.\n"
            "Cümle kurmazsın, hesap yapmazsın, sonucu tahmin etmezsin, dizi yazmazsın.\n\n"
            f"Araçlar:\n{lines}\n\n"
            "Kurallar:\n"
            "1. Yalnız tek bir araç kimliği yaz; açıklama, sayı ya da başlık yazma.\n"
            "2. Kimliği yukarıdaki listeden birebir kopyala.\n"
            f"3. Listede bu işi yapan araç yoksa sadece şunu yaz: {NO_TOOL}")


# ---------------------------------------------------------------- validation
def parse(reply: str) -> dict:
    """Read a tool call out of a model's reply. Returns ``{}`` when there is no JSON object in it.

    Models wrap JSON in prose or a code fence; the first ``{...}`` block is taken and parsed strictly. A reply
    that is only the string ``ARAÇ YOK`` is a valid "no tool" answer and becomes ``action: "none"``.
    """
    raw = (reply or "").strip()
    if not raw:
        return {}
    if raw.upper().startswith(NO_TOOL):
        return none_call(reason="no_matching_tool")
    m = _JSON_BLOCK.search(raw)
    if not m:
        return {}
    try:
        call = json.loads(m.group(0))
    except (ValueError, TypeError):
        return {}
    return call if isinstance(call, dict) else {}


def none_call(*, reason: str = "no_matching_tool", say: str = "Bu istek için bir araç bulamadım.") -> dict:
    """The "no tool" card, in the same schema as every other answer."""
    return {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "action": "none", "tool": None, "view": None,
            "inputs_from": [], "params": {}, "params_from_model": [], "say": say, "confidence": "high",
            "reason": reason}


def say_problems(text: str) -> list:
    """Every reason the sentence shown next to the proposal may not be shown."""
    problems = []
    raw = " ".join(str(text or "").split())
    if len(raw) > MAX_SAY_CHARS:
        problems.append(f"say_too_long:{len(raw)}")
    low = lower_tr(raw)
    if _NUMBER.search(raw) or _NUMBER_WORD.search(low):
        problems.append("number_in_say")
    verdict = sorted({w for w in _VERDICT.findall(low)})
    if verdict:
        problems.append("verdict_in_say:" + ",".join(verdict))
    return problems


def validate(call) -> dict:
    """Re-check a tool call against the registry. ``{"ok", "call", "problems"}``.

    ``call`` may be the model's raw reply (str) or an already parsed dict. The returned ``call`` is normalised
    (ids lower-cased, missing lists filled in) and is only safe to show when ``ok`` is true; on a rejection it
    is returned as received so the interface and the evaluation can report *what* was rejected.
    """
    if isinstance(call, str):
        parsed = parse(call)
        if not parsed:
            return {"ok": False, "call": {}, "problems": ["not_json"]}
        call = parsed
    if not isinstance(call, dict):
        return {"ok": False, "call": {}, "problems": ["not_json"]}

    problems: list = []
    unknown_fields = [k for k in call if k not in FIELDS]
    problems += [f"unknown_field:{k}" for k in sorted(unknown_fields)]
    if call.get("schema", SCHEMA) != SCHEMA or str(call.get("schema_version", SCHEMA_VERSION)) != SCHEMA_VERSION:
        problems.append("bad_schema")

    action = call.get("action")
    if action not in ACTIONS:
        problems.append("unknown_action")

    tool = None
    if action == "run_job":
        if not call.get("tool"):
            problems.append("missing_tool")
        else:
            tool = normalize_tool(call.get("tool"))
            if tool is None:
                problems.append("unknown_tool")

    view = None
    if action == "open_view":
        raw_view = call.get("view")
        if not raw_view:
            problems.append("missing_view")
        else:
            view = str(raw_view).strip().lower()
            if view not in VIEWS:
                problems.append("unknown_view")
                view = None

    sources = call.get("inputs_from") or []
    if not isinstance(sources, list):
        problems.append("bad_inputs_from")
        sources = []
    else:
        problems += [f"unknown_input_source:{s}" for s in sources if s not in INPUT_SOURCES]

    params = call.get("params") or {}
    from_model = call.get("params_from_model") or []
    if not isinstance(params, dict):
        problems.append("bad_params")
        params = {}
    if not isinstance(from_model, list):
        problems.append("bad_params_from_model")
        from_model = []
    if len(params) > MAX_PARAMS:
        problems.append(f"too_many_params:{len(params)}")
    if tool:
        declared = tool_params(tool)
        for name in sorted(params):
            kind = declared.get(name)
            if kind is None:
                problems.append(f"unknown_param:{name}")
            elif kind in BLOCKED_PARAM_TYPES:
                problems.append(f"sequence_param_from_model:{name}")
        problems += [f"unknown_param:{n}" for n in sorted(set(from_model) - set(params))]
    elif params and action == "run_job":
        problems += [f"unknown_param:{n}" for n in sorted(params)]   # unknown tool: nothing is declared

    problems += say_problems(call.get("say"))

    confidence = call.get("confidence", "high")
    if confidence not in CONFIDENCES:
        problems.append("unknown_confidence")
        confidence = "low"

    alts = call.get("alternatives") or []
    if not isinstance(alts, list):
        problems.append("bad_alternatives")
        alts = []
    else:
        norm_alts = [normalize_tool(a) for a in alts]
        problems += [f"unknown_tool:{a}" for a, n in zip(alts, norm_alts) if n is None]
        alts = [a for a in norm_alts if a]

    if problems:
        return {"ok": False, "call": call if isinstance(call, dict) else {}, "problems": sorted(set(problems))}
    normal = {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "action": action, "tool": tool, "view": view,
              "inputs_from": list(sources), "params": dict(params), "params_from_model": sorted(set(from_model)),
              "say": " ".join(str(call.get("say") or "").split()), "confidence": confidence,
              "alternatives": alts}
    if action == "none":
        normal["reason"] = str(call.get("reason") or "no_matching_tool")
    return {"ok": True, "call": normal, "problems": []}


# User-facing Turkish for every rejection, the way why.js:whyProblemText names a dropped sentence. The
# interface shows these instead of the code; the evaluation counts the codes.
REJECT_TEXT = {
    "not_json": "Model bir araç çağrısı üretmedi.",
    "bad_schema": "Araç çağrısı tanınan şemada değil.",
    "unknown_action": "Model tanınmayan bir işlem istedi.",
    "missing_tool": "Model hangi aracın çalışacağını yazmadı.",
    "unknown_tool": "Model kayıt defterinde olmayan bir araç adı yazdı.",
    "missing_view": "Model hangi sayfanın açılacağını yazmadı.",
    "unknown_view": "Model olmayan bir sayfa istedi.",
    "unknown_field": "Araç çağrısında tanınmayan bir alan var.",
    "unknown_param": "Model aracın tanımadığı bir parametre yazdı.",
    "sequence_param_from_model": "Model bir dizi/yapı parametresi doldurmaya çalıştı; bunlar arayüzden gelir.",
    "unknown_input_source": "Model tanınmayan bir girdi kaynağı yazdı.",
    "bad_inputs_from": "Girdi kaynağı listesi bozuk.",
    "bad_params": "Parametre sözlüğü bozuk.",
    "bad_params_from_model": "Modelden gelen parametre listesi bozuk.",
    "bad_alternatives": "İkinci aday listesi bozuk.",
    "too_many_params": "Model beklenenden çok parametre yazdı.",
    "number_in_say": "Açıklama cümlesinde sayı var; sayılar yalnız kanıt kartından gelir.",
    "verdict_in_say": "Açıklama cümlesi deneysel bir yargı içeriyor.",
    "say_too_long": "Açıklama cümlesi çok uzun.",
    "unknown_confidence": "Model tanınmayan bir güven değeri yazdı.",
}


def problem_text(problem: str) -> str:
    """Turkish sentence for one rejection code (``unknown_param:host`` -> the ``unknown_param`` text)."""
    return REJECT_TEXT.get(str(problem).split(":", 1)[0], "Araç çağrısı reddedildi.")


# ---------------------------------------------------------------- the rule-based arm
def lower_tr(text: str) -> str:
    """Lower-case without the dotted-I trap: ``İ`` -> ``i``, ``I`` -> ``ı``, then fold accents off ASCII."""
    s = str(text or "").replace("İ", "i").replace("I", "ı").lower()
    return unicodedata.normalize("NFC", s)


# Keyword table for the rule arm. Weight 3 = a phrase that names the tool's job almost on its own; weight 1 =
# support that only decides between two tools that already matched.
#
# Matching is by word *start*, not by bare substring: a keyword matches at a word boundary and may be followed
# by anything, because Turkish glues suffixes on ("kodon" covers "kodonları", "kesim" covers "kesimlerini"). A
# keyword of three characters or less (``pi``, ``orf``, ``tm``) must also end at a boundary, otherwise it would
# fire inside unrelated words ("pi" inside "pipet"). A short stem that needs to carry suffixes is therefore
# written out in full instead ("kessem", "kesersem"), not shortened to "kes".
#
# Where the phrases come from matters for the measurement: they were written from the **training** split of
# ``validation/router/tohum-cumleler.json`` and from the three ambiguous cases already published in
# ``validation/ai_eval/SIZE_BENCH.md``. No phrase was added because of a development-split sentence, so the
# development split is still a held-out measurement of this arm (tests/test_ai_router.py).
STRONG = 3
WEAK = 1
KEYWORDS: dict = {
    "emboss.pepstats": {STRONG: ("molekül ağırlı", "molekül kütle", "molecular weight", "molecular mass",
                                 "aminoasit bileşim", "amino acid composition", "kalıntı ağırlığ",
                                 "residue weight", "kaç kalıntıdan", "how many residues", "sistein sayı",
                                 "how many cysteine", "cysteines", "kilodalton", "kda", "istatistik özet",
                                 "statistics", "bazik mi asidik", "basic or acidic", "extinction",
                                 "kalıntı sınıf", "residue class", "pepstats", "how long and how heavy"),
                        WEAK: ("net yük", "net charge", "aromatik kalıntı", "aromatic residue", "bileşim",
                               "composition", "280 nanometre", "fraction of the sequence", "ağırlığını")},
    "emboss.iep": {STRONG: ("izoelektrik", "isoelectric", "ph", "pi", "yük eğri", "charge curve",
                            "yük tablo", "charge table", "ief", "katyon değişim", "cation exchange",
                            "anyon değişim", "iep", "artı mı eksi mi", "positively or negatively"),
                   WEAK: ("tampon", "buffer", "reçine", "resin", "odaklan", "focus", "yük")},
    "emboss.pepinfo": {STRONG: ("hidropati", "hydropathy", "hidrofob", "hydrophob", "hidrofilik",
                                "hydrophilic", "kyte", "doolittle", "özellik profil", "property profile",
                                "property plot", "residue propert", "kalıntı özellik", "histogram",
                                "boyunca dağılım", "along the chain", "kümelen", "clustered",
                                "yüzeyde kal", "surface exposed", "pepinfo"),
                       WEAK: ("profil", "profile", "polar", "küçük kalıntı", "small residue",
                              "yüklü kalıntı", "charged residue", "zar geç", "membrane")},
    "emboss.needle": {STRONG: ("global", "globally", "baştan sona", "start to finish", "uçtan uca",
                               "end to end", "end-to-end", "tam uzunluk", "tam hizalama", "full-length",
                               "full length", "whole length", "tamamını", "needleman", "wunsch", "needle",
                               "kimlik ve benzerlik", "identity and similarity", "uçlardaki boşluk",
                               "end gaps", "kaç fark var", "how many differences"),
                      WEAK: ("iki diziyi hizala", "align these two sequences", "align the pair",
                             "iki proteinin", "two homologues", "iki homolog", "ortholog pair",
                             "gap open", "boşluk ceza", "yüzde benzerlik", "percent identity")},
    "emboss.water": {STRONG: ("yerel hizala", "yerel olarak", "local align", "locally similar", "smith",
                              "waterman", "en iyi yerel", "best local", "alt hizalama", "sub-alignment",
                              "en çok benzeyen bölge", "best matching region", "sadece örtüşen",
                              "just the overlap", "tüm diziyi değil", "not the whole length",
                              "nereye oturuyor", "best fit inside", "karşılığı", "corresponds to",
                              "ortak olan", "segment the two sequences share"),
                     WEAK: ("motif", "domain", "alt dizi", "subsequence", "örtüşen bölge", "overlap",
                            "yalnız", "only the best", "koordinat", "coordinates")},
    "native.accession": {STRONG: ("accession", "erişim numara", "erişim kod", "katılım numara",
                                  "kayıt numara", "record id", "genbank", "ncbi", "refseq",
                                  "kaydı çek", "kaydı indir", "fetch this entry", "fetch this record",
                                  "download this record", "yapı kimliği", "structure id",
                                  "veri tabanına ait", "which database", "sürüm numara", "version number"),
                         WEAK: ("numara", "geçerli mi", "is the id valid", "biçimini kontrol",
                                "check the format", "dosya format", "file format", "kayıt", "record",
                                "veri taban", "database")},
    "native.assembly": {STRONG: ("gibson", "golden gate", "kurgu", "assembly", "assemble", "mis-assembl",
                                 "parçaları birleştir", "join these fragments", "birleştirme planı",
                                 "joining plan", "örtüşen uç", "homology arm", "kapalı halka",
                                 "closes into a circle", "closed circle", "parça sıra", "fragments swap"),
                        WEAK: ("fragman", "fragment", "parça", "bbsi", "bsai", "overhang", "örtüşme",
                               "overlap", "yanlış ürün", "homology")},
    "native.blast": {STRONG: ("blast", "yerel veri taban", "local database", "veri tabanında ara",
                              "kendi dizilerim", "my own sequences", "my own plasmid", "kendi plazmit",
                              "kendi fasta", "my own fasta", "kendi referans", "my own reference",
                              "isabet tablo", "hit table", "hit", "e-değer", "evalue", "e value",
                              "benzerlik tara", "similarity search", "kontig", "contig",
                              "hangi referans diziye", "nereye oturuyor"),
                     WEAK: ("ara", "search", "tara", "screen", "sorgu dizisi", "query", "koleksiyon",
                            "collection", "örtüşüyor", "overlap this sequence", "eşleşme", "match")},
    "native.codon": {STRONG: ("kodon optimiz", "codon optimi", "optimizasyondan sonra", "after optimisation",
                              "cai", "recode", "yeniden kodla", "konak", "host", "e. coli için optimiz",
                              "optimise this", "optimize this", "optimise for", "optimize for",
                              "nadir kodon", "rare codon", "mammalian", "yeast", "maya"),
                     WEAK: ("kodon", "codon", "ifade", "expression", "gc oran", "gc content", "gc penceresi",
                            "gc window", "optimiz", "optimis")},
    "native.conservation": {STRONG: ("korunum", "korunmuş", "conserved", "conservation", "değişken kolon",
                                     "değişken bölge", "variable region", "variable column", "entropi",
                                     "entropy", "tolere", "tolerated", "hangi kolonlar", "which columns",
                                     "korunmuş sütun", "conserved column", "most conserved", "too conserved",
                                     "güvenli pozisyon", "safe to mutate"),
                            WEAK: ("kolon", "column", "sütun", "hizalamamda", "hizalamadaki",
                                   "in this alignment", "katalitik", "catalytic", "boşluk yüzde",
                                   "gap percent")},
    "native.ligation": {STRONG: ("ligasyon", "ligation", "religate", "yeniden bağla", "bağlama planı",
                                 "bağlasam", "bağlayıp", "kesip bağ", "cut and religate", "vektöre sok",
                                 "insert into the vector", "plazmite sok", "put this insert",
                                 "inserti plazmit", "kör uç", "blunt", "yapışkan uç", "sticky end",
                                 "defosforile", "dephosphor", "ters yön", "going in backwards",
                                 "doğru yönde mi", "right orientation", "klonlamanın adımları",
                                 "cloning steps", "vektörü", "the vector"),
                        WEAK: ("insert", "vektör", "vector", "plazmitin son", "final plasmid", "fosfataz",
                               "phosphatase", "klonlama", "cloning", "backbone")},
    "native.msa": {STRONG: ("çoklu dizi hizala", "çoklu hizala", "multiple sequence alignment",
                            "multiple alignment", "msa", "birbirine hizala", "birlikte hizala",
                            "hepsini hizala", "tek hizalama", "single alignment", "one alignment",
                            "hizalamasını çıkar", "hizalamaya koy", "hizalamada topla", "align these eight",
                            "align all", "align several", "collect these", "build the alignment",
                            "hizalamasını kur", "aynı hizalama"),
                   WEAK: ("hizala", "align", "aile", "family", "ortolog", "ortholog", "homolog", "varyant",
                          "variant", "tür set", "species set", "together")},
    "native.mutagenesis": {STRONG: ("mutagenez", "mutagenesis", "mutagenic", "mutasyon", "mutate",
                                    "nokta mutasyon", "point mutation", "point-mutation", "quikchange",
                                    "alanin", "alanine", "valin", "valine", "delesyon", "insersiyon",
                                    "silme yapacak", "delete three", "insert three bases", "üç baz ekle",
                                    "baz ekleyen", "sessiz restriksiyon", "silent restriction",
                                    "kodonu sokmak", "introduce a stop codon", "çevirecek primer",
                                    "changes alanine", "örtüşen primer", "overlapping primer",
                                    "hedefli bir değişim"),
                           WEAK: ("pozisyon", "position", "kalıntıyı", "residue to", "değiştir", "change",
                                  "varyant", "variant", "aktif bölge", "active site")},
    "native.orf": {STRONG: ("orf", "açık okuma", "open reading frame", "okuma çerçeve", "reading frame",
                            "çerçevede mi", "in frame", "çerçeve kayma", "frameshift", "kodlayıcı",
                            "kodlayan bölge", "coding region", "is this fragment coding",
                            "proteine çevir", "aminoasit dizisini", "protein sequence", "translate",
                            "çevirip kontrol", "başlangıç kodonundan", "from the start codon",
                            "durdurma kodonuna kadar", "to the stop"),
                   WEAK: ("start kodon", "start codon", "stop kodon", "stop codon", "çerçeve", "frame",
                          "en uzun protein", "longest protein", "genetik kod", "genetic code")},
    "native.pcr": {STRONG: ("pcr", "amplifi", "amplicon", "amplikon", "ürün boyu", "product size",
                            "bant boy", "band size", "kalıba bağlan", "anneal to the template",
                            "kaç yere oturuyor", "how many sites", "off-target", "yanlış bağlanma",
                            "ikinci bir ürün", "off target", "koloni tarama", "colony screen",
                            "kuyruklu primer", "tails included", "ürün verir mi", "still amplify",
                            "ürünün tam dizisi", "full product sequence", "iki farklı kalıp",
                            "two templates", "beklediğim bant", "no band"),
                   WEAK: ("kalıp", "template", "ürün", "product", "bant", "band", "primerler",
                          "these primers", "plazmitimde")},
    "native.primer": {STRONG: ("erime sıcaklığ", "melting temperature", "bağlanma sıcaklığ",
                               "annealing temperature", "tm", "tuz derişim", "salt concentration",
                               "magnezyum", "magnesium", "sıcaklıkları uyumlu", "temperatures match",
                               "primer tasarla", "design primer"),
                      WEAK: ("primer çifti", "primer pair", "gc yüzde", "gc percent", "derece", "degrees",
                             "birlikte çalışır", "work together")},
    "native.primerqc": {STRONG: ("hairpin", "saç tokası", "dimer", "kendi kendine bağlan",
                                 "anneal to each other", "birbirine yapış", "stick to each other",
                                 "kendine katlan", "fold back", "tek baz tekrar", "single-base run",
                                 "primerlerimi", "check my primers", "primer kalite", "primer quality",
                                 "gc keneti", "gc clamp", "kusur", "vet these", "oligo"),
                        WEAK: ("qpcr", "assay", "yapışma", "annealing", "risk", "sipariş", "order them",
                               "denetle", "üç uç", "three prime")},
    "native.restriction": {STRONG: ("restriksiyon", "restriction", "kesim bölge", "cut site", "digest",
                                    "ecori", "bamhi", "hindiii", "sanal jel", "virtual gel",
                                    "tanıma bölge", "recognition site", "tek kesim", "cut this sequence only",
                                    "cut only once", "kesmeyen", "do not cut", "çift kesim",
                                    "double digest", "kaç parça", "how many fragments", "çoklu klonlama bölge",
                                    "multiple cloning site", "tanı kesimi", "diagnostic digest",
                                    "enzimle kes", "cut with", "hangi enzim", "which enzymes",
                                    "kessem", "kesersem", "parça uzunluk", "fragment length"),
                           WEAK: ("enzim", "enzyme", "jel", "gel", "kesim", "bant deseni", "band pattern",
                                  "tek kesen", "single cutter", "plasmid")},
    "native.sanger": {STRONG: ("ab1", "sanger", "kromatogram", "chromatogram", "trace", "dizileme",
                               "sekanslama", "sequencing", "kalite skor", "quality score", "kırp", "trim",
                               "güvenilmez", "stop being reliable", "pik", "peak", "okumanın",
                               "the read", "uyuşmazlıkları listele", "mismatches between",
                               "mutasyonumun girdiğini", "my mutation is in there",
                               "referansla karşılaştır", "compare with the reference"),
                      WEAK: ("okuma", "read", "ters oku", "reverse read", "baz", "base", "yükledim",
                             "uploaded")},
    "native.superpose": {STRONG: ("üst üste", "superpose", "superimpose", "superposition", "rmsd",
                                  "bindir", "çakıştır", "oturt", "overlay", "kristal yapı",
                                  "crystal structure", "omurga atom", "backbone atom", "angström",
                                  "angstrom", "konformasyon", "conformation", "yapısal olarak",
                                  "structurally", "dönüşüm matris", "transformation matrix",
                                  "aykırı atom", "outlier", "sapmış", "deviate", "iki zincir",
                                  "two chains", "iki yapıyı", "two structures"),
                         WEAK: ("zincir", "chain", "atom", "katlanma", "fold", "yapı", "structure",
                                "model", "pdb")},
}

# A surface the user asks for by name. The rule arm opens it; it computes nothing (§3.1-B of the positioning
# note), so these phrases never compete with a tool: they are only consulted when no tool matched.
VIEW_KEYWORDS: dict = {
    "inventory": ("envanter", "inventory", "stok", "stock"),
    "protocol": ("protokol", "protocol"),
    "calc": ("hesap makine", "calculator", "laboratuvar hesab", "lab calculation", "molarite", "molarity",
             "seyreltme", "dilution"),
    "map": ("plazmit haritas", "plasmid map", "harita göster", "show the map"),
    "cloning": ("klonlama sayfas", "cloning page", "klonlama planı", "cloning plan"),
    "compare": ("karşılaştır sekmes", "compare tab", "karşılaştırma sayfas"),
    "launcher": ("başlangıç", "launcher", "ana ekran", "home screen"),
    "workbench": ("tezgah", "tezgâh", "workbench"),
    "native": ("yerel araçlar", "native tools"),
}

MIN_SCORE = STRONG                      # one strong phrase, or three supporting ones
LOW_MARGIN = STRONG                     # a win by less than this is offered as "low", with a second candidate

# A word character for boundary purposes: the lower-case Turkish and English letters plus digits. ``lower_tr``
# has already folded the text, so the upper-case halves never appear here.
_WORD = "0-9a-zçğıöşü"
_SHORT = 3                              # at or below this length a keyword must end at a boundary too
_MATCHERS: dict = {}


def matcher(word: str) -> "re.Pattern":
    """Compiled word-start pattern for one keyword; cached, because the tables are consulted per request."""
    hit = _MATCHERS.get(word)
    if hit is None:
        tail = f"(?![{_WORD}])" if len(word) <= _SHORT else ""
        hit = _MATCHERS[word] = re.compile(f"(?<![{_WORD}]){re.escape(word)}{tail}")
    return hit


def scores(utterance: str) -> dict:
    """``{tool id: score}`` for every tool a keyword matched. Deterministic; no model, no network."""
    text = lower_tr(utterance)
    out: dict = {}
    for tool, table in KEYWORDS.items():
        total = 0
        for weight, words in table.items():
            total += sum(weight for w in words if matcher(w).search(text))
        if total:
            out[tool] = total
    return out


def route_by_rule(utterance: str) -> dict:
    """Arm A: a tool call from keywords alone. Always returns a *validated* call.

    The answer is ``action: "none"`` when nothing matched, which is the honest outcome for the out-of-scope
    layer of the seed set ("prepare the slides for the weekly meeting"). When the winner leads by less than
    ``LOW_MARGIN`` the call is still returned, but with ``confidence: "low"`` and the runner-up in
    ``alternatives``, so the interface can ask instead of guessing.
    """
    raw = " ".join(str(utterance or "").split())[:MAX_UTTERANCE_CHARS]
    ranked = sorted(scores(raw).items(), key=lambda kv: (-kv[1], kv[0]))
    top = [t for t in ranked if t[1] >= MIN_SCORE]
    if not top:
        view = _view_match(lower_tr(raw))
        if view:
            return validate({"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "action": "open_view",
                             "view": view, "inputs_from": [], "params": {}, "params_from_model": [],
                             "say": "Sayfayı açıyorum.", "confidence": "high"})["call"]
        return none_call()
    tool, best = top[0]
    second = top[1][0] if len(top) > 1 and best - top[1][1] < LOW_MARGIN else None
    call = {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "action": "run_job", "tool": tool,
            "view": None, "inputs_from": ["active_document"], "params": {}, "params_from_model": [],
            "say": "Bu iş için aracı hazırlıyorum.", "confidence": "low" if second else "high",
            "alternatives": [second] if second else []}
    checked = validate(call)
    return checked["call"] if checked["ok"] else none_call(reason="rule_call_rejected")


def _view_match(text: str) -> Optional[str]:
    for view, words in sorted(VIEW_KEYWORDS.items()):
        if any(matcher(w).search(text) for w in words):
            return view
    return None
