`timescale 1ns/1ps
// Lossless RGB readout codec for a FIXED 1 Mbit/s UART. One 128-sample
// row per packet. Median edge predictor within each independent plane,
// signed residual mod 4096, ZigZag, 16 blocks of 8 samples, LSB first.
// k=0..11 Rice, k=12 literal 12-bit ZigZag values, k=13 all zero.
// Per group choose minimum bit cost (ties favour literal then smaller k).
// No core result is quantized. Payload ceiling 2+16*(4+96)/8=202 bytes.
module s8_rice(
    input wire clk,rst,start,input wire [1:0] plane,input wire [6:0] row,
    output wire re,output wire [15:0] addr,input wire rv,input wire [15:0] pixel,
    output reg we,output reg [7:0] byte_addr,output reg [7:0] byte_out,
    output reg done,output reg [8:0] length
);
    localparam [4:0] IDLE=0,CH=1,ROW=2,REQUEST=3,WAIT_RD=4,MEDIAN=5,RESIDUE=6,
          ZIGZAG=7,COST=8,CHOOSE=9,HEADER=10,LOAD=11,UNARY=12,REST=13,
          STEP=14,FINAL=15,COMPLETE=16,BLOCK=17,DISPATCH=18;
    reg [4:0] st;
    reg [6:0] col;
    (* ram_style="distributed" *) reg [11:0] previous[0:127];
    reg [11:0] up,corner,left,cur,pred,diff,z;
    wire [11:0] lo=up<left?up:left,hi=up<left?left:up;
    assign re=st==REQUEST;
    assign addr={plane,row,col};
    reg [11:0] group[0:7];
    // 8*4095+8 = 32768 for k=0. Keep the carry on full-scale edges.
    reg [15:0] costs[0:11];
    reg nonzero;
    reg [3:0] k,trial;
    reg [6:0] best;
    reg [2:0] item,header_idx;
    reg [11:0] quotient,remainder;
    reg [3:0] bits;
    reg [7:0] scratch;
    reg [2:0] bitpos;
    wire bit_enable=st==HEADER || st==UNARY || st==REST;
    wire bit_value=st==HEADER ? k[header_idx[1:0]] : st==UNARY ? (quotient==0) : remainder[0];
    // The write outputs are registered. Emit the tag and completed bytes
    // only. No read-modify-write operation on the 256-byte reply RAM.
    integer j;
    always @(posedge clk)begin
        if(st==REQUEST)up<=row==0 ? 12'd0:previous[col];
        if(st==MEDIAN)previous[col]<=cur;
        if(rst)begin
            st<=IDLE;we<=0;done<=0;byte_addr<=0;col<=0;
            length<=0;bitpos<=0;scratch<=0;
        end else begin
            done<=0;we<=0;
            if(bit_enable)begin
                bitpos<=bitpos+1'b1;
                if(&bitpos)begin
                    byte_addr<=length[7:0];byte_out<={bit_value,scratch[6:0]};we<=1;
                    length<=length+1'b1;scratch<=0;
                end else scratch[bitpos]<=bit_value;
            end
            case(st)
                IDLE:if(start)begin
                    col<=0;corner<=0;left<=0;bitpos<=0;scratch<=0;length<=2;st<=CH;
                end
                CH:begin we<=1;byte_addr<=0;byte_out<={6'd0,plane};st<=ROW;end
                ROW:begin we<=1;byte_addr<=1;byte_out<={1'b0,row};st<=BLOCK;end
                BLOCK:begin
                    for(j=0;j<12;j=j+1)costs[j]<=8*(j+1);
                    nonzero<=0;st<=REQUEST;
                end
                REQUEST:st<=WAIT_RD;
                WAIT_RD:if(rv)begin cur<=pixel[11:0];st<=MEDIAN;end
                MEDIAN:begin
                    pred<=corner>=hi ? lo : corner<=lo ? hi : up+left-corner;
                    left<=cur;corner<=up;st<=RESIDUE;
                end
                RESIDUE:begin diff<=cur-pred;st<=ZIGZAG;end
                ZIGZAG:begin z<={diff[10:0]^{11{diff[11]}},diff[11]};st<=COST;end
                COST:begin
                    group[col[2:0]]<=z;
                    for(j=0;j<12;j=j+1)costs[j]<=costs[j]+({4'd0,z}>>j);
                    if(|z)nonzero<=1;
                    if(&col[2:0])begin k<=12;trial<=0;best<=96;st<=CHOOSE;end
                    else begin col<=col+1'b1;st<=REQUEST;end
                end
                CHOOSE:begin
                    if(!nonzero)k<=13;
                    else if(costs[trial]<{9'd0,best})begin
                        k<=trial;best<=costs[trial][6:0];
                    end
                    if(trial==11)begin header_idx<=0;item<=0;st<=HEADER;end
                    else trial<=trial+1'b1;
                end
                HEADER:begin
                    header_idx<=header_idx+1'b1;
                    if(header_idx==3)st<=k==13?STEP:LOAD;
                end
                LOAD:begin remainder<=group[item];bits<=k;st<=DISPATCH;end
                DISPATCH:begin quotient<=remainder>>k;st<=k==12 ? REST:UNARY;end
                UNARY:if(quotient==0)st<=k==0 ? STEP:REST;
                      else quotient<=quotient-1'b1;
                REST:begin
                    remainder<=remainder>>1;bits<=bits-1'b1;
                    if(bits==1)st<=STEP;
                end
                STEP:if(k==13 || (&item))begin
                    if(&col)st<=FINAL;
                    else begin col<=col+1'b1;st<=BLOCK;end
                end else begin item<=item+1'b1;st<=LOAD;end
                FINAL:begin
                    if(|bitpos)begin
                        we<=1;byte_addr<=length[7:0];byte_out<=scratch;length<=length+1'b1;
                    end
                    st<=COMPLETE;
                end
                COMPLETE:begin done<=1;st<=IDLE;end
                default:st<=IDLE;
            endcase
        end
    end
`ifndef SYNTHESIS
    always @(posedge clk) if(!rst)begin
        if(start && st!=IDLE)$fatal(1,"overlapping encoder requests");
        if(done && (length<10 || length>202))$fatal(1,"encoded row size");
        if(st==WAIT_RD && rv && ((^pixel)===1'bx || pixel>2048))$fatal(1,"invalid Q11 output");
    end
`endif
endmodule
