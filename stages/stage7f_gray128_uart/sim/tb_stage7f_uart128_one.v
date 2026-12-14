`timescale 1ns / 1ps
// Stage-7F: real framed 1Mbps UART -> 4096 S32.F11 measurements ->
//            one full 128x128 FISTA outer iteration (35 TV rounds) ->
//            128 x 256-byte READ packets, all 16384 outputs verified.
// This is not a mock core; the full Stage-7E RTL is instantiated.
module tb_stage7f_uart128_one;
  reg clk=0; always #10 clk=~clk;
  reg rst_n=0;
  reg uart_rx_i=1;
  wire uart_tx_o;
  stage7f_uart_fista128_top #(.OUTER_ITERS(1),.TV_INNER_STEPS(35)) dut (
      .clk_50m(clk),.rst_n(rst_n),.uart_rx_i(uart_rx_i),.uart_tx_o(uart_tx_o));
  localparam integer BIT_NS=1000;
  reg [31:0] measurements [0:4095];
  reg [15:0] golden [0:16383];
  reg [7:0] payload [0:255];
  reg [7:0] received_bytes [0:80000];
  reg [7:0] last_payload [0:255];
  integer received_count=0,consumed=0;
  integer bit_idx,k,i,chunk,word_id,nwords,len,timeout_clocks;
  integer global_addr,checked=0,errors=0,monitor_bit_ns;
  reg [7:0] monitor_byte;
  reg [15:0] response_crc;
  initial begin
    $readmemh("cat_meas.mem", measurements);
    $readmemh("cat_expected_iter1.mem", golden);
  end
  initial begin
    #2_000_000_000;
    $display("WATCHDOG: loaded=%0d chunk=%0d core_busy=%b core_done=%b compute_cycles=%0d",
             dut.loaded_count,dut.next_chunk,dut.core_busy,dut.core_done,dut.compute_cycles);
    $fatal(1,"[FAIL] Stage-7F UART simulation global timeout");
  end
    always @(negedge uart_tx_o) begin
       if (rst_n) begin
         monitor_bit_ns = BIT_NS;
         #(monitor_bit_ns/2);
         if (uart_tx_o !== 0) $fatal(1,"[FAIL] FPGA TX invalid START");
         for (bit_idx=0;bit_idx<8;bit_idx=bit_idx+1) begin
           #(monitor_bit_ns);
           monitor_byte[bit_idx]=uart_tx_o;
         end
         #(monitor_bit_ns);
         if (uart_tx_o !== 1) $fatal(1,"[FAIL] FPGA TX invalid STOP");
         if (received_count>=80000) $fatal(1,"[FAIL] monitor buffer overflow");
         received_bytes[received_count]=monitor_byte;
         received_count=received_count+1;
       end
    end

    function [15:0] crc_next;
      input [15:0] old_crc;
      input [7:0] v;
      reg [15:0] t;
      integer j;
      begin
        t=old_crc;
        for(j=7;j>=0;j=j-1)
          if (t[15] ^ v[j]) t={t[14:0],1'b0} ^ 16'h1021;
          else t={t[14:0],1'b0};
        crc_next=t;
      end
    endfunction

    task send_byte;
      input [7:0] v;
      integer j;
      begin
        @(negedge clk);
        uart_rx_i=0; #(BIT_NS);
        for(j=0;j<8;j=j+1) begin uart_rx_i=v[j]; #(BIT_NS); end
        uart_rx_i=1; #(BIT_NS);
      end
    endtask

    task send_packet;
      input [7:0] typ;
      input [15:0] seq;
      input integer count;
      integer j;
      reg [15:0] crc;
      begin
        crc=16'hFFFF;
        send_byte(8'hA5); send_byte(8'h5A);
        send_byte(8'h01); crc=crc_next(crc,8'h01);
        send_byte(typ); crc=crc_next(crc,typ);
        send_byte(seq[7:0]); crc=crc_next(crc,seq[7:0]);
        send_byte(seq[15:8]); crc=crc_next(crc,seq[15:8]);
        send_byte(count & 8'hFF); crc=crc_next(crc,count & 8'hFF);
        send_byte((count>>8) & 8'hFF); crc=crc_next(crc,(count>>8) & 8'hFF);
        for(j=0;j<count;j=j+1) begin
          send_byte(payload[j]); crc=crc_next(crc,payload[j]);
        end
        send_byte(crc[7:0]); send_byte(crc[15:8]);
      end
    endtask

    task read_reply;
      input [7:0] wanted_type;
      input [15:0] wanted_seq;
      input integer wanted_len;
      integer spin, offset, j;
      reg [15:0] crc;
      begin
        spin=0;
        while((received_count-consumed < wanted_len+10) && spin < 600000) begin
          @(negedge clk); spin=spin+1;
        end
        if(received_count-consumed < wanted_len+10)
          $fatal(1,"[FAIL] UART response timeout type=%02x seq=%04x",wanted_type,wanted_seq);
        offset=consumed;
        if (received_bytes[offset]!==8'hA5 || received_bytes[offset+1]!==8'h5A ||
            received_bytes[offset+2]!==8'h01 || received_bytes[offset+3]!==wanted_type ||
            received_bytes[offset+4]!==wanted_seq[7:0] || received_bytes[offset+5]!==wanted_seq[15:8] ||
            received_bytes[offset+6]!==(wanted_len & 8'hFF) ||
            received_bytes[offset+7]!==((wanted_len>>8)&8'hFF))
          $fatal(1,"[FAIL] response hdr type/seq/len mismatch type=%02x",wanted_type);
        crc=16'hFFFF;
        for(j=2;j<8+wanted_len;j=j+1) crc=crc_next(crc,received_bytes[offset+j]);
        response_crc={received_bytes[offset+9+wanted_len],received_bytes[offset+8+wanted_len]};
        if(crc!==response_crc) $fatal(1,"[FAIL] UART CRC mismatch expect=%04x got=%04x",crc,response_crc);
        for(j=0;j<wanted_len;j=j+1) last_payload[j]=received_bytes[offset+8+j];
        consumed=consumed+wanted_len+10;
        repeat(5) @(negedge clk);
      end
    endtask


  initial begin
    $display("Stage-7F real 1Mbps UART 128x128 one outer x35 inner");
    repeat (8) @(negedge clk);rst_n=1;
    repeat (30) @(negedge clk);
    send_packet(8'h5A,16'h7001,0);read_reply(8'h5B,16'h7001,12);
    if(last_payload[0]!==8'h53 ||last_payload[1]!==8'h50 ||
       last_payload[2]!==8'h37 ||last_payload[3]!==8'h46 ||
       last_payload[4]!==1 ||last_payload[5]!==128 ||last_payload[6]!==128 ||
       {last_payload[8],last_payload[7]}!==4096 ||
       {last_payload[10],last_payload[9]}!==16384 ||last_payload[11]!==1)
       $fatal(1,"[FAIL] SP7F firmware capabilities invalid");
    $display("PASS: SP7F capability 128x128, meas4096, pixels16384, one outer");
    send_packet(8'h10,16'h7002,0);read_reply(8'h11,16'h7002,4);
    if({last_payload[3],last_payload[2],last_payload[1],last_payload[0]}!==32'd1000000)
       $fatal(1,"[FAIL] UART baud capability");
    send_packet(8'h48,16'h7003,0);read_reply(8'h49,16'h7003,1);
    if(last_payload[0]!==0)$fatal(1,"[FAIL] core RESET ACK");
    // Out-of-order chunk must be rejected before any buffer write.
    payload[0]=1;
    send_packet(8'h40,16'h7004,1);read_reply(8'h7F,16'h7004,2);
    if(last_payload[0]!==8'h40 ||last_payload[1]!==8'd2 ||dut.loaded_count!==0)
       $fatal(1,"[FAIL] out-of-order upload accepted");
    $display("PASS: nonzero first LOAD chunk rejected");
    for(chunk=0;chunk<66;chunk=chunk+1)begin
      nwords=(chunk==65)?1:63;
      len=1+4*nwords;
      payload[0]=chunk;
      for(i=0;i<nwords;i=i+1)begin
        word_id=chunk*63+i;
        payload[1+i*4] =measurements[word_id][7:0];
        payload[2+i*4] =measurements[word_id][15:8];
        payload[3+i*4] =measurements[word_id][23:16];
        payload[4+i*4] =measurements[word_id][31:24];
      end
      send_packet(8'h40,16'h7100+chunk,len);
      read_reply(8'h41,16'h7100+chunk,4);
      global_addr=(chunk+1)*63;
      if(global_addr>4096)global_addr=4096;
      if(last_payload[0]!==chunk ||
         {last_payload[2],last_payload[1]}!==global_addr ||last_payload[3]!==0)
        $fatal(1,"[FAIL] LOAD ACK chunk=%0d got_count=%0d expected=%0d",
               chunk,{last_payload[2],last_payload[1]},global_addr);
    end
    if(dut.loaded_count!==13'd4096 ||dut.next_chunk!==7'd66)
       $fatal(1,"[FAIL] loaded_count/chunk final mismatch");
    $display("PASS: 66 CRC LOAD frames, 4096/4096 measurements ACKed");
    errors=0;
    for(i=0;i<4096;i=i+1)begin
       if(dut.u_compute.u_data_consistency.meas_mem[i]!==measurements[i]) begin
         if(errors<8)$display("LOAD DATA MISMATCH index=%0d got=%08x wanted=%08x",
                    i,dut.u_compute.u_data_consistency.meas_mem[i],measurements[i]);
         errors=errors+1;
       end
    end
    if(errors) $fatal(1,"[FAIL] 4096 UART-loaded measurement words %0d errors",errors);
    $display("PASS: 4096/4096 FPGA measurement BRAM words bit-exact");
    send_packet(8'h44,16'h7200,0);read_reply(8'h45,16'h7200,12);
    if(!last_payload[0][0] ||{last_payload[3],last_payload[2]}!==4096)
       $fatal(1,"[FAIL] status ready after upload");
    send_packet(8'h42,16'h7201,0);read_reply(8'h43,16'h7201,1);
    if(last_payload[0]!==0) $fatal(1,"[FAIL] start not acknowledged");
    wait(dut.core_done===1'b1 || dut.core_range_error===1'b1 ||dut.core_protocol_error===1'b1);
    @(negedge clk);
    if(dut.core_range_error || dut.core_protocol_error)
       $fatal(1,"[FAIL] core range/protocol error");
    $display("PASS: FPGA real integrated core 1x35 done, cycles=%0d",dut.compute_cycles);
    send_packet(8'h44,16'h7202,0);read_reply(8'h45,16'h7202,12);
    if(last_payload[0][2]!==1 ||last_payload[1]!==0 ||
       {last_payload[3],last_payload[2]}!==4096)
       $fatal(1,"[FAIL] status DONE mismatch");
    errors=0;checked=0;
    for(chunk=0;chunk<128;chunk=chunk+1)begin
       payload[0]=chunk;
       send_packet(8'h46,16'h7300+chunk,1);
       read_reply(8'h47,16'h7300+chunk,256);
       for(i=0;i<128;i=i+1)begin
          word_id=chunk*128+i;
          if({last_payload[i*2+1],last_payload[i*2]}!==golden[word_id])begin
             if(errors<8)$display("PIXEL MISMATCH index=%0d got=%04x golden=%04x",
                  word_id,{last_payload[i*2+1],last_payload[i*2]},golden[word_id]);
             errors=errors+1;
          end
          checked=checked+1;
       end
    end
    if(errors || checked!=16384)
        $fatal(1,"[FAIL] readback total=%0d mismatches=%0d",checked,errors);
    $display("PASS: 128 READ frames x 256B, 16384/16384 output pixels exact with UART CRC");
    send_packet(8'h48,16'h7400,0);read_reply(8'h49,16'h7400,1);
    send_packet(8'h44,16'h7401,0);read_reply(8'h45,16'h7401,12);
    if({last_payload[3],last_payload[2]}!==0 ||last_payload[0][2]!==0)
       $fatal(1,"[FAIL] soft reset did not clear status");
    $display("PASS: core RESET preserves UART link and clears loaded state");
    $display("ALL TESTS PASSED: Stage-7F real UART 128x128 integrated core 1x35, 4096 measurements and 16384 pixels");
    $finish;
  end
endmodule
