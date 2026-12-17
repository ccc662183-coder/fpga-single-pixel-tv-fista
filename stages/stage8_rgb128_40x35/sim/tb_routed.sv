`timescale 1ns/1ps
// The post-route functional netlist has exactly four I/O pins.
// No internal force, no parameter override, no behavioral clock replacements.
// Exercise reset, identity, rejected commands, receiver/transmitter and CRC.
module tb_routed;
    reg clk_50m=0, rst_n=0, uart_rx_i=1;
    wire uart_tx_o;
    rgb128_top dut(.clk_50m(clk_50m),.rst_n(rst_n),
                   .uart_rx_i(uart_rx_i),.uart_tx_o(uart_tx_o));
    always #10 clk_50m=~clk_50m;
    reg [15:0] crc,seq=16'hfffe;
    reg [7:0] r[0:63];
    integer packets=0;
    function automatic [15:0] next_crc(input [15:0] x, input [7:0] y);
        integer b;
        reg [15:0] u;
        begin
            u=x^(y<<8);
            for(b=0;b<8;b=b+1) u=(u<<1)^(u[15]?16'h1021:16'h0000);
            next_crc=u;
        end
    endfunction
    task automatic tx(input [7:0] v);
        integer i;
        begin
            uart_rx_i=0;#1000;
            for(i=0;i<8;i=i+1)begin uart_rx_i=v[i];#1000;end
            uart_rx_i=1;#1000;
        end
    endtask
    task automatic body(input [7:0] v);
        begin tx(v);crc=next_crc(crc,v);end
    endtask
    task automatic send_req(input [7:0] cmd,input [7:0] n,input [7:0] value);
        begin
            crc=16'hffff;
            tx(8'ha5);tx(8'h5a);
            body(1);body(cmd);body(seq[7:0]);body(seq[15:8]);
            body(n);body(0);if(n==1)body(value);
            tx(crc[7:0]);tx(crc[15:8]);
        end
    endtask
    task automatic read_byte(output reg [7:0] v);
        integer i;
        begin
            @(negedge uart_tx_o);
            #500;
            if(uart_tx_o!==0)$fatal(1,"bad start bit");
            for(i=0;i<8;i=i+1)begin #1000;v[i]=uart_tx_o;end
            #1000;
            if(uart_tx_o!==1||(^v)===1'bx)$fatal(1,"bad byte");
        end
    endtask
    task automatic read_response(input [7:0] op,input integer len);
        integer i;
        reg [7:0] v;
        reg [15:0] rx_crc;
        begin
            for(i=0;i<10+len;i=i+1)begin read_byte(v);r[i]=v;end
            if({r[0],r[1],r[2],r[3]}!=={24'ha55a01,op} ||
               {r[5],r[4]}!==seq || {r[7],r[6]}!==len[15:0]) $fatal(1,"invalid reply header");
            rx_crc=16'hffff;
            for(i=2;i<8+len;i=i+1) rx_crc=next_crc(rx_crc,r[i]);
            if({r[len+9],r[len+8]}!==rx_crc)$fatal(1,"reply CRC mismatch");
            $display("REPLY op=%02h sequence=%04h length=%0d crc=%04h verified",op,seq,len,rx_crc);
            packets=packets+1;
        end
    endtask
    task automatic exchange(input [7:0] cmd,input [7:0] n,input [7:0] value,
                            input [7:0] op,input integer len);
        begin
            fork
                send_req(cmd,n,value);
                read_response(op,len);
            join
            seq=seq+1'b1;
            #2500;
        end
    endtask
    task automatic check_reset;
        integer k;
        begin
            exchange(8'h5c,0,0,8'h5d,40);
            if({r[11],r[10],r[9],r[8]}!==32'h36563853 ||
               {r[15],r[14],r[13],r[12]}!==32'h00011003 ||
               {r[19],r[18],r[17],r[16]}!==32'd140000000 ||
               {r[23],r[22],r[21],r[20]}!==32'd1000000) $fatal(1,"S8V6 identity or clock mismatch");
            for(k=24;k<48;k=k+1)if(r[k]!==0)$fatal(1,"unexpected status %d=%d",k,r[k]);
            $display("ID S8V6 mode=3 lanes=16 flags=1 Hz=140000000 baud=1000000 counters=0");
        end
    endtask
    initial begin
        #4000000;$fatal(1,"no valid response before timeout packets=%0d",packets);
    end
    initial begin
        #1200;rst_n=1;#10007;
        if(uart_tx_o!==1)$fatal(1,"serial not idle");
        $display("BEGIN post-route I/O 50 MHz input, 1 Mbps 8N1");
        check_reset;
        exchange(8'h52,0,0,8'h7f,2);
        if(r[8]!==8'h52||r[9]!==3)$fatal(1,"accepted early START");
        exchange(8'h5e,1,1,8'h7f,2);
        if(r[8]!==8'h5e||r[9]!==3)$fatal(1,"accepted disabled mode");
        exchange(8'h5e,1,3,8'h5f,1);
        if(r[8]!==3)$fatal(1,"quality selection rejected");
        rst_n=0;#1500;rst_n=1;#12003;
        check_reset;
        if(packets!=5)$fatal(1,"wrong count");
        $display("PASS routed functional top, S8V6 twice, early START, fixed mode, 5 CRC replies, 1 Mbps, no SDF");
        $finish;
    end
endmodule
