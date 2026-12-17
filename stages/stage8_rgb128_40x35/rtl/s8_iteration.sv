`timescale 1ns/1ps
// In-place FISTA image and streaming momentum update. The 16-bit RAM read
// is aligned with the TV result; its old value is consumed before overwrite.
// The extra output data path is also used to seed x and z from the adjoint.
module s8_iteration #(parameter LG=3,localparam L=1<<LG,A=14-LG)(
    input wire clk,rst,
    input wire [14:0] beta,
    input wire no_momentum,
    input wire seed,
    input wire valid_i,input wire [A-1:0] addr_i,input wire [16*L-1:0] x_i,
    output wire valid_o, output wire [A-1:0] addr_o,
    output wire [16*L-1:0] x_o,z_o,output wire bad
);
    wire [16*L-1:0] old;
    reg [16*L-1:0] in_q,x0,old_q;
    reg [5:0] valid;
    wire [L-1:0] ov;
    always @(posedge clk)begin
        if(rst)valid<=0;
        else valid<={valid[4:0],valid_i};
        if(valid_i)in_q<=x_i;
        if(valid[0])begin x0<=in_q;old_q<=old;end
    end
    assign valid_o=valid[5];
    assign bad=valid_o && (|ov);
    s8_delay #(.W(A),.D(6)) delay_addr(clk,addr_i,addr_o);
    s8_delay #(.W(16*L),.D(4)) delay_x(clk,x0,x_o);
    s8_sdp #(.A(A),.W(16*L)) x_store(clk,valid_o,addr_o,x_o,valid_i&&!seed,addr_i,old);
    genvar i;
    generate for(i=0;i<L;i=i+1)begin : calc
        reg signed [16:0] diff;
        (* equivalent_register_removal="no" *) reg signed [15:0] b;
        reg signed [15:0] x1,x2,x3;
        (* use_dsp="yes" *) reg signed [32:0] mult,p2;
        reg signed [18:0] value;
        always @(posedge clk)begin
            if(valid[1])begin
                diff<=(seed || no_momentum) ? 17'sd0 :
                    $signed({x0[16*i+15],x0[16*i+:16]})-$signed({old_q[16*i+15],old_q[16*i+:16]});
                b<=$signed({1'b0,beta});
                x1<=x0[16*i+:16];
            end
            mult<=diff*b; x2<=x1;
            p2<=mult;x3<=x2;
            value<=$signed({{3{x3[15]}},x3})+$signed({p2[32],p2[32:15]});
        end
        assign z_o[16*i+:16]=value[15:0];
        assign ov[i]=(value[18:15]!={4{value[15]}});
    end endgenerate
endmodule
