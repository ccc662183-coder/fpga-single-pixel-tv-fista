`timescale 1ns / 1ps
// Stage-8 RGB128 autonomous RGB full UART one-iter test, reduced to OUTER_ITERS=1.
// Physically sends 66 chunk packets per channel holding 4096 measurements; reconstructs
// 16384 output pixels per channel through 128 full 256B replies per channel; checks CRC and all pixels.
// Actual FPGA top default OUTER_ITERS=40. This TB does not change frozen RTL.
module tb_stage8_rgb128_uart_one_iter;
    reg clk=0; always #10 clk=~clk;
    reg rst_n=0;
    reg uart_rx_i=1;
    wire uart_tx_o;
    stage8_rgb128_autonomous_top #(.OUTER_ITERS(1),.TV_INNER_STEPS(35)) dut (
        .clk_50m(clk),.rst_n(rst_n),.uart_rx_i(uart_rx_i),.uart_tx_o(uart_tx_o));
    localparam integer BIT_NS=1000;
    reg [31:0] measurements [0:12287];
    reg [15:0] golden [0:49151];
    reg [7:0] payload [0:255];
    reg [7:0] received_bytes [0:150000];
    reg [7:0] last_payload [0:255];
    integer received_count=0, consumed=0;
    integer bit_idx, k, i, b, chunk, word_id, nwords, len, iter, chan;
    integer timeout_clocks;
    integer pos, global_addr, checked;
    integer monitor_bit_ns;
    reg [7:0] monitor_byte;
    reg [15:0] calculated_crc, response_crc;
    integer errors=0;
    reg [15:0] request_seq=0;

    initial begin
      $readmemh("packed_rgb128_meas_12288.mem", measurements);
      $readmemh("packed_rgb128_expected_oneiter_49152.mem",golden);
    end
    initial begin
      // Keep each delay within signed 32-bit range for XSim 2019.2.
        repeat (12) #1000000000;
      $display("DIAG WATCHDOG: channel=%0d mask=%b state=%0d reason=%0d core_busy=%b core_done=%b",
          dut.rgb_channel,dut.rgb_finished_mask,dut.u_rgb.state,dut.rgb_error_reason,
          dut.u_rgb.core_busy,dut.u_rgb.core_done);
      $fatal(1,"[FAIL] Stage-8 RGB UART TB global timeout");
    end

    always @(posedge dut.u_rgb.core_done) begin
        if (rst_n && dut.rgb_running)
           $display("DIAG: core DONE ch=%0d iter=%0d core_busy_cycles=%0d simtime=%0t",
              dut.rgb_channel,dut.rgb_iter,dut.u_rgb.core_busy_cycles,$time);
    end
    always @(posedge dut.rgb_failed) begin
        if (rst_n)
           $display("DIAG: RGB FAILED ch=%0d reason=%0d mask=%b simtime=%0t",
              dut.rgb_channel,dut.rgb_error_reason,dut.rgb_finished_mask,$time);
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
         if (received_count>=150000) $fatal(1,"[FAIL] monitor buffer overflow");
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

    task query_status;
      input [15:0] seq;
      begin
        send_packet(8'h54,seq,0);
        read_reply(8'h55,seq,22);
      end
    endtask

    initial begin
      $display("===== Stage-8 RGB128 autonomous RGB UART + 3x ONE ITERATION =====");
      repeat(8) @(negedge clk); rst_n=1;
      repeat(30) @(negedge clk);
      send_packet(8'h10,16'h1001,0);
      read_reply(8'h11,16'h1001,4);
      if({last_payload[3],last_payload[2],last_payload[1],last_payload[0]}!==32'd1000000)
        $fatal(1,"GET_STATUS mismatch");
      send_packet(8'h5A,16'h1002,0);read_reply(8'h5B,16'h1002,10);
      if({last_payload[3],last_payload[2],last_payload[1],last_payload[0]}!==32'h38424752 ||
          last_payload[4]!==1 || last_payload[5]!==3)
        $fatal(1,"RGB firmware CAPABILITY missing");
      $display("PASS: RGB8 firmware capability with version 1 and 3 channels");
      send_packet(8'h58,16'h1003,0);read_reply(8'h59,16'h1003,1);
      if(last_payload[0]!==0) $fatal(1,"RGB clear ACK invalid");
      // Test out-of-order channel: must be rejected without writes.
      for(i=0;i<254;i=i+1)payload[i]=0;
      payload[0]=1;payload[1]=0;
      send_packet(8'h50,16'h1004,254);read_reply(8'h7F,16'h1004,2);
      if(last_payload[0]!==8'h50 || last_payload[1]!==8'd2 || dut.uploaded_total!==0)
         $fatal(1,"out-of-order channel accepted");
      $display("PASS: incorrect first RGB channel packet rejected");
      // Load all three 4096x32 vectors with exactly 198 checked UART packets.
      for(chan=0;chan<3;chan=chan+1) begin
        for(chunk=0;chunk<66;chunk=chunk+1) begin
          nwords=(chunk==65)?1:63;
          len=2+nwords*4;
          payload[0]=chan;payload[1]=chunk;
          for(i=0;i<nwords;i=i+1) begin
            word_id=chan*4096+chunk*63+i;
            payload[2+i*4]=measurements[word_id][7:0];
            payload[3+i*4]=measurements[word_id][15:8];
            payload[4+i*4]=measurements[word_id][23:16];
            payload[5+i*4]=measurements[word_id][31:24];
          end
          send_packet(8'h50,16'h2000+chan*66+chunk,len);
          read_reply(8'h51,16'h2000+chan*66+chunk,4);
          global_addr=(chunk+1)*63;
          if(global_addr>4096)global_addr=4096;
          if(last_payload[0]!==chan || last_payload[1]!==chunk ||
             {last_payload[3],last_payload[2]}!==global_addr)
             $fatal(1,"RGB LOAD ACK mismatch ch=%0d chunk=%0d",chan,chunk);
        end
        $display("PASS: channel %0d -> 4096 measurements loaded via 66 CRC packets",chan);
      end
      if(dut.uploaded_total!==14'd12288 || dut.upload_channel!==2'd3)
         $fatal(1,"RGB measurements total not 12288");
      // Diagnose silent UART measurement corruption before starting the core.
      // ACK counts alone cannot prove actual payload values were written.
      errors=0;
      for (i=0;i<12288;i=i+1) begin
         if (dut.u_rgb.measurements[i] !== measurements[i]) begin
            errors=errors+1;
            if(errors<=12)
               $display("DATA MISMATCH addr=%0d channel=%0d local=%0d expected=%08x stored=%08x",
                 i, i/4096, i%4096, measurements[i], dut.u_rgb.measurements[i]);
         end
      end
      if (errors!=0)
         $fatal(1,"RGB UART input buffer corrupted: %0d/12288 mismatches (before core START)",errors);
      $display("PASS: all 12288/12288 UART-loaded measurement WORDS bit-exact in FPGA input BRAM");
      query_status(16'h3010);
      if(last_payload[0][4]!==1 || last_payload[0][0]!==1 ||
         {last_payload[3],last_payload[2]}!==12288)
         $fatal(1,"RGB ready status mismatch");
      send_packet(8'h52,16'h3011,0);read_reply(8'h53,16'h3011,1);
      if(last_payload[0]!==0) $fatal(1,"RGB_START ACK mismatch");
      // Wait for terminal state, then sample at a clock edge after all
      // nonblocking assignments (state <= FINISHED and finished_mask[2] <= 1)
      // have settled. Sampling on the wait event can see DONE=1, mask=011
      // in a transient scheduling delta cycle even though both update together.
      wait(dut.rgb_done === 1'b1 || dut.rgb_failed === 1'b1);
      @(negedge clk);
      $display("DIAG: settled terminal state done=%b failed=%b channel=%0d mask=%b reason=%0d",
          dut.rgb_done, dut.rgb_failed, dut.rgb_channel,
          dut.rgb_finished_mask, dut.rgb_error_reason);
      if(dut.rgb_done !== 1'b1 || dut.rgb_failed !== 1'b0 ||
         dut.rgb_finished_mask !== 3'b111) begin
         $display("DIAG: done=%b failed=%b channel=%0d mask=%b reason=%0d scheduler_state=%0d",
            dut.rgb_done,dut.rgb_failed,dut.rgb_channel,dut.rgb_finished_mask,
            dut.rgb_error_reason,dut.u_rgb.state);
         $display("DIAG: core_ready=%b core_busy=%b core_done=%b core_range_error=%b core_protocol_error=%b",
            dut.u_rgb.core_ready,dut.u_rgb.core_busy,dut.u_rgb.core_done,
            dut.u_rgb.core_range_error,dut.u_rgb.core_protocol_error);
         $display("DIAG: input_index=%0d pixel_index=%0d core_iter=%0d total_cycles=%0d R=%0d G=%0d B=%0d",
            dut.u_rgb.input_index,dut.u_rgb.pixel_index,dut.rgb_iter,
            dut.rgb_total_cycles,dut.rgb_cycles_r,dut.rgb_cycles_g,dut.rgb_cycles_b);
         $display("DIAG: packet_crc_errors=%0d packet_format_errors=%0d fifo_level=%0d",
            dut.crc_error_count,dut.format_error_count,dut.fifo_level);
         $fatal(1,"RGB scheduler aborted: reason 1=range, 2=protocol, 3=core load readiness");
      end
      query_status(16'h3012);
      if(last_payload[0][2]!==1 || last_payload[4]!==7)
         $fatal(1,"RGB DONE status wrong");
      $display("PASS: RGB independent FPGA 3x1 FISTA, status DONE, mask=111");
      checked=0;
      for(chan=0;chan<3;chan=chan+1) begin
        for(chunk=0;chunk<128;chunk=chunk+1) begin
           payload[0]=chan;payload[1]=chunk;
           send_packet(8'h56,16'h4000+chan*128+chunk,2);
           read_reply(8'h57,16'h4000+chan*128+chunk,256);
           for(i=0;i<128;i=i+1) begin
              word_id=chan*16384+chunk*128+i;
              if({last_payload[2*i+1],last_payload[2*i]}!==golden[word_id]) begin
                errors=errors+1;
                if(errors<=8) $display("[FAIL] channel=%0d pixel=%0d got=%04x want=%04x",
                     chan,chunk*128+i,{last_payload[2*i+1],last_payload[2*i]},golden[word_id]);
              end
              checked=checked+1;
           end
        end
      end
      if(errors!=0 || checked!=49152) $fatal(1,"RGB output errors=%0d checked=%0d",errors,checked);
      $display("PASS: R/G/B outputs 49152/49152 bit-exact through 384 real UART response frames");
      send_packet(8'h58,16'h5000,0);read_reply(8'h59,16'h5000,1);
      query_status(16'h5001);
      if({last_payload[3],last_payload[2]}!==0 || last_payload[0][2]!==0)
         $fatal(1,"RGB reset did not clear state");
      $display("PASS: RGB soft clear and reload without resetting the UART PHY");
      $display("ALL TESTS PASSED: Stage-8 RGB128 autonomous UART + REAL core 3x1 iteration");
      $finish;
    end
endmodule
