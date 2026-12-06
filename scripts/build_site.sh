#!/usr/bin/env sh
# Assemble the static site that Firebase Hosting publishes.
# Only files the app actually loads at runtime go in: the rest of the
# repository (Python service, Firestore functions, tests) stays private.
set -e

OUT="${1:-dist}"

rm -rf "$OUT"
mkdir -p "$OUT"

for f in index.html app.js style.css docs.html emails.json; do
  if [ -f "$f" ]; then
    cp "$f" "$OUT/"
  else
    echo "missing $f" >&2
    exit 1
  fi
done

# Static brand assets (logo, favicon) the page loads.
if [ -d assets ]; then
  mkdir -p "$OUT/assets"
  for a in assets/*; do
    [ -f "$a" ] && cp "$a" "$OUT/assets/"
  done
fi

# Never let a local dev or tooling directory ride along.
find "$OUT" -name '.*' -prune -exec rm -rf {} + 2>/dev/null || true

echo "built $OUT: $(ls -1 "$OUT" | tr '\n' ' ')"
