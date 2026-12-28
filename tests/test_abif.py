"""localbench.abif: the read-only ABIF (.ab1) reader, against Biopython and against deliberately broken files.

Two real instrument traces (tests/data/abi, from the Biopython test suite) are the oracle for "does this
reader get the same answer as an independent parser". The synthetic trace written by examples_data is the
oracle for "does it get the answer we *planted*", which a real file cannot give: nobody knows the true
sequence behind a vendor chromatogram.

The malformed-file tests matter as much as the correctness ones: this reader is handed uploads, so every
truncation and every absurd count must raise AbifError rather than read past the buffer or allocate.
"""
import io
import struct

import pytest

from localbench import abif
from localbench.fsutil import ROOT
from localbench.native import examples_data

REAL = ROOT / "tests" / "data" / "abi"
needs_real = pytest.mark.skipif(not (REAL / "3730.ab1").exists(), reason="real .ab1 test data not present")


def bio_record(data, fmt="abi"):
    SeqIO = pytest.importorskip("Bio.SeqIO")
    return SeqIO.read(io.BytesIO(data), fmt)


@pytest.fixture(scope="module")
def demo():
    return examples_data.sanger_demo_trace()


# ---------------------------------------------------------------- the file the UI ships
def test_the_demo_trace_is_a_valid_abif_file_the_reader_round_trips(demo):
    assert abif.is_abif(demo) and abif.version(demo) == 101
    entries = abif.directory(demo)
    tags = {e["tag"] for e in entries}
    # every tag the reader interprets for a chromatogram must be there, including both PBAS/PCON channels
    assert {"PBAS1", "PBAS2", "PCON1", "PCON2", "PLOC1", "PLOC2", "FWO_1",
            "DATA9", "DATA10", "DATA11", "DATA12", "SMPL1", "RUND1", "RUNT1"} <= tags
    assert all(e["element_size"] > 0 and e["elements"] >= 0 for e in entries)
    # four bytes or fewer live inside the directory entry; FWO_1 is exactly four
    fwo = next(e for e in entries if e["tag"] == "FWO_1")
    assert fwo["inline"] is True and abif.decode(demo, fwo) == "GATC"

    trace = abif.read_trace(demo)
    assert trace["warnings"] == []                       # a well-formed file must not need an excuse
    assert len(trace["sequence"]) == len(trace["qualities"]) == len(trace["peak_positions"])
    assert trace["channel_used"] == "PBAS2" and trace["quality_tag"] == "PCON2"
    assert set(trace["channels"]) == set("ACGT")
    assert trace["points"] == min(len(v) for v in trace["channels"].values())
    assert trace["sample"] == examples_data.SANGER_DEMO_NAME
    assert trace["run_start"].startswith("2026-12-25")
    assert trace["well"] == "A01" and trace["lane"] == 1


def test_the_demo_trace_contains_exactly_what_was_planted(demo):
    """The synthetic file is the only trace whose true answer is known, so the planted facts are asserted."""
    trace = abif.read_trace(demo)
    ref = examples_data.sanger_reference_sequence()
    lead, start, length = (examples_data.SANGER_LEADER_NT, examples_data.SANGER_READ_START,
                           examples_data.SANGER_READ_LENGTH)
    window = trace["sequence"][lead:lead + length]
    expect = list(ref[start:start + length])
    expect[examples_data.SANGER_VARIANT_OFFSET] = {"A": "T", "T": "A", "C": "G",
                                                   "G": "C"}[expect[examples_data.SANGER_VARIANT_OFFSET]]
    assert window == "".join(expect)
    # the planted substitution is the only difference between the good window and the reference
    diffs = [i for i, (a, b) in enumerate(zip(window, ref[start:start + length])) if a != b]
    assert diffs == [examples_data.SANGER_VARIANT_OFFSET]
    # the ends are below the trim threshold and the middle is well above it
    assert max(trace["qualities"][:lead]) < 13 <= min(trace["qualities"][lead + 20:lead + length - 70])
    assert max(trace["qualities"][lead + length:]) < 13
    # the tallest channel at each called peak is the called base, inside the good window
    for i in range(lead + 5, lead + length - 70, 37):
        pos = trace["peak_positions"][i]
        tallest = max("ACGT", key=lambda b: trace["channels"][b][pos])
        assert tallest == trace["sequence"][i]


