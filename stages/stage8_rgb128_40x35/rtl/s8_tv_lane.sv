`timescale 1ns/1ps
// Six-stage divergence and primal path. px is vertical, py horizontal.
// The boxed profile projects each primal onto [0,1] before differentiating.
// All scaling is integer Q11 and negative powers of two round down.
module s8_primal (
    input wire clk,
    input wire signed [15:0] f,
    input wire signed [12:0] px,py,above,left,
    input wire [5:0] lambda,
    input wire boxed,
    output reg signed [15:0] u,
    output reg bad
);
    reg signed [13:0] dx0,dy0;
    reg signed [14:0] div1;
    reg signed [6:0] lam1;
    (* use_dsp="yes" *) reg signed [21:0] w2,w3;
    wire signed [15:0] f2;
    s8_delay #(.W(16),.D(4)) delay_f(clk,f,f2);
    reg signed [16:0] u3;
    always @(posedge clk)begin
        dx0<=px-above;dy0<=py-left;
        div1<=dx0+dy0; lam1<=$signed({1'b0,lambda});
        w2<=div1*lam1;
        w3<=w2;
        u3<=$signed({f2[15],f2})+$signed({{6{w3[21]}},w3[21:11]});
        u<=boxed ? (u3[16]?16'd0:(u3>17'sd2048 ? 16'd2048:u3[15:0])) : u3[15:0];
        bad<=u3[16]^u3[15];
    end
endmodule

// Seven registered stages. Exact truncated division on the full 16-bit
// unsigned |grad| domain, multiplier ceil(2^26/lambda) followed by >>18.
// See exhaustive enumeration in tests/check_constants.py. Previous dual is
// sampled on the gradient cycle and aligned without a second frame read.
module s8_update (
    input wire clk,
    input wire signed [15:0] here,neighbor,
    input wire signed [12:0] p,
    input wire boundary,
    input wire [23:0] reciprocal,
    input wire boxed,
    output reg signed [17:0] candidate,
    output reg overflow
);
    reg signed [16:0] grad;
    reg [15:0] magnitude;
    reg [23:0] c;
    (* use_dsp="yes" *) reg [39:0] mul,mul_q;
    wire [12:0] prev;
    wire neg;
    reg signed [22:0] delta,value;
    s8_delay #(.W(13),.D(5)) delay_p(clk,p,prev);
    s8_delay #(.W(1),.D(3)) delay_neg(clk,grad[16],neg);
    always @(posedge clk)begin
        // p starts zero and stays zero on the Neumann boundary.
        grad<=boundary ? 17'sd0 : $signed({neighbor[15],neighbor})-$signed({here[15],here});
        magnitude<=grad[16] ? -grad[15:0] : grad[15:0];
        c<=reciprocal;
        mul<=magnitude*c;
        mul_q<=mul;
        delta<=neg ? -$signed({1'b0,mul_q[39:18]}) : $signed({1'b0,mul_q[39:18]});
        value<=delta+$signed({{10{prev[12]}},prev});
        candidate<=value[17:0];
        overflow<=boxed ? (value[22:17]!={6{value[17]}}) : (value[22:15]!={8{value[15]}});
    end
endmodule
