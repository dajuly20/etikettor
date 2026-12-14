#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Rebuild the PNG icons from the SVG sources (needs rsvg-convert; --text additionally needs inkscape).
# 16/24/32 px have their own pixel-tuned simplifications in src/, from 48 px on etikettor.svg is scaled.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
if [[ "${1:-}" == "--text" ]]; then
  echo "etikettor.svg from src/etikettor-text.svg (text -> paths)"
  inkscape src/etikettor-text.svg --export-text-to-path --export-plain-svg --export-filename=etikettor.svg
fi
for s in 16 24 32; do
  echo "etikettor-$s.png  <- src/etikettor-$s.svg"
  rsvg-convert -w "$s" -h "$s" "src/etikettor-$s.svg" -o "etikettor-$s.png"
done
for s in 48 64 128 256; do
  echo "etikettor-$s.png  <- etikettor.svg"
  rsvg-convert -w "$s" -h "$s" etikettor.svg -o "etikettor-$s.png"
done
