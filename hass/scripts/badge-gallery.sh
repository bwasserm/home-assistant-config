#!/usr/bin/env bash
set -euo pipefail

GALLERY="/config/www/badge-gallery"
TARGET="/config/www/badge.png"
STATE="/config/.badge-rotate-state"

mapfile -t IMAGES < <(find "$GALLERY" -maxdepth 1 -type f -name '*.png' | sort)

if [[ ${#IMAGES[@]} -eq 0 ]]; then
  echo "No PNG files found in $GALLERY" >&2
  exit 1
fi

last=-1
[[ -f "$STATE" ]] && last=$(<"$STATE")

next=$(( (last + 1) % ${#IMAGES[@]} ))
echo "$next" > "$STATE"

cp -f "${IMAGES[$next]}" "$TARGET"