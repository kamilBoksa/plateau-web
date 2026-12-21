#!/usr/bin/env bash
# Captures marketing screenshots from a booted simulator running the Plateau
# dev build, then converts them to WebP.
#
# Procedure: sign in to a demo account with Pro, seed it with
# tools/seed-demo.py, relaunch the app, then run this and navigate to each
# screen when prompted. Open the History tab once before the Workout tab
# shot, so the home screen has loaded the finished workouts.
# Requires: cwebp (brew install webp), xcrun simctl, and a booted simulator
# already running the Plateau dev build. Set DEVICE to pick one simulator
# when several are booted.
set -euo pipefail

DEVICE="${DEVICE:-booted}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RAW="$HERE/.screenshots-raw"
OUT="$HERE/../assets/img"

if ! command -v cwebp >/dev/null 2>&1; then
  echo "error: cwebp not found on PATH (install with: brew install webp)" >&2
  exit 1
fi

if ! xcrun simctl list devices | grep -q "(Booted)"; then
  echo "error: no simulator is booted — boot one and launch the Plateau dev build first" >&2
  exit 1
fi

mkdir -p "$RAW" "$OUT"

capture() {
  local slug="$1" prompt="$2"
  read -r -p "Navigate to ${prompt}, then press Enter… "
  xcrun simctl io "$DEVICE" screenshot "$RAW/$slug.png"
  # -q 82 keeps text crisp; -resize brings the 3x capture down to a 603px-wide asset.
  cwebp -quiet -q 82 -resize 603 0 "$RAW/$slug.png" -o "$OUT/shot-$slug.webp"
  echo "  -> $OUT/shot-$slug.webp ($(du -h "$OUT/shot-$slug.webp" | cut -f1))"
}

capture workout   "Next up -> Upper A, with the four Bench Press sets logged"
capture templates "the Workout tab, Next up card visible"
capture stats     "Exercises -> Bench Press -> Stats, period 3M"
capture history   "the History tab, consistency graph and calendar visible"
capture library   "Exercises -> Bench Press -> Instruction"
capture analytics "Analytics -> Volume, range 3M"

echo "Done. Raw PNGs kept in $RAW (git-ignored)."
