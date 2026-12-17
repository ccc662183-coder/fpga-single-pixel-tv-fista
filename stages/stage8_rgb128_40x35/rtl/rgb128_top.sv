`timescale 1ns/1ps
// AX7020 PL-only deployment. Both outputs have the same MMCM phase and
// frequency. The link clock stays active. CE on the global compute buffer
// saves idle switching without a fabric-generated clock or false paths.
module rgb128_top #(
    parameter integer LG=4, MHZ=140, BAUD=1000000, GATE=1
)(
    input wire clk_50m,rst_n,uart_rx_i, output wire uart_tx_o
);
    localparam integer MULT=(MHZ==125 || MHZ==100 || MHZ==200) ? 20 :
                            (MHZ==180) ? 18 : (MHZ==175) ? 21 :
                            (MHZ==140) ? 14 : (MHZ==160) ? 16 :
                            (MHZ==130) ? 13 : (MHZ==110) ? 22 :
                            (MHZ==170) ? 17 : 24;
    localparam integer DIVIDE=(50*MULT)/MHZ;
    wire raw_link,raw_core,fb,feedback,lock,link_clk,core_clk;
    MMCME2_BASE #(
        .BANDWIDTH("OPTIMIZED"),.CLKIN1_PERIOD(20.000),
        .DIVCLK_DIVIDE(1),.CLKFBOUT_MULT_F(1.0*MULT),
        .CLKOUT0_DIVIDE_F(1.0*DIVIDE),.CLKOUT1_DIVIDE(DIVIDE),
        .STARTUP_WAIT("FALSE")
    ) mmcm (
        .CLKIN1(clk_50m),.CLKFBIN(feedback),.CLKFBOUT(fb),
        .CLKOUT0(raw_link),.CLKOUT1(raw_core),
        .CLKFBOUTB(),.CLKOUT0B(),.CLKOUT1B(),.CLKOUT2(),.CLKOUT2B(),
        .CLKOUT3(),.CLKOUT3B(),.CLKOUT4(),.CLKOUT5(),.CLKOUT6(),
        .LOCKED(lock),.PWRDWN(1'b0),.RST(!rst_n));
    BUFG bfb(.I(fb),.O(feedback));
    BUFG blink(.I(raw_link),.O(link_clk));
    // MMCM lock falls on external reset. No LUT in the asynchronous path.
    (* ASYNC_REG="TRUE" *) reg [4:0] release_pipe=0;
    always @(posedge link_clk or negedge lock)
        if(!lock)release_pipe<=0;
        else release_pipe<={release_pipe[3:0],1'b1};
    reg active=0;
    always @(posedge link_clk)active<=release_pipe[4];
    wire request_clk;
    reg ce=1;
    always @(posedge link_clk) ce<=!active || request_clk;
    generate if(GATE!=0)begin : gate
        BUFGCE #(.SIM_DEVICE("7SERIES")) bcore(.I(raw_core),.CE(ce),.O(core_clk));
    end else begin : ungated
        assign core_clk=link_clk;
    end endgenerate
    rgb128_link #(.LG(LG),.MHZ(MHZ),.BAUD(BAUD)) link(
        .clk(link_clk),.core_clk(core_clk),.rst_n(active),
        .uart_rx_i(uart_rx_i),.uart_tx_o(uart_tx_o),.request_clk(request_clk));
`ifndef SYNTHESIS
    initial if((DIVIDE*MHZ!=MULT*50)||(MHZ%5!=0)||BAUD*16>MHZ*1000000)
        $fatal(1,"unsupported clock/baud configuration");
`endif
endmodule
