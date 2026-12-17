`timescale 1ns/1ps
// Independent synchronous write and read ports. Datapath scheduling must
// exclude same-address read/write. Memory contents never need a global reset.
module s8_sdp #(parameter W=16, A=12)(
    input wire clk,
    input wire we,input wire [A-1:0] wa,input wire [W-1:0] wd,
    input wire re,input wire [A-1:0] ra,output reg [W-1:0] rd
);
    (* ram_style="block" *) reg [W-1:0] mem [0:(1<<A)-1];
    always @(posedge clk) begin
        if(we) mem[wa]<=wd;
        if(re) rd<=mem[ra];
    end
`ifndef SYNTHESIS
    always @(posedge clk) if(we && re && wa==ra)
        $fatal(1,"%m overlapping read/write at %d",ra);
`endif
endmodule
