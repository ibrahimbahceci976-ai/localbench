#!/usr/bin/env bash
# List implicit function declarations / pointer-int conversions gcc 16 reports in EMBOSS sources.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/sources/emboss/EMBOSS-6.6.0"; B="$ROOT/references/emboss-build"
I="-I$S/ajax/core -I$S/ajax/acd -I$S/ajax/ajaxdb -I$S/ajax/graphics -I$S/ajax/ensembl -I$S/ajax/pcre -I$S/ajax/expat -I$S/ajax/zlib -I$S/plplot -I$S/nucleus -I$B/ajax/core -I$B/plplot"
for f in "$S"/ajax/core/*.c "$S"/ajax/acd/*.c "$S"/ajax/graphics/*.c "$S"/nucleus/*.c "$S"/plplot/*.c \
         "$S"/emboss/pepstats.c "$S"/emboss/iep.c "$S"/emboss/needle.c "$S"/emboss/water.c "$S"/emboss/pepinfo.c; do
  gcc -DHAVE_CONFIG_H -DNO_AUTH -std=gnu11 -fsyntax-only -Wimplicit-function-declaration -Wint-conversion \
      -Wincompatible-pointer-types -Wint-to-pointer-cast -Wpointer-to-int-cast $I "$f" 2>&1 \
    | grep -E "warning: (implicit declaration|.*int-conversion|.*incompatible-pointer|cast (to|from) pointer)" \
    | sed "s#$S/##"
done
