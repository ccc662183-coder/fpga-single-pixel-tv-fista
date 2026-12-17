`timescale 1ns/1ps
// Exact dual-axis Q11 rounding by a shared 2Kx17 reciprocal seed and
// two DSP products per component. For n>=2048 write j=n>>k in [2048,4095].
// R[j]=round(2^29/(2*j+1)). For all a<=n, a*R/2^(17+k) differs from
// a*2048/n by <1 (integer certificate in scripts/reciprocal.py).
// Rounding this estimate therefore puts q within 1 of the true answer.
module s8_quotient(
    input wire clk,input wire [17:0] n,input wire [37:0] ab,
    output wire signed [12:0] px,py
);
    wire [2:0] exponent=n[17]?6:n[16]?5:n[15]?4:n[14]?3:n[13]?2:n[12]?1:0;
    reg [2:0] k;
    reg [17:0] n1;
    reg [10:0] addr;
    (* rom_style="block" *) reg [16:0] inverse[0:2047];
    initial $readmemh("inv2048.hex",inverse);
    reg [16:0] seed,seed_q;
    wire [17:0] normalized=n1>>k;
    always @(posedge clk)begin
        k<=exponent;n1<=n;                   // 1
        addr<=normalized[10:0];             // 2
        seed<=inverse[addr];                // 3
        seed_q<=seed;                       // 4
    end
    wire [2:0] k6;
    wire [17:0] n8;
    wire [37:0] a4;
    s8_delay #(.D(5),.W(3)) shift_k(clk,k,k6);
    s8_delay #(.D(7),.W(18)) shift_n(clk,n1,n8);
    s8_delay #(.D(4),.W(38)) shift_abs(clk,ab,a4);
    s8_component ax(clk,seed_q,k6,n8,a4[35:18],a4[37],px);
    s8_component ay(clk,seed_q,k6,n8,a4[17:0],a4[36],py);
endmodule

module s8_component(
    input wire clk,input wire [16:0] seed4,input wire [2:0] k6,
    input wire [17:0] n8,input wire [17:0] a4,input wire sign4,
    output reg signed [12:0] p
);
    (* use_dsp="yes" *) reg [34:0] mul5,mul6;
    reg [18:0] shifted7;
    reg [11:0] q8;
    (* use_dsp="yes" *) reg [19:0] mult9,mult10;
    wire [8:0] a8;
    wire [17:0] n11;
    wire [11:0] q12;
    wire sign13;
    s8_delay #(.D(4),.W(9)) d_a(clk,a4[8:0],a8);
    s8_delay #(.D(3),.W(18)) d_n(clk,n8,n11);
    s8_delay #(.D(4),.W(12)) d_q(clk,q8,q12);
    s8_delay #(.D(9),.W(1)) d_sign(clk,sign4,sign13);
    // True residual lies in [-n,2*n), hence signed 20-bit subtraction
    // modulo 2^20 is exact. It alone decides -1 / 0 / +1 including ties.
    reg [19:0] num9,num10;
    (* use_dsp="no" *) reg [19:0] rem11;
    reg dec12,inc12;
    reg [11:0] corrected13;
    always @(posedge clk)begin
        mul5<=a4*seed4;
        mul6<=mul5;
        shifted7<=mul6[34:16]>>k6;
        q8<=shifted7[12:1]+{11'd0,shifted7[0]};
        num9<={a8,11'b0}+{3'b0,n8[17:1]};
        mult9<=q8*n8;
        mult10<=mult9;num10<=num9;
        rem11<=num10-mult10[19:0];
        dec12<=rem11[19];
        inc12<=!rem11[19] && rem11[18:0]>={1'b0,n11};
        corrected13<=q12+(dec12?12'hfff:{11'd0,inc12});
        p<=sign13 ? -$signed({1'b0,corrected13}) : $signed({1'b0,corrected13});
    end
endmodule
