"""Read-only ABIF (``.ab1``) Sanger trace reader, standard library only.

ABIF is the Applied Biosystems instrument file format: a 128-byte header followed by a directory of 28-byte
entries, each naming a four-character tag plus a number (``PBAS1``, ``PBAS2``, ``DATA9`` …) and pointing at
its payload. Items of four bytes or fewer are stored inside the directory entry itself.

The format is documented by the vendor ("Applied Biosystems Genetic Analysis Data File Format", ABIF
specification, 2006/2009). This module implements that specification directly rather than importing a
parser, for the same reason as :mod:`localbench.native.align`: the portable package carries no wheel it does not
need. Biopython's ``Bio.SeqIO`` ``abi`` parser reads the same files and is used as the *independent oracle*
in the test suite, never at run time.

What the reader is careful about:

* **It never writes.** Every function takes ``bytes`` and returns new objects.
* **Every offset is bounds-checked** before it is followed, so a truncated or hostile file raises
  ``ValueError`` instead of reading past the buffer or allocating gigabytes.
* **Tags it does not interpret are still listed** (``directory()``), so the field report can say "present,
  not read" rather than pretending the file held nothing else.
* **Base calls come from the edited channel when there is one.** Instruments write the called sequence twice:
  ``PBAS1`` is the analysed call and ``PBAS2`` the (possibly operator-edited) one. Biopython reads ``PBAS2``;
  this reader does the same and says so in ``channel_used``.
"""
from __future__ import annotations

import datetime
import struct

MAGIC = b"ABIF"
ENTRY_SIZE = 28
MAX_ENTRIES = 20_000
MAX_ELEMENTS = 20_000_000

# ABIF element types that carry a meaning for us; anything else is returned as raw bytes.
_FIXED = {1: ("b", 1), 2: ("c", 1), 3: ("H", 2), 4: ("h", 2), 5: ("i", 4), 7: ("f", 4), 8: ("d", 8)}
TYPE_NAMES = {1: "byte", 2: "char", 3: "word", 4: "short", 5: "long", 6: "rational", 7: "float",
              8: "double", 10: "date", 11: "time", 12: "thumb", 13: "bool", 14: "point", 15: "rect",
              16: "vPoint", 17: "vRect", 18: "pString", 19: "cString", 20: "tag"}

# the tags this reader interprets, with a short human label (used by the field report)
KNOWN_TAGS = {
    "PBAS1": "base calls (analysed)", "PBAS2": "base calls (edited; the one read)",
    "PCON1": "per-base quality (analysed)", "PCON2": "per-base quality (edited; the one read)",
    "PLOC1": "peak positions (analysed)", "PLOC2": "peak positions (edited; the one read)",
    "FWO_1": "channel-to-base order", "DATA1": "raw channel 1", "DATA2": "raw channel 2",
    "DATA3": "raw channel 3", "DATA4": "raw channel 4", "DATA9": "analysed channel 1",
    "DATA10": "analysed channel 2", "DATA11": "analysed channel 3", "DATA12": "analysed channel 4",
    "SMPL1": "sample name", "MODL1": "instrument model", "MCHN1": "instrument name",
    "RUND1": "run start date", "RUND2": "run stop date", "RUNT1": "run start time", "RUNT2": "run stop time",
    "DySN1": "dye set name", "LANE1": "capillary/lane", "TUBE1": "well", "CMNT1": "comment",
    "SVER1": "data collection version", "PDMF1": "mobility file", "GTyp1": "gel type",
}


class AbifError(ValueError):
    """Malformed ABIF file. A plain ValueError subclass so existing 400-mapping keeps working."""


def _need(data: bytes, start: int, length: int, what: str) -> bytes:
    if start < 0 or length < 0 or start + length > len(data):
        raise AbifError(f"{what}: {length} bayt {start} konumundan okunamıyor (dosya {len(data)} bayt)")
    return data[start:start + length]


def is_abif(data: bytes) -> bool:
    return data[:4] == MAGIC


