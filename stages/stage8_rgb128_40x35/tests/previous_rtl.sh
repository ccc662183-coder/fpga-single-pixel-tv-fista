#!/usr/bin/env bash
# Optional paired measurement test. All writes go into fresh test folders.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)/build/prior100"
out="$root/run"
w="$(realpath -m "$1")"
test -s "$root/jobs.txt"
test ! -e "$w"
mkdir "$out"
mkdir -p "$w/capture"
cp -r "$root/inputs" "$w/inputs"
if ! bash "$root/scripts/vl_build.sh" "$w" 4 >"$out/compile.log" 2>&1; then
    tail -20 "$out/compile.log"
    exit 1
fi
cd "$w"
tr -d '\r' <"$root/jobs.txt" >jobs.txt
if ! obj/Vs8_engine +save-rgb <jobs.txt >"$out/rtl.log" 2>&1; then
    tail -8 "$out/rtl.log"
    exit 1
fi
cp -r capture jobs.txt "$out/"
tail -1 "$out/rtl.log"
