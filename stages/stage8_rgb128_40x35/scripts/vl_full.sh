#!/usr/bin/env bash
# Optional Verilator 5 full UART check, ideal 140 MHz clock with registered CE.
# Includes the real UART RX/TX and byte protocol. No waveform shortcuts.
# The MMCM and BUFGCE primitives are separately checked in XSim.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
work="$1"
mkdir -p "$work"
cd "$work"
mkdir -p rtl sim
cp "$src"/rtl/*.sv "$src"/rtl/*.v rtl/
cp "$src"/sim/tb_uart.sv sim/
cp "$src"/data/{fista_beta_q15.hex,inv2048.hex,lane_16.hex,mask_16.hex,packed_rgb128_meas_12288.mem,quality.mem} .
cp "$src"/build/codec_quality/{lossless_input,lossless_output}.mem .
verilator --version
sha256sum rtl/*.v rtl/*.sv sim/*.sv
# Vivado RTL includes legacy implicit int-to-bit-vector parameter casts.
# Retain all warnings in the log. Fail on compilation errors and assertions.
verilator --binary --timing --assert --top-module tb_uart \
    -DLG=4 -DPROFILE=3 -DMHZ=140 -DLOSSLESS -Wno-fatal \
    --Mdir obj -j 1 rtl/*.v rtl/s8*.sv rtl/rgb128_link.sv sim/tb_uart.sv
echo 'PASS full serial compile'
obj/Vtb_uart