def version(data: bytes) -> int:
    """File format version as the integer the header carries (101 = v1.01)."""
    if not is_abif(data):
        raise AbifError("dosya ABIF değil (ilk dört bayt 'ABIF' olmalı)")
    return struct.unpack(">H", _need(data, 4, 2, "sürüm"))[0]


def directory(data: bytes) -> list[dict]:
    """Every directory entry, in file order, without following the payload offsets.

    Each entry is ``{"tag", "name", "number", "type", "type_name", "element_size", "elements", "size",
    "offset", "inline"}``. ``tag`` is the ``name + number`` key used everywhere else.
    """
    if not is_abif(data):
        raise AbifError("dosya ABIF değil (ilk dört bayt 'ABIF' olmalı)")
    name, _number, _etype, esize, count, _size, offset, _handle = struct.unpack(
        ">4sIHHIIIi", _need(data, 6, ENTRY_SIZE, "kök dizin girdisi"))
    if name != b"tdir":
        raise AbifError(f"kök dizin girdisi 'tdir' değil ({name!r})")
    if count > MAX_ENTRIES:
        raise AbifError(f"dizin çok büyük ({count} girdi > {MAX_ENTRIES})")
    if esize != ENTRY_SIZE:
        raise AbifError(f"dizin girdisi {esize} bayt; ABIF {ENTRY_SIZE} bayt olmasını gerektirir")
    out = []
    for i in range(count):
        raw = _need(data, offset + ENTRY_SIZE * i, ENTRY_SIZE, f"dizin girdisi {i + 1}")
        n, num, t, es, cnt, sz, off, _h = struct.unpack(">4sIHHIIIi", raw)
        label = n.decode("latin-1").rstrip("\x00")
        out.append({"tag": f"{label}{num}", "name": label, "number": num, "type": t,
                    "type_name": TYPE_NAMES.get(t, f"user({t})" if t >= 1024 else f"type{t}"),
                    "element_size": es, "elements": cnt, "size": sz, "offset": off, "inline": sz <= 4,
                    # an item of four bytes or fewer is stored in the dataoffset field itself, left-aligned
                    "inline_bytes": raw[20:24]})
    return out


def _payload(data: bytes, entry: dict) -> bytes:
    if entry["inline"]:
        return entry["inline_bytes"][:entry["size"]]
    return _need(data, entry["offset"], entry["size"], f"{entry['tag']} verisi")


