`timescale 1ns / 1ps
// Stage-7B adaptation of the frozen Stage-4C FWHT BRAM core.
// Use LOG2_POINTS=14 for 128x128 images (16384 samples, signed S32.F11).
// The underlying fwht_inplace.v source is byte-for-byte identical to Stage-4C.
// Normalization implements W=H_N/sqrt(N), for N=2^LOG2_POINTS,
// where LOG2_POINTS is even. The right shift is ARITHMETIC and floors negatives.
// This is a standalone block; it is not a 128x128 FISTA pipeline.
module fwht_q11_stage7b #(
    parameter integer LOG2_POINTS = 14,
    parameter integer NORMALIZATION_SHIFT = LOG2_POINTS / 2
) (
    input wire clk,
    input wire rst_n,
    input wire start,
    output wire ready,
    output wire done,
    input wire ext_we,
    input wire [LOG2_POINTS-1:0] ext_addr,
    input wire signed [31:0] ext_wdata_s32,
    output wire signed [31:0] ext_rdata_raw_s32,
    output wire signed [31:0] ext_rdata_norm_s32
);
    fwht_inplace #(
        .LOG2_POINTS(LOG2_POINTS),
        .POINTS(1 << LOG2_POINTS),
        .DATA_WIDTH(32)
    ) u_fwht (
        .clk(clk), .rst_n(rst_n), .start(start),
        .ready(ready), .done(done),
        .ext_we(ext_we), .ext_addr(ext_addr),
        .ext_wdata(ext_wdata_s32),
        .ext_rdata(ext_rdata_raw_s32)
    );

    // 128x128: >>>7; 64x64: >>>6. Negative input must be sign extended.
    assign ext_rdata_norm_s32 = ext_rdata_raw_s32 >>> NORMALIZATION_SHIFT;
endmodule
