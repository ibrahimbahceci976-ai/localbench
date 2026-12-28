#!/usr/bin/env bash
# Build EMBOSS transeq + revseq ONLY as cross-check references for the UI's client-side DNA transforms
# (reverse complement, translation). They are not registered as LocalBench tools.
# Run with: powershell -File tools\msys.ps1 "bash tools/build_xcheck.sh"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
B="$ROOT/references/emboss-build"
S="$ROOT/sources/emboss/EMBOSS-6.6.0"
F="-O2 -std=gnu11 -fcommon -Wno-error=implicit-function-declaration -Wno-error=incompatible-pointer-types -Wno-error=int-conversion -Wno-error=implicit-int -w"
I="-I$S/ajax/core -I$S/ajax/acd -I$S/ajax/ajaxdb -I$S/ajax/graphics -I$S/ajax/ensembl -I$S/ajax/pcre -I$S/ajax/expat -I$S/ajax/zlib -I$S/plplot -I$S/nucleus -I$B/ajax/core"
OUT="$ROOT/references/emboss-xcheck/bin"
mkdir -p "$OUT"
cd "$B"
for t in transeq revseq; do
  make -C emboss CFLAGS="$F" CPPFLAGS="$I" "$t.exe"
  if [ -f "emboss/.libs/$t.exe" ]; then cp "emboss/.libs/$t.exe" "$OUT/"; else cp "emboss/$t.exe" "$OUT/"; fi
done
ls -la "$OUT"