def decode(data: bytes, entry: dict):
    """One entry's value, typed. Unknown types come back as the raw ``bytes``."""
    raw = _payload(data, entry)
    t, count = entry["type"], entry["elements"]
    if count > MAX_ELEMENTS:
        raise AbifError(f"{entry['tag']} çok fazla öğe bildiriyor ({count})")
    if t == 2:                                   # char: ASCII text
        return raw.decode("latin-1")
    if t == 18:                                  # pString: first byte is the length
        return raw[1:1 + raw[0]].decode("latin-1") if raw else ""
    if t == 19:                                  # cString: NUL terminated
        return raw.split(b"\x00", 1)[0].decode("latin-1")
    if t in _FIXED:
        code, size = _FIXED[t]
        n = min(count, len(raw) // size)
        vals = list(struct.unpack(f">{n}{code}", raw[:n * size]))
        return vals[0] if n == 1 and entry["elements"] == 1 else vals
    if t == 10 and len(raw) >= 4:                # date: int16 year, uint8 month, uint8 day
        y, mo, d = struct.unpack(">hBB", raw[:4])
        return f"{y:04d}-{mo:02d}-{d:02d}"
    if t == 11 and len(raw) >= 4:                # time: hour, minute, second, hundredth
        h, mi, s, cs = struct.unpack(">4B", raw[:4])
        return f"{h:02d}:{mi:02d}:{s:02d}.{cs:02d}"
    if t == 13:
        return bool(raw[0]) if raw else False
    return raw


def tags(data: bytes) -> dict:
    """``{tag: decoded value}`` for every directory entry. Later duplicates win, as in the file order."""
    out = {}
    for e in directory(data):
        out[e["tag"]] = decode(data, e)
    return out


def read_trace(data: bytes) -> dict:
    """High-level view of one trace: calls, qualities, peak positions, the four channels and the metadata.

    Returns ``{"sequence", "qualities", "peak_positions", "channel_order", "channels", "sample", "model",
    "instrument", "run_start", "dye_set", "lane", "well", "comment", "software", "channel_used",
    "points", "version", "warnings", "tags_present", "tags_read"}``. Missing optional tags are reported in
    ``warnings`` and come back as ``None`` or empty, never as a silent zero.
    """
    entries = directory(data)
    present = [e["tag"] for e in entries]
    value = {e["tag"]: decode(data, e) for e in entries}
    warnings: list[str] = []

    seq_tag = "PBAS2" if "PBAS2" in value else "PBAS1" if "PBAS1" in value else None
    if seq_tag is None:
        raise AbifError("dosyada baz çağrısı yok (PBAS1/PBAS2 etiketi bulunamadı)")
    sequence = _as_text(value[seq_tag]).upper()
    if seq_tag == "PBAS1":
        warnings.append("düzenlenmiş baz çağrısı (PBAS2) yok; analiz edilen çağrı (PBAS1) okundu")

    qual_tag = "PCON2" if "PCON2" in value else "PCON1" if "PCON1" in value else None
    qualities = [int(q) & 0xFF for q in _as_list(value[qual_tag])] if qual_tag else []
    if not qual_tag:
        warnings.append("dosyada baz kalitesi yok (PCON1/PCON2 etiketi bulunamadı); kalite süzgeci uygulanamaz")
    elif len(qualities) != len(sequence):
        warnings.append(f"kalite dizisi {len(qualities)} değer taşıyor, baz çağrısı {len(sequence)} baz; "
                        "kısa olana göre kırpıldı")
        k = min(len(qualities), len(sequence))
        sequence, qualities = sequence[:k], qualities[:k]

    loc_tag = "PLOC2" if "PLOC2" in value else "PLOC1" if "PLOC1" in value else None
    peaks = [int(p) for p in _as_list(value[loc_tag])] if loc_tag else []
    if not loc_tag:
        warnings.append("tepe konumları (PLOC) yok; kromatogram çizilemez")

    order = _as_text(value.get("FWO_1", "")).upper() or "GATC"
    if sorted(order) != sorted("ACGT"):
        warnings.append(f"kanal sırası (FWO_1) beklenmedik: {order!r}; varsayılan GATC kullanıldı")
        order = "GATC"
    channels: dict[str, list] = {}
    analysed = [f"DATA{i}" for i in (9, 10, 11, 12)]
    if all(t in value for t in analysed):
        for base, tag in zip(order, analysed):
            channels[base] = [int(v) for v in _as_list(value[tag])]
    else:
        warnings.append("analiz edilmiş kanallar (DATA9-12) eksik; ham kanallar (DATA1-4) okundu")
        raw_tags = [f"DATA{i}" for i in (1, 2, 3, 4)]
        if all(t in value for t in raw_tags):
            for base, tag in zip(order, raw_tags):
                channels[base] = [int(v) for v in _as_list(value[tag])]
        else:
            warnings.append("dosyada iz verisi yok; yalnız baz çağrısı ve kalite kullanılabilir")

    points = min((len(v) for v in channels.values()), default=0)
    if channels and len({len(v) for v in channels.values()}) > 1:
        warnings.append("kanallar farklı uzunlukta; en kısasına göre kesildi")
        channels = {k: v[:points] for k, v in channels.items()}
    if peaks and points and max(peaks) >= points:
        warnings.append("bazı tepe konumları iz verisinin dışında; bu bazlar kromatogramda gösterilmez")

    out = {"sequence": sequence, "qualities": qualities, "peak_positions": peaks,
           "channel_order": order, "channels": channels, "points": points,
           "sample": _text_or_none(value.get("SMPL1")), "model": _text_or_none(value.get("MODL1")),
           "instrument": _text_or_none(value.get("MCHN1")), "dye_set": _text_or_none(value.get("DySN1")),
           "comment": _text_or_none(value.get("CMNT1")), "software": _text_or_none(value.get("SVER1")),
           "mobility_file": _text_or_none(value.get("PDMF1")),
           "lane": value.get("LANE1") if isinstance(value.get("LANE1"), int) else None,
           "well": _text_or_none(value.get("TUBE1")),
           "run_start": _timestamp(value.get("RUND1"), value.get("RUNT1")),
           "channel_used": seq_tag, "quality_tag": qual_tag, "peak_tag": loc_tag,
           "version": version(data), "warnings": warnings,
           "tags_present": present, "tags_read": sorted({seq_tag, qual_tag, loc_tag} - {None})}
    return out


def _as_text(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, bytes):
        return v.decode("latin-1")
    if isinstance(v, list):
        return "".join(chr(int(x) & 0xFF) for x in v)
    return "" if v is None else str(v)


def _as_list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, (bytes, bytearray)):
        return list(v)
    if isinstance(v, int):
        return [v]
    if isinstance(v, str):
        return [ord(c) for c in v]
    return []


