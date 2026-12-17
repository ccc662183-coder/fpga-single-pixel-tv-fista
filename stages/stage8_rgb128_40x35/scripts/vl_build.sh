#!/usr/bin/env bash
# Optional Verilator 5 cross-check (Linux/WSL). Vivado/XSim is authoritative.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
dest="$1"
lg="$2"
test "$lg" = 4
mkdir -p "$dest"
cd "$dest"
mkdir -p rtl sim
cp "$src"/rtl/s8*.sv rtl/
cp "$src"/sim/engine_vl.cpp sim/
cp "$src"/data/{mask_16384_rowmajor.mem,fista_beta_q15.hex,inv2048.hex,lane_*.hex,mask_*.hex,packed_rgb128_meas_12288.mem,quality.mem} .
verilator --version
verilator --cc --assert --top-module s8_engine -GLG="$lg" --exe --build -j 1 -CFLAGS "-std=c++17 -O2" \
    --Mdir obj rtl/s8*.sv "$PWD/sim/engine_vl.cpp"
sha256sum rtl/*.sv sim/*.cpp
echo 'PASS vl compile'
