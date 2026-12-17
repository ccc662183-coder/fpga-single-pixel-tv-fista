`timescale 1ns/1ps
// Twelve stored bits suffice for clipped [0,2048]. Serial host still sees
// a 16-bit little-endian word. Full banks hold all channels until CLEAR.
module s8_output #(parameter LG=3,localparam L=1<<LG,A=14-LG)(
    input wire clk,rst,
    input wire we,input wire [1:0] channel,input wire [A-1:0] wa,
    input wire [16*L-1:0] wd,
    input wire re,input wire [15:0] ra,
    output reg valid,output reg [15:0] rd
);
    reg [12*L-1:0] pixels;
    reg [A-1:0] addr;
    reg [2:0] enables;
    wire [12*L-1:0] banks[0:2];
    reg [1:0] bank;
    reg [LG-1:0] lane;
    reg pending;
    reg [12*L-1:0] group;
    reg [LG-1:0] pos_q;
    reg v;
    always @(posedge clk)begin
        if(rst)begin enables<=0;pending<=0;valid<=0;v<=0;end
        else begin
            enables<=we?(3'b001<<channel):0;
            pending<=re; v<=pending; valid<=v;
        end
        addr<=wa;
        if(re)begin bank<=ra[15:14];lane<=ra[LG-1:0];end
        if(pending)begin group<=banks[bank];pos_q<=lane;end
        if(v)rd<={4'd0,group[12*pos_q+:12]};
    end
    genvar i;
    generate for(i=0;i<L;i=i+1)begin : clip
        wire signed [15:0] x=wd[16*i+:16];
        always @(posedge clk) if(we)
            pixels[12*i+:12]<=x[15] ? 12'd0 : (x>16'sd2048 ? 12'd2048 : x[11:0]);
    end
    for(i=0;i<3;i=i+1)begin : plane
        s8_sdp #(.W(12*L),.A(A))store(clk,enables[i],addr,pixels,re&&(ra[15:14]==i),ra[13:LG],banks[i]);
    end endgenerate
endmodule