def _text_or_none(v):
    s = _as_text(v).strip().strip("\x00")
    return s or None


def _timestamp(date_v, time_v):
    """ISO timestamp from the RUND/RUNT pair, or whichever half is present."""
    d, t = _as_text(date_v).strip(), _as_text(time_v).strip()
    if d and t:
        return f"{d}T{t}"
    return d or t or None


def field_report(data: bytes, trace: dict) -> dict:
    """Which tags were interpreted, which were recognised but ignored, and which are undocumented here."""
    preserved, unsupported, unknown = [], [], []
    read = set(trace["tags_read"]) | {"FWO_1"} | {f"DATA{i}" for i in (9, 10, 11, 12) if trace["channels"]}
    meta = {"SMPL1": trace["sample"], "MODL1": trace["model"], "MCHN1": trace["instrument"],
            "DySN1": trace["dye_set"], "RUND1": trace["run_start"], "RUNT1": trace["run_start"],
            "CMNT1": trace["comment"], "SVER1": trace["software"], "PDMF1": trace["mobility_file"],
            "TUBE1": trace["well"]}
    read |= {k for k, v in meta.items() if v is not None}
    for tag in trace["tags_present"]:
        label = KNOWN_TAGS.get(tag)
        if tag in read:
            preserved.append(f"{tag} ({label or 'okundu'})")
        elif label:
            unsupported.append(f"{tag} ({label}) — okunmadı")
        else:
            unknown.append(f"{tag} — bu okuyucuda tanımlı değil")
    return {"preserved": preserved, "unsupported": unsupported, "unknown": unknown,
            "lost": ["hiçbiri: dosya salt okunur açıldı ve değiştirilmedi"],
            "counts": {"in_file": len(trace["tags_present"]), "preserved": len(preserved),
                       "unsupported": len(unsupported), "unknown": len(unknown)}}


def phred_error(q: int) -> float:
    """Phred quality -> error probability, 10 ** (-Q/10) (Ewing & Green 1998)."""
    return 10.0 ** (-max(0, int(q)) / 10.0)


def mott_trim(qualities: list, cutoff: float = 0.05, min_length: int = 20) -> tuple:
    """Richard Mott's modified trimming, as used by phred and by Biopython's ``abi-trim``.

    Each base gets a score ``cutoff - error_probability``; the window with the highest running sum is kept.
    Returns ``(start, end)`` as a 0-based half-open window, or ``(0, 0)`` when nothing passes.
    """
    n = len(qualities)
    if n == 0 or n < min_length:
        return (0, 0)
    running = 0.0
    best_sum, best = 0.0, (0, 0)
    start = 0
    for i, q in enumerate(qualities):
        running += cutoff - phred_error(q)
        if running < 0:
            running, start = 0.0, i + 1
            continue
        if running > best_sum:
            best_sum, best = running, (start, i + 1)
    if best[1] - best[0] < min_length:
        return (0, 0)
    return best
