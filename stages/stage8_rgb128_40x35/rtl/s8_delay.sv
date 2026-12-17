`timescale 1ns/1ps
// Data only. There is intentionally no reset on the shift storage. A separate
// valid stream suppresses all data preceding the first accepted group.
module s8_delay #(parameter integer W=16, D=1)(
    input wire clk, input wire [W-1:0] din, output wire [W-1:0] dout
);
    genvar j;
    generate if(D==0) begin : passthrough
        assign dout=din;
    end else begin : delay_line
        (* shreg_extract="yes" *) reg [W-1:0] pipe [0:D-1];
        always @(posedge clk) pipe[0]<=din;
        for(j=1;j<D;j=j+1) begin : slice
            always @(posedge clk) pipe[j]<=pipe[j-1];
        end
        assign dout=pipe[D-1];
    end endgenerate
endmodule
