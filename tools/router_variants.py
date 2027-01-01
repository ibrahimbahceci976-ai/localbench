"""Yönlendirici tohum cümlelerinden **deterministik** çeşitleme (``make_router_dataset.py`` bunu kullanır).

Neden var
---------
Elle yazılan tohum seti araç başına 10 TR + 10 EN cümledir (kapsam dışı katmanla birlikte 458 kayıt). İnce
ayar için hedeflenen boyut ~1.000 kayıttır; aradaki farkı elle yazmak yerine tohumlardan **kurallı** olarak
üretiyoruz. Burada rastgelelik yoktur: aynı tohum aynı varyantları verir, koşu tekrarlanabilir, üretilen
cümle diff'te okunabilir.
Model burada çalışmaz — ağ yok, dosya yok, yalnız standart kütüphane ve metin.

Dört eksen (``validation/router/ORNEK-VERI.md`` içindeki yöntemin kodu)
---------------------------------------------------------------------
1. ``ifade``     — soru ↔ emir kipi, nezaket eki/hitap (TR: "misin" → "misiniz", "Acaba …", "Lütfen …";
                   EN: "Can you" → "Could you", ", please?"). Cümle **kırpılmaz**, gerekçesi ``_phrasing``'de.
2. ``parametre`` — cümledeki değerin **kapalı listeden** değişmesi: enzim, konak, vektör, derişim, uzunluk,
                   sıcaklık. Yalnız aracı değiştirmeyen değerler; liste bu dosyada, elle bakılabilir.
3. ``yazim``     — gerçek kullanıcı hataları: Türkçe karakter düşmesi (ı→i, ş→s, ğ→g, ç→c, ö→o, ü→u),
                   noktalama düşmesi + küçük harfle başlama, bir sözcükte harf yer değiştirmesi, EN'de kesme
                   işaretinin düşmesi. Amaç: acele yazılmış cümlede de doğru aracı seçmek.
4. ``kisaltma``  — kısaltma ↔ açık yazım, iki yönlü (Tm ↔ erime sıcaklığı, pI ↔ izoelektrik nokta,
                   ORF ↔ açık okuma çerçevesi, MSA ↔ çoklu dizi hizalaması, PCR, bç/bp).

Bağlayıcı iki kural
-------------------
* **Varyant tohumunun etiketini taşır.** ``target``/``meta.tool`` kopyalanır; bu modül araç seçmez, araç
  icat etmez. Bir varyantın etiketi tohumundan farklı olamaz — testle korunuyor.
* **Geliştirme kümesi çeşitlemeye hiç girmez.** ``expand()`` yalnız ``split == "train"`` kayıtlarını işler ve
  ürettiği her varyant ``train`` kalır. Ayrıca üretilen cümle, *bütün* tohum cümlelerine (geliştirme tarafı
  dahil) karşı hem birebir hem de **aksan/noktalama farkları silinmiş** biçimiyle karşılaştırılır: bir eğitim
  cümlesinin yazım varyantı bir geliştirme cümlesine denk düşerse o varyant sete girmez. Yoksa ölçülen şey
  genelleme değil ezber olur.

Denetim tek yerdedir: üretilen her cümle, el yazısı cümlelerin geçtiği denetimden (``problems`` parametresi,
``make_router_dataset.sentence_problems``) geçer — uzunluk sınırı, dizi bloğu yasağı, boş cümle. Denetimi
geçmeyen varyant **sessizce düzeltilmez, atılır**; bütçesi dolmayan tohum ``expand()``'in ikinci dönüşünde
(``eksik`` listesi) raporlanır, çünkü "istenen kadar varyant üretilemedi" bilgisi saklanacak bir şey değildir.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

AXES = ("ifade", "parametre", "yazim", "kisaltma")

# Türkçe büyük harf eşlemesi: str.lower() "I"yi "i" yapar, Türkçede "ı" olmalı.
_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
# Türkçe klavyesiz yazımın tipik hâli (yazım ekseni ve karşılaştırma anahtarı için).
_FOLD = str.maketrans({"ı": "i", "İ": "I", "ş": "s", "Ş": "S", "ğ": "g", "Ğ": "G",
                       "ç": "c", "Ç": "C", "ö": "o", "Ö": "O", "ü": "u", "Ü": "U", "â": "a", "î": "i"})

_SENTENCE_SPLIT = re.compile(r"(?<=[.?!])\s+")
_TR_POLITE = {"mısın": "mısınız", "misin": "misiniz", "musun": "musunuz", "müsün": "müsünüz"}
_TR_POLITE_RE = re.compile(r"\b(mısın|misin|musun|müsün)\b")
_LONG_WORD = re.compile(r"[^\W\d_]{6,}")

# Kapalı parametre listeleri: aynı gruptaki değerler birbirinin yerine geçebilir ve **araç etiketini
# değiştirmez** (EcoRI yerine BamHI yazmak isteği hâlâ kesim/klonlama isteği yapar).
_PARAM_GROUPS = (
    ("EcoRI", "BamHI", "HindIII"),
    ("XhoI", "NdeI"),
    ("E. coli", "Pichia pastoris"),
    ("pUC19", "pET28a"),
    ("T4 ligaz", "T4 DNA ligaz"),
    ("Gibson", "Golden Gate"),
)
# Sayı + birim: değer kapalı listeden değişir, birim aynı kalır.
_UNIT_VALUES = {"nt": ("18", "20", "22", "25"), "bp": ("300", "500", "1000"),
                "baz": ("300", "500", "1000"), "mM": ("50", "100"), "°C": ("55", "60", "65")}
_UNIT_RE = re.compile(r"(\d{1,4})(\s?)(nt|bp|baz|mM|°C)\b")

_ABBREV = {
    "tr": (("Tm", "erime sıcaklığı"), ("pI", "izoelektrik nokta"), ("ORF", "açık okuma çerçevesi"),
           ("MSA", "çoklu dizi hizalaması"), ("PCR", "polimeraz zincir reaksiyonu"), ("bç", "baz çifti")),
    "en": (("Tm", "melting temperature"), ("pI", "isoelectric point"), ("ORF", "open reading frame"),
           ("MSA", "multiple sequence alignment"), ("PCR", "polymerase chain reaction"), ("bp", "base pairs")),
}


# ---------------------------------------------------------------- karşılaştırma anahtarları
def exact_key(text: str) -> str:
    """Birebir aynılık: yalnız boşluk ve büyük/küçük harf farkı silinir (noktalama anlamlıdır)."""
    return " ".join(str(text).split()).translate(_TR_LOWER).lower()


def fold_key(text: str) -> str:
    """Yazım farklarından arındırılmış anahtar: aksan, noktalama ve boşluk silinir.

    Sızıntı kontrolünün ölçüsü budur. "Bu proteinin izoelektrik noktası kaç?" ile onun klavyesiz yazılmış
    hâli ("...noktasi kac") aynı anahtara düşer; böylece bir eğitim cümlesinin yazım varyantı geliştirme
    tarafındaki bir cümleyle çakışırsa yakalanır.

    Sıra önemlidir: **önce** Türkçe küçültme, **sonra** katlama. Tersi yapılırsa büyük ``I`` en sonda ``ı``
    olur ve bir daha katlanmaz; "Inserti…" ile "İnserti…" ayrı anahtara düşerdi (Denetçi'nin bulgusu,
    2 Oca 2027: o sırayla 10 çift kaçıyordu, bugünkü sette gerçek sızıntı doğurmadan).
    """
    t = " ".join(str(text).split()).translate(_TR_LOWER).lower().translate(_FOLD).lower()
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    return "".join(c for c in t if c.isalnum())


def _lower_first(text: str, lang: str) -> str:
    if not text:
        return text
    head = text[0].translate(_TR_LOWER) if lang == "tr" else text[0]
    return head.lower() + text[1:]


def split_sentences(text: str) -> list:
    """Cümlelere böler; kısaltma noktası (``E. coli``, ``vb. hazır``, ``bkz. şekil``) cümle sonu sayılmaz.

    Ölçü **kısaltma listesi değil, sonraki sözcüğün baş harfidir:** küçük harfle devam ediyorsa nokta cümleyi
    bitirmemiştir. Tür adı ve kısaltma hep küçük harfle sürer, gerçek cümle büyük harfle başlar. Kısaltma
    listesi denendi ve geri alındı (Denetçi'nin ölçümü, 2 Oca 2027): "tek büyük harf + nokta" kolu ``37 °C.``
    ve ``Plan B.`` gibi gerçek cümle sonlarını yutuyor, ``\\bno\\.`` İngilizce "no" sözcüğünü kısaltma sanıyor,
    küçük harfli ``bkz|vb|örn`` kolları ise cümle başındaki "Bkz./Vb." hâlini kaçırıyordu — aynı regex hem
    fazla hem eksik tutuyordu. Bu kural dördünü birden çözüyor.

    Kalan tek yanlış pozitif rakamla devam eden noktadır ("et al. 2020 ile." iki parça görünür). Hatanın yönü
    güvenli: cümle **çok** sayılınca tek cümlelik eksenler susar, yani bozuk cümle üretilmez, yalnız o tohumun
    varyant bütçesi dolmaz.
    """
    parcalar, bas = [], 0
    for m in _SENTENCE_SPLIT.finditer(text):
        if text[m.end():m.end() + 1].islower():        # "E. coli", "bkz. şekil": cümle bitmedi
            continue
        parcalar.append(text[bas:m.start()])
        bas = m.end()
    parcalar.append(text[bas:])
    return [p for p in parcalar if p]


def _single_sentence(text: str) -> bool:
    return len(split_sentences(text)) == 1


# ---------------------------------------------------------------- eksenler
def _phrasing(s: str, lang: str) -> list:
    """Aynı isteğin başka söylenişi. **Cümle kırpılmaz:** çok cümleli bir tohumu ilk cümlesine indirmek
    etiketin dayanağını uçurabiliyordu — "İki dizi arasında kaç fark var? Uçtan uca karşılaştır." tohumunda
    ``needle`` etiketini haklı çıkaran tek ipucu ikinci cümledeydi, kırpılmış hâli ``water``'a da uyuyordu
    (Denetçi'nin bulgusu, 2 Oca 2027). Hangi yarının ipucu taşıdığı makine tarafından bilinemez, bu yüzden
    kırpma ekseni kaldırıldı. Bedeli bir tohumun varyant bütçesinin dolmaması olabilir; öyle bir tohum çıkarsa
    ``expand()`` onu ``eksik`` listesine koyar ve ``--check`` "varyant bütçesi dolmadı" diye basar (bugünkü
    sette o liste boş, yani bedel henüz ödenmedi)."""
    out = []
    tek = _single_sentence(s)
    if lang == "tr":
        if _TR_POLITE_RE.search(s):
            out.append(_TR_POLITE_RE.sub(lambda m: _TR_POLITE[m.group(0)], s))
        if tek and s.endswith("?"):
            out.append("Acaba " + _lower_first(s, lang))
        elif tek:
            out.append("Lütfen " + _lower_first(s, lang))
    else:
        if s.startswith("Can you "):
            out.append("Could you " + s[len("Can you "):])
        if s.startswith("What is "):
            out.append("What's " + s[len("What is "):])
        if tek and s.endswith("?"):
            out.append(s[:-1] + ", please?")
        elif tek:
            out.append("Please " + _lower_first(s, lang))
    return out


def _parameters(s: str, _lang: str) -> list:
    out = []
    for group in _PARAM_GROUPS:
        for i, token in enumerate(group):
            if re.search(rf"\b{re.escape(token)}\b", s):
                out.append(re.sub(rf"\b{re.escape(token)}\b", group[(i + 1) % len(group)], s, count=1))
                break
    m = _UNIT_RE.search(s)
    if m:
        alt = next((v for v in _UNIT_VALUES[m.group(3)] if v != m.group(1)), "")
        if alt:
            out.append(s[:m.start(1)] + alt + s[m.end(1):])
    return out


def _typos(s: str, lang: str) -> list:
    out = []
    if lang == "tr":
        folded = s.translate(_FOLD)
        if folded != s:
            out.append(folded)                                    # Türkçe karakter düşmesi
    else:
        noap = s.replace("\u2019", "'").replace("'", "")
        if noap != s:
            out.append(noap)                                      # kesme işareti düşmesi
    bare = s.rstrip(" .?!")
    if bare != s:
        out.append(_lower_first(bare, lang))                       # acele: noktalama yok, küçük harf
    swapped = _transpose(s)
    if swapped:
        out.append(swapped)                                        # iki harfin yer değiştirmesi
    return out


def _transpose(s: str) -> str:
    """En uzun sözcükte 3. ve 4. harfi yer değiştirir (klavyede en sık görülen hata biçimi)."""
    words = _LONG_WORD.findall(s)
    if not words:
        return ""
    w = max(words, key=len)
    swapped = w[:2] + w[3] + w[2] + w[4:]
    return s.replace(w, swapped, 1) if swapped != w else ""


def _abbreviations(s: str, lang: str) -> list:
    out = []
    for short, uzun in _ABBREV[lang]:
        # Kısaltmadan sonra kesme işareti varsa (Tm'i) dokunmuyoruz: ek, açık yazımda bozulur.
        kisa_re = re.compile(rf"\b{re.escape(short)}\b(?!['\u2019])")
        if kisa_re.search(s):
            out.append(kisa_re.sub(uzun, s, count=1))
        uzun_re = re.compile(rf"\b{re.escape(uzun)}\b", re.IGNORECASE)
        if uzun_re.search(s):
            out.append(uzun_re.sub(short, s, count=1))
    return out


_AXIS_FUNCS = {"ifade": _phrasing, "parametre": _parameters, "yazim": _typos, "kisaltma": _abbreviations}


def variants_for(sentence: str, lang: str) -> dict:
    """Bir cümlenin eksen eksen varyant adayları. Seçim değil, aday listesi döner."""
    return {axis: _AXIS_FUNCS[axis](sentence, lang) for axis in AXES}


# Parametre ve kısaltma eksenleri ancak cümlede o şey geçiyorsa aday üretir (her cümlede enzim ya da kısaltma
# yoktur); ifade ve yazım ise neredeyse her cümlede üretir. Tohum başına bütçe 1 olduğunda sırayı yalnız
# döndürürsek seyrek eksenler sete hiç giremez — bu yüzden aday üretebildiklerinde onlar öne alınır.
_SCARCE = ("parametre", "kisaltma")


def _axis_order(sentence: str, kuyruk: dict = None) -> tuple:
    """Eksen sırası cümlenin sha256'sından türer: dağılım çeşitli ama koşular arasında aynı.

    (``hash()`` kullanılmaz; o, süreç başına tuzlanır ve koşuyu tekrarlanamaz yapardı.) Elinde adayı olan
    seyrek eksenler başa alınır; geri kalanı döndürülmüş sırayla gelir.
    """
    k = int(hashlib.sha256(sentence.encode("utf-8")).hexdigest()[:8], 16) % len(AXES)
    donen = AXES[k:] + AXES[:k]
    if not kuyruk:
        return donen
    onde = tuple(a for a in donen if a in _SCARCE and kuyruk.get(a))
    return onde + tuple(a for a in donen if a not in onde)


# ---------------------------------------------------------------- üretim
def expand(records: list, *, problems, per_seed: int = 1, per_label: dict = None) -> tuple:
    """``route`` kayıtlarından varyant kayıtları üretir. ``(varyantlar, eksik_rapor)`` döner.

    ``problems(cumle) -> list`` el yazısı cümlelerin denetimidir (tek kural, tek yer). ``per_seed`` tohum
    başına hedef varyant sayısı, ``per_label`` etiket bazında istisnadır (``ARAÇ YOK`` tohumu az olduğu için
    daha çok varyant ister). Geliştirme kayıtları hiç işlenmez.
    """
    per_label = dict(per_label or {})
    exact_seen, agg_sahip = set(), {}
    for r in records:                                   # geliştirme cümleleri de buraya girer: sızıntı duvarı
        cumle = r["messages"][1]["content"]
        exact_seen.add(exact_key(cumle))
        agg_sahip.setdefault(fold_key(cumle), set()).add(r["id"])

    out, eksik = [], []
    for r in records:
        if r["split"] != "train":
            continue
        butce = int(per_label.get(r["target"], per_seed))
        if butce <= 0:
            continue
        cumle = r["messages"][1]["content"]
        kuyruk = {axis: list(adaylar) for axis, adaylar in variants_for(cumle, r["lang"]).items()}
        sira = _axis_order(cumle, kuyruk)
        # Yazım ekseni tohumun kendi anahtarına düşer (aksansız hâli aynı anahtardır), bu yüzden o anahtar bir
        # kez serbesttir — ama **yalnız** o anahtar başka hiçbir kayda ait değilse. Başka bir cümle (özellikle
        # bir geliştirme cümlesi) aynı anahtarı taşıyorsa serbestlik düşer: sızıntı kapısı budur.
        own_key = fold_key(cumle)
        own = own_key if agg_sahip.get(own_key) == {r["id"]} else None
        secilen = []
        while len(secilen) < butce and any(kuyruk.values()):
            ilerleme = False
            for axis in sira:
                if len(secilen) >= butce:
                    break
                while kuyruk[axis]:
                    aday = " ".join(str(kuyruk[axis].pop(0)).split())
                    ek, ak = exact_key(aday), fold_key(aday)
                    if aday == cumle or ek in exact_seen:
                        continue
                    if ak in agg_sahip and ak != own:   # başka bir cümleyle (geliştirme dahil) çakışıyor
                        continue
                    if problems(aday):                  # el yazısı cümlelerle aynı denetim
                        continue
                    exact_seen.add(ek)
                    agg_sahip.setdefault(ak, set()).add(r["id"])
                    if ak == own:
                        own = None                      # kendi anahtarı bir varyanta verildi, ikincisi yok
                    secilen.append((axis, aday))
                    ilerleme = True
                    break
            if not ilerleme:
                break
        for i, (axis, aday) in enumerate(secilen, 1):
            out.append(_variant_record(r, aday, axis, i))
        if len(secilen) < butce:
            eksik.append(f"{r['id']} [{r['lang']}] {r['target']}: {len(secilen)}/{butce} varyant")
    return out, eksik


def _variant_record(seed: dict, cumle: str, axis: str, n: int) -> dict:
    """Varyant kaydı: tohumun etiketi, dili ve bölmesi aynen; yalnız cümle, kimlik ve meta değişir.

    İbrahim'in sınır vakası kararı (``meta.sinir`` ve gerekçesi ``meta.karar``) **devralınmaz**: o gerekçe
    onun yazdığı cümleye aittir, makine ürettiği söylenişe değil. Devralındığında rapor kararları iki katı
    sayıyordu (Denetçi'nin bulgusu, 2 Oca 2027). ``ikinci_aday`` kalır: belirsizlik cümlenin kendi özelliğidir.
    """
    meta = dict(seed["meta"], kaynak="cesitleme", varyant=axis, tohum=seed["id"])
    meta.pop("sinir", None)
    meta.pop("karar", None)
    mesajlar = [dict(seed["messages"][0]), dict(seed["messages"][1], content=cumle)]
    return dict(seed, id=f"{seed['id']}v{n}", messages=mesajlar, meta=meta)


def axis_counts(records: list) -> dict:
    """Varyant kayıtlarının eksen dağılımı (rapor için)."""
    sayim = {axis: 0 for axis in AXES}
    for r in records:
        axis = r.get("meta", {}).get("varyant")
        if axis in sayim:
            sayim[axis] += 1
    return sayim
