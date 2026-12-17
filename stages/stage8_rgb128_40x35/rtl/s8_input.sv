`timescale 1ns/1ps
// Host writes arrive in the frozen row-major mask order. The k-th word
// has one precomputed spatial lane. Each lane's buffer contains the R/G/B
// subsequences back-to-back with no holes. For the adjoint and every
// residual we read these SAME buffers, avoiding both a scatter sweep and
// the second copy of the padded measurement image. Read latency 3.
module s8_input #(parameter integer LG=4,localparam integer L=1<<LG,A=14-LG)(
    input wire clk,rst,
    input wire wr,input wire [13:0] wa,input wire [31:0] wd,
    input wire scan,input wire [A-1:0] addr,input wire [1:0] channel,
    output reg rejected,output wire valid,output wire [21*L-1:0] padded
);
    (* rom_style="block" *) reg [LG-1:0] route[0:4095];
    (* rom_style="block" *) reg [L-1:0] mask[0:(1<<A)-1];
    generate
        if(LG==4)begin initial $readmemh("lane_16.hex",route);
                        initial $readmemh("mask_16.hex",mask);end
        if(LG==3)begin initial $readmemh("lane_8.hex",route);
                        initial $readmemh("mask_8.hex",mask);end
        if(LG==2)begin initial $readmemh("lane_4.hex",route);
                        initial $readmemh("mask_4.hex",mask);end
    endgenerate
    reg [LG-1:0] chosen;
    reg [19:0] data;
    reg [L-1:0] mask1,mask2;
    reg writing;
    reg [2:0] reading;
    assign valid=reading[2];
    always @(posedge clk)begin
        if(wr)begin data<=wd[19:0];chosen<=route[wa[11:0]];end
        if(scan)mask1<=mask[addr];
        mask2<=mask1;
        if(rst)begin writing<=0;reading<=0;rejected<=0;end
        else begin
            writing<=wr;reading<={reading[1:0],scan};
            if(wr && (($signed(wd)>32'sd262144)||($signed(wd)< -32'sd262144)))rejected<=1;
        end
    end
    genvar i;
    generate for(i=0;i<L;i=i+1)begin : bank
        localparam integer P=s8_metadata::count(LG,i);
        if(P==0)begin : empty
            assign padded[21*i+:21]=0;
        end else begin : used
            localparam integer B=$clog2(3*P+1);
            localparam integer D2=P*2,D3=P*3;
            localparam [B-1:0] GREEN=P[B-1:0],BLUE=D2[B-1:0],LIMIT=D3[B-1:0];
            reg [B-1:0] pos,wp;
            wire write=writing && chosen==i;
            wire read=reading[0] && mask1[i];
            (* ram_style="block" *) reg [19:0] mem[0:3*P-1];
            reg [19:0] rd;
            reg [20:0] tag;
            always @(posedge clk)begin
                if(rst)wp<=0;else if(write)wp<=wp+1'b1;
                if(!reading[0])pos<=(channel==2)?BLUE:(channel==1)?GREEN:0;
                else if(read)pos<=pos+1'b1;
                if(write)mem[wp]<=data;
                if(read)rd<=mem[pos];
                if(reading[1])tag<=mask2[i]?{1'b1,rd}:21'd0;
            end
            assign padded[21*i+:21]=tag;
`ifndef SYNTHESIS
            always @(posedge clk)if(!rst)begin
                if(write && wp>=LIMIT)$fatal(1,"lane %0d write overflow",i);
                if(read && (pos>=LIMIT || wp!=LIMIT))$fatal(1,"lane %0d missing input",i);
                if(read && write)$fatal(1,"read during upload");
            end
`endif
        end
    end endgenerate
endmodule
