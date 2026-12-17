#!/usr/bin/env bash
# Run from Linux / WSL. Requires scripts/regression.py first.
# An absolute or relative new working directory is required.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
w="$(realpath -m "$1")"
group="$2"
test "$group" = regress || test "$group" = div100
test -s "$src/build/$group/list16.txt"
out="$src/build/vl_$group"
test ! -e "$w" || { echo "Choose a fresh working directory";exit 2; }
mkdir "$out"
mkdir -p "$w/capture" "$w/inputs"
cp -r "$src/build/$group/." "$w/inputs/"
if ! bash "$src/scripts/vl_build.sh" "$w" 4 >"$out/compile.log" 2>&1; then
    tail -15 "$out/compile.log";exit 1
fi
cd "$w"
tr -d '\r' <inputs/list16.txt >jobs.txt
if ! obj/Vs8_engine +save-rgb <jobs.txt >"$out/rtl.log" 2>&1; then
    tail -12 "$out/rtl.log"; exit 1
fi
cp -r capture jobs.txt "$out/"
tail -1 "$out/rtl.log"
