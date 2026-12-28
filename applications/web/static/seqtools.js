/* LocalBench — pure sequence helpers shared by the browser UI and the node cross-check test
   (validation/ui_transforms_xcheck.py runs these against EMBOSS revseq / transeq).
   Nothing here talks to the network. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.SeqTools = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const PROTEIN = /^[ACDEFGHIKLMNPQRSTVWYBZJXUO*]*$/;
  const NUC = /^[ACGTUNRYSWKMBDHV]*$/;

  /** Parse FASTA (or a bare sequence) into [{name, description, seq}]. Digits/whitespace removed. */
  function parseFasta(text) {
    // BOM and CR-only (old Mac) line endings are normalised instead of merging lines
    const t = String(text || "").replace(/^﻿/, "").replace(/\r\n?/g, "\n").trim();
    if (!t) return [];
    if (!t.startsWith(">")) return [{ name: "dizi", description: "", seq: clean(t) }];
    return t.split(/\n(?=>)/).map(rec => {
      const nl = rec.indexOf("\n");
      const head = (nl < 0 ? rec : rec.slice(0, nl)).slice(1).trim();
      const sp = head.search(/\s/);
      return { name: (sp < 0 ? head : head.slice(0, sp)) || "dizi", description: sp < 0 ? "" : head.slice(sp + 1).trim(),
               seq: clean(nl < 0 ? "" : rec.slice(nl + 1)) };
    });
  }
  // ASCII-only upper-casing: toUpperCase() maps Turkish 'ı' to 'I' and would hide an invalid letter.
  function clean(s) { return String(s).replace(/[\s\d]/g, "").replace(/[a-z]+/g, m => m.toUpperCase()); }

  /** 'dna' when >= 90 % of letters are A/C/G/T/U/N and the alphabet is nucleotide-only, else 'protein'. */
  function detectType(seq) {
    if (!seq) return "protein";
    if (!NUC.test(seq)) return "protein";
    let n = 0;
    for (const c of seq) if ("ACGTUN".includes(c)) n++;
    return n / seq.length >= 0.9 ? "dna" : "protein";
  }
  function invalidChars(seq, type) {
    const re = type === "dna" ? /[ACGTUNRYSWKMBDHV]/g : /[ACDEFGHIKLMNPQRSTVWYBZJXUO*]/g;
    return [...new Set(seq.replace(re, ""))];
  }

  // IUPAC complement (case preserved by caller: sequences are upper-cased on input)
  const COMP = { A: "T", T: "A", U: "A", G: "C", C: "G", R: "Y", Y: "R", S: "S", W: "W", K: "M", M: "K",
                 B: "V", V: "B", D: "H", H: "D", N: "N" };
  function reverseComplement(seq) {
    let out = "";
    for (let i = seq.length - 1; i >= 0; i--) out += COMP[seq[i]] || "N";
    return out;
  }

  // NCBI translation table 1 (standard code), codon order TCAG x TCAG x TCAG.
  const B = "TCAG";
  const AA = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG";
  const CODON = {};
  for (let i = 0; i < 64; i++) CODON[B[i >> 4] + B[(i >> 2) & 3] + B[i & 3]] = AA[i];
  // IUPAC expansion so that ambiguous codons that always give one amino acid translate (as EMBOSS does).
  const EXP = { A: "A", C: "C", G: "G", T: "T", U: "T", R: "AG", Y: "CT", S: "CG", W: "AT", K: "GT", M: "AC",
                B: "CGT", D: "AGT", H: "ACT", V: "ACG", N: "ACGT" };
  function codonAA(c) {
    const a = EXP[c[0]], b = EXP[c[1]], d = EXP[c[2]];
    if (!a || !b || !d) return "X";
    let r = null;
    for (const x of a) for (const y of b) for (const z of d) {
      const v = CODON[x + y + z];
      if (r === null) r = v; else if (r !== v) return "X";
    }
    return r;
  }
  /** Translate frame 1 with the standard code. A trailing partial codon is padded with N (as EMBOSS transeq),
      so 'TC' still gives S and 'C' gives X.
      Ambiguous codons translate only when every expansion gives the same residue (e.g. GCN -> A);
      otherwise 'X'. EMBOSS's table heuristic assigns a few multiply-ambiguous codons (e.g. MGN -> R,
      YTN -> L) that are not unique; LocalBench deliberately reports X there (see UI_DESIGN_REPORT.md). */
  function translate(seq) {
    let out = "";
    let i = 0;
    for (; i + 3 <= seq.length; i += 3) out += codonAA(seq.slice(i, i + 3));
    if (i < seq.length) out += codonAA((seq.slice(i) + "NN").slice(0, 3));
    return out;
  }

  /**
   * Parse an EMBOSS srspair/pair alignment body (needle/water) into exact columns.
   * Returns {a:{name,start,end}, b:{...}, cols:[{a, b, m, ia, ib}]} where ia/ib are 1-based residue
   * numbers in the ORIGINAL sequences (null in a gap), m is the markup char ('|' ':' '.' ' ').
   */
  function parseAlignment(text) {
    const lines = String(text || "").replace(/\r/g, "").split("\n");
    const re = /^(\S+)\s+(\d+)\s+(\S+)\s+(\d+)\s*$/;
    const cols = [];
    let a = null, b = null, ia = null, ib = null;
    for (let i = 0; i < lines.length; i++) {
      const m1 = re.exec(lines[i]);
      if (!m1 || i + 2 >= lines.length) continue;
      const m3 = re.exec(lines[i + 2]);
      if (!m3) continue;
      const col = lines[i].indexOf(m1[3], m1[1].length + m1[2].length);
      const mark = (lines[i + 1] || "").padEnd(col + m1[3].length, " ").slice(col, col + m1[3].length);
      if (!a) { a = { name: m1[1], start: +m1[2] }; b = { name: m3[1], start: +m3[2] }; ia = a.start; ib = b.start; }
      a.end = +m1[4]; b.end = +m3[4];
      for (let k = 0; k < m1[3].length; k++) {
        const ca = m1[3][k], cb = m3[3][k] || "-";
        cols.push({ a: ca, b: cb, m: mark[k] || " ", ia: ca === "-" ? null : ia++, ib: cb === "-" ? null : ib++ });
      }
      i += 2;
    }
    return { a, b, cols };
  }

  function composition(seq) {
    const c = {};
    for (const x of seq) c[x] = (c[x] || 0) + 1;
    return c;
  }

  return { codonAA, parseFasta, detectType, invalidChars, reverseComplement, translate, parseAlignment, composition, CODON };
});
