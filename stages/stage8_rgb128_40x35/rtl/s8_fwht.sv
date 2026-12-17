`timescale 1ns/1ps
// In-place Sylvester transform of 16384 signed 32-bit words. Seven radix-4
// passes, 16 values (two butterfly levels) issued per cycle. External group
// width is 4, 8 or 16 words. No internal rounding or normalization.
// Index in base four: d6 d5 d4 d3 d2 d1 d0. Lane=d0, row=d6..d2,
// bank=d6^d5^...^d1. Varying ANY one digit d1..d6 accesses all four banks.
// Butterfly signs use the logical digit, so no data crossbar is needed in
// the inner transform. The zero-th pass pairs lanes inside each bank.
module s8_fwht #(parameter integer LG=3, localparam integer L=1<<LG,A=14-LG)(
    input wire clk,rst,start,
    output reg busy,done,overflow,
    input wire we,input wire [A-1:0] wa,input wire [32*L-1:0] wd,
    input wire re,input wire [A-1:0] ra,output wire [32*L-1:0] rd
);
    function automatic [1:0] fold(input [9:0] t);
        fold=t[9:8]^t[7:6]^t[5:4]^t[3:2]^t[1:0];
    endfunction
    localparam integer V=L/4;
    wire [11:0] ew={wa,{(LG-2){1'b0}}},er={ra,{(LG-2){1'b0}}};
    wire [1:0] wh=fold(ew[11:2])^ew[1:0],rh=fold(er[11:2])^er[1:0];
    reg [1:0] read_hash;
    reg [2:0] pass;
    reg [9:0] below,idx;
    reg issuing;
    wire [9:0] base_row=(idx&~below)|((idx&below)>>2);
    wire [9:0] holes=below&~(below>>2);
    wire [1:0] swap=fold(idx);
    reg [1:0] swap_a,swap_m,swap_p,swap_c;
    reg local_a,local_m,local_p,local_c;
    reg [6:0] valid,last;
    wire [127:0] bank_data[0:3],bank_wd[0:3];
    wire [15:0] ov0,ov1;
    wire [31:0] middle[0:15];
    reg [31:0] operand_a[0:15],operand_b[0:15],operand_c[0:15],operand_d[0:15];
    reg neg0[0:15],neg1[0:15];
    reg [32:0] sum0[0:15],sum1[0:15];
    reg overflow0,overflow1;
    always @(posedge clk) begin
        if(rst)begin
            busy<=0;done<=0;overflow<=0;valid<=0;last<=0;
            issuing<=0;idx<=0;pass<=0;below<=0;
        end else begin
            done<=0;
            valid<={valid[5:0],issuing};
            last<={last[5:0],issuing && (&idx)};
            if(start&&!busy)begin
                busy<=1;overflow<=0;issuing<=1;idx<=0;pass<=0;below<=0;
            end
            if(issuing)begin
                idx<=idx+1'b1;
                if(&idx) issuing<=0;
            end
            if(last[6])begin
                if(pass==6)begin busy<=0;done<=1;end
                else begin
                    pass<=pass+1'b1;
                    if(pass!=0) below<={below[7:0],2'b11};
                    issuing<=1;
                end
            end
            if((valid[4] && overflow0)||(valid[6] && overflow1)) overflow<=1;
        end
        if(re)read_hash<=rh;
        swap_a<=swap;swap_m<=swap_a;swap_p<=swap_m;swap_c<=swap_p;
        local_a<=pass==0;local_m<=local_a;local_p<=local_m;local_c<=local_p;
        overflow0<=|ov0;
        overflow1<=|ov1;
    end
    genvar b,l,v;
    generate for(b=0;b<4;b=b+1)begin : bank
        localparam [1:0] B=b;
        wire [1:0] digit=swap^B;
        wire [1:0] wpos=wh^B;
        reg [9:0] row_a;
        wire [9:0] row_w;
        always @(posedge clk) if(issuing) row_a<=base_row|(holes&{5{digit}});
        s8_delay #(.W(10),.D(6)) addr(clk,row_a,row_w);
        wire ext_we=we && wpos<V;
        wire [127:0] ext_data;
        if(V==1) assign ext_data=wd;
        else if(V==2) assign ext_data=wpos[0] ? wd[255:128] : wd[127:0];
        else assign ext_data=wd[128*wpos+:128];
        reg [127:0] data_q,ext_q;
        reg [9:0] ext_addr;
        reg ext_en;
        always @(posedge clk)begin
            ext_en<=!rst && ext_we;
            if(ext_we)begin ext_q<=ext_data;ext_addr<=ew[11:2];end
        end
        always @(posedge clk) if(valid[5])data_q<=bank_wd[b];
        s8_sdp #(.W(128),.A(10)) store(
            clk,valid[6]||ext_en,valid[6]?row_w:ext_addr,valid[6]?data_q:ext_q,
            valid[0]||re,valid[0]?row_a:er[11:2],bank_data[b]);
        for(l=0;l<4;l=l+1)begin : lane
            localparam integer I=4*b+l;
            localparam [1:0] P=l;
            wire [31:0] a=bank_data[b][l*32+:32];
            wire [31:0] mate0=local_m ? bank_data[b][(l^1)*32+:32] : bank_data[b^1][l*32+:32];
            wire [31:0] mate1=local_c ? middle[I^2] : middle[I^8];
            wire minus0=local_m?P[0]:(B[0]^swap_m[0]);
            wire minus1=local_c?P[1]:(B[1]^swap_c[1]);
            always @(posedge clk) begin
                if(valid[1])begin
                    operand_a[I]<=a^{32{minus0}};
                    operand_b[I]<=mate0;
                    neg0[I]<=minus0;
                end
                sum0[I]<={operand_a[I][31],operand_a[I]}+{operand_b[I][31],operand_b[I]}+neg0[I];
                if(valid[3])begin
                    operand_c[I]<=middle[I]^{32{minus1}};
                    operand_d[I]<=mate1;
                    neg1[I]<=minus1;
                end
                sum1[I]<={operand_c[I][31],operand_c[I]}+{operand_d[I][31],operand_d[I]}+neg1[I];
            end
            assign middle[I]=sum0[I][31:0];
            assign bank_wd[b][l*32+:32]=sum1[I][31:0];
            assign ov0[I]=sum0[I][31]^sum0[I][32];
            assign ov1[I]=sum1[I][31]^sum1[I][32];
        end
    end
    for(v=0;v<V;v=v+1)begin : read_lane
        localparam [1:0] VNUM=v;
        assign rd[v*128+:128]=bank_data[read_hash^VNUM];
    end endgenerate
`ifndef SYNTHESIS
    always @(posedge clk) if(!rst&&busy&&(we||re||start))$fatal(1,"FWHT occupied");
`endif
endmodule
