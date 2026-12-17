`timescale 1ns/1ps
// Fully pipelined Euclidean unit-ball projection. Q11 dual, 18-bit
// candidate. One (vx,vy) per clock; 36 registered stages. No approximation.
// n=max(2048,isqrt(x*x+y*y)) implicitly implements the inside-circle path.
// abs(x)<=n implies the quotient has one integer and eleven fractional bits.
// An exact integer correction after the reciprocal estimate resolves ties.
module s8_project (
    input wire clk, rst, valid_i,
    input wire signed [17:0] vx,vy,
    output wire valid_o, output wire signed [12:0] px,py
);
    reg [35:0] v;
    always @(posedge clk) if(rst) v<=0; else v<={v[34:0],valid_i};
    assign valid_o=v[35];

    reg signed [17:0] x0,y0;
    (* use_dsp="yes" *) reg [35:0] sx,sy;
    reg [35:0] sum;
    reg [37:0] ax1,ax2;
    always @(posedge clk) begin
        if(valid_i) begin x0<=vx; y0<=vy; end
        sx<=x0*x0;
        sy<=y0*y0;
        ax1<={x0[17],y0[17],x0[17] ? -x0 : x0,y0[17] ? -y0 : y0};
        sum<=sx+sy;
        ax2<=ax1;
    end

    // Digit recurrence consumes two radicand bits and generates one root
    // bit per stage. After each step 0 <= rem < 2*root+1.
    wire [35:0] rad [0:18];
    wire [17:0] root [0:18];
    wire [18:0] rems [0:18];
    assign rad[0]=sum; assign root[0]=0; assign rems[0]=0;
    genvar j;
    generate for(j=0;j<18;j=j+1) begin : sqrt_bit
        wire [20:0] candidate={rems[j],rad[j][35:34]};
        wire [21:0] diff={1'b0,candidate}-{2'b00,root[j],2'b01};
        wire take=~diff[21];
        reg [35:0] bits_q;
        reg [17:0] root_q;
        reg [18:0] rem_q;
        always @(posedge clk) begin
            bits_q<=rad[j]<<2;
            root_q<={root[j][16:0],take};
            rem_q<=take?diff[18:0]:candidate[18:0];
        end
        assign rad[j+1]=bits_q;
        assign root[j+1]=root_q;
        assign rems[j+1]=rem_q;
    end endgenerate
    wire [37:0] ab;
    s8_delay #(.W(38),.D(18)) d_abs(clk,ax2,ab);
    reg [17:0] n;
    reg [37:0] ab3;
    always @(posedge clk) begin
        n<=root[18]<18'd2048 ? 18'd2048 : root[18];
        ab3<=ab;
    end
    s8_quotient divide_xy(clk,n,ab3,px,py);
endmodule