def test_the_demo_trace_is_deterministic():
    examples_data.sanger_demo_trace.cache_clear()
    a = examples_data.sanger_demo_trace()
    examples_data.sanger_demo_trace.cache_clear()
    b = examples_data.sanger_demo_trace()
    assert a == b and len(a) > 20_000


def test_biopython_reads_the_demo_trace_identically(demo):
    rec = bio_record(demo)
    trace = abif.read_trace(demo)
    assert str(rec.seq).upper() == trace["sequence"]
    assert list(rec.letter_annotations["phred_quality"]) == trace["qualities"]


# ---------------------------------------------------------------- real instrument files
@needs_real
@pytest.mark.parametrize("name,sample,model", [("3730.ab1", "226032_C-ME-18_pCAGseqF", "3730"),
                                               ("310.ab1", "D11F", "310 ")])
def test_real_traces_match_biopython_base_for_base(name, sample, model):
    data = (REAL / name).read_bytes()
    trace = abif.read_trace(data)
    rec = bio_record(data)
    assert str(rec.seq).upper() == trace["sequence"]
    assert list(rec.letter_annotations["phred_quality"]) == trace["qualities"]
    assert trace["sample"] == sample and trace["model"].strip() == model.strip()
    assert trace["points"] > len(trace["sequence"])      # a chromatogram has several points per called base
    assert trace["warnings"] == []


@needs_real
def test_the_field_report_separates_read_present_and_unknown_tags():
    data = (REAL / "3730.ab1").read_bytes()
    trace = abif.read_trace(data)
    rep = abif.field_report(data, trace)
    assert rep["preserved"] and rep["unknown"]
    names = {line.split(" ", 1)[0] for line in rep["preserved"]}
    assert {"PBAS2", "PCON2", "DATA9"} <= names
    # everything in the file must land in exactly one bucket, and the counts must add up to the file
    buckets = [line.split(" ", 1)[0] for group in ("preserved", "unsupported", "unknown") for line in rep[group]]
    assert len(buckets) == len(trace["tags_present"])
    c = rep["counts"]
    assert c["in_file"] == len(trace["tags_present"]) == c["preserved"] + c["unsupported"] + c["unknown"]
    assert rep["lost"] == ["hiçbiri: dosya salt okunur açıldı ve değiştirilmedi"]


# ---------------------------------------------------------------- Mott trim and Phred arithmetic
def test_phred_error_is_the_published_definition():
    assert abif.phred_error(0) == pytest.approx(1.0)
    assert abif.phred_error(10) == pytest.approx(0.1)
    assert abif.phred_error(20) == pytest.approx(0.01)
    assert abif.phred_error(60) == pytest.approx(1e-6)


def test_mott_trim_keeps_the_maximum_scoring_segment():
    # 10 bad bases, 30 good ones, 10 bad ones: the trim must return exactly the good run
    q = [2] * 10 + [40] * 30 + [2] * 10
    assert abif.mott_trim(q, 0.05, 20) == (10, 40)
    # a run shorter than min_length is refused outright rather than returned as a short read
    assert abif.mott_trim([2] * 10 + [40] * 10 + [2] * 10, 0.05, 20) == (0, 0)
    # no usable base at all
    assert abif.mott_trim([2] * 50, 0.05, 20) == (0, 0)
    assert abif.mott_trim([], 0.05, 20) == (0, 0)
    # a stricter cutoff demands better bases. Q14 (error 0.0398) passes at cutoff 0.05 and fails at 0.01;
    # Q13 (0.0501) already fails at 0.05, which is where the usual "Q20 window" rule of thumb comes from
    assert abif.mott_trim([14] * 40, 0.05, 20) == (0, 40)
    assert abif.mott_trim([14] * 40, 0.01, 20) == (0, 0)
    assert abif.mott_trim([13] * 40, 0.05, 20) == (0, 0)
    assert abif.mott_trim([25] * 40, 0.01, 20) == (0, 40)


@needs_real
def test_mott_trim_is_biopython_abi_trim_plus_its_dropped_last_base():
    """Biopython slices up to its argmax, so it loses that base. Measured here, not hidden."""
    data = (REAL / "3730.ab1").read_bytes()
    trace = abif.read_trace(data)
    start, end = abif.mott_trim(trace["qualities"], 0.05, 20)
    bio = str(bio_record(data, "abi-trim").seq).upper()
    assert bio == trace["sequence"][start:end - 1]
    assert len(bio) == (end - start) - 1


# ---------------------------------------------------------------- malformed input
def test_a_file_that_is_not_abif_is_refused():
    assert not abif.is_abif(b"RIFF....")
    with pytest.raises(abif.AbifError):
        abif.version(b"RIFF....")
    with pytest.raises(abif.AbifError):
        abif.directory(b"not an ab1 file at all")


def test_truncation_anywhere_raises_instead_of_reading_past_the_buffer(demo):
    for cut in (4, 6, 20, 33, 100, len(demo) // 2, len(demo) - 29):
        with pytest.raises(abif.AbifError):
            abif.read_trace(demo[:cut])


def test_a_lying_directory_is_refused(demo):
    head = bytearray(demo[:34])
    name, number, etype, esize, count, size, offset, handle = struct.unpack(">4sIHHIIIi", bytes(head[6:34]))
    assert name == b"tdir" and esize == abif.ENTRY_SIZE

    def rewrite(**kw):
        f = dict(name=name, number=number, etype=etype, esize=esize, count=count, size=size, offset=offset)
        f.update(kw)
        patched = bytearray(demo)
        patched[6:34] = struct.pack(">4sIHHIIIi", f["name"], f["number"], f["etype"], f["esize"], f["count"],
                                    f["size"], f["offset"], handle)
        return bytes(patched)

    with pytest.raises(abif.AbifError):                      # root entry is not 'tdir'
        abif.directory(rewrite(name=b"xdir"))
    with pytest.raises(abif.AbifError):                      # absurd number of entries
        abif.directory(rewrite(count=abif.MAX_ENTRIES + 1))
    with pytest.raises(abif.AbifError):                      # directory entry size the format forbids
        abif.directory(rewrite(esize=26))
    with pytest.raises(abif.AbifError):                      # directory points outside the file
        abif.directory(rewrite(offset=len(demo) + 1000))


def test_an_entry_claiming_more_elements_than_the_file_holds_is_refused(demo):
    entries = abif.directory(demo)
    data9 = next(e for e in entries if e["tag"] == "DATA9")
    idx = entries.index(data9)
    root = struct.unpack(">4sIHHIIIi", demo[6:34])
    dir_off = root[6]
    patched = bytearray(demo)
    at = dir_off + abif.ENTRY_SIZE * idx
    n, num, t, es, _cnt, _sz, off, h = struct.unpack(">4sIHHIIIi", bytes(patched[at:at + abif.ENTRY_SIZE]))
    patched[at:at + abif.ENTRY_SIZE] = struct.pack(">4sIHHIIIi", n, num, t, es, 10_000_000, 20_000_000, off, h)
    with pytest.raises(abif.AbifError):
        abif.read_trace(bytes(patched))


def test_a_file_without_base_calls_is_refused():
    """A chromatogram with no PBAS tag cannot be analysed, and must say so instead of returning nothing."""
    items = [("FWO_", 1, 2, 1, 4, b"GATC"), ("SMPL", 1, 18, 1, 5, bytes([4]) + b"test")]
    with pytest.raises(abif.AbifError):
        abif.read_trace(examples_data._abif_bytes(items))


def test_missing_optional_tags_are_reported_as_warnings_not_hidden():
    """PBAS1 only, no quality, no peaks, no channels: readable, but every gap is named."""
    seq = "ACGTACGTACGTACGTACGT"
    items = [("PBAS", 1, 2, 1, len(seq), seq.encode()), ("FWO_", 1, 2, 1, 4, b"GATC")]
    trace = abif.read_trace(examples_data._abif_bytes(items))
    assert trace["sequence"] == seq and trace["qualities"] == [] and trace["peak_positions"] == []
    joined = " | ".join(trace["warnings"])
    assert "PBAS2" in joined and "PCON" in joined and "PLOC" in joined
    assert trace["channel_used"] == "PBAS1"
