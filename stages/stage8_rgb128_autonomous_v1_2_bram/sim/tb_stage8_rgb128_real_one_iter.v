`timescale 1ns/1ps
// RTL integration simulation: actual frozen Stage-7E compute, not a stub.
// THREE RGB channels each do one FISTA outer iteration x 35 TV inner steps.
// Expected pixels generated separately by frozen Stage-7A Q5.11 Python model.
// Run this after scheduler stub control TB, before implementing 40-round board.
module tb_stage8_rgb128_real_one_iter;
    reg clk=0; always #10 clk=~clk;
    reg rst_n=0,clear=0,input_write=0,start=0,read_en=0;
    reg [13:0] input_addr=0;
    reg [31:0] input_data=0;
    reg [15:0] read_addr=0;
    wire ready,running,done,failed,read_valid;
    wire [1:0] channel,error_reason;
    wire [2:0] finished_mask;
    wire [5:0] iteration;
    wire [31:0] total_cycles,r_cycles,g_cycles,b_cycles;
    wire [15:0] read_data;
    reg [31:0] measured[0:12287];
    reg [15:0] expected[0:49151];
    integer i,cycles=0,mismatches=0;
    rgb128_fista_scheduler #(.OUTER_ITERS(1),.TV_INNER_STEPS(35)) dut(
      .clk(clk),.rst_n(rst_n),.clear(clear),.input_write(input_write),
      .input_addr(input_addr),.input_data(input_data),.start(start),
      .ready(ready),.running(running),.done(done),.failed(failed),
      .channel(channel),.finished_mask(finished_mask),.iteration(iteration),
      .total_cycles(total_cycles),.cycles_r(r_cycles),.cycles_g(g_cycles),.cycles_b(b_cycles),
      .error_reason(error_reason),.host_read_en(read_en),.host_read_addr(read_addr),
      .host_read_valid(read_valid),.host_read_data(read_data)
    );
    initial begin
      $readmemh("packed_rgb128_meas_12288.mem",measured);
      $readmemh("packed_rgb128_expected_oneiter_49152.mem",expected);
      repeat(8) @(negedge clk); rst_n=1;
      repeat(4) @(negedge clk);
      if(!ready) $fatal(1,"RGB real-core scheduler not idle");
      for(i=0;i<12288;i=i+1) begin
        input_write=1;input_addr=i;input_data=measured[i];
        @(negedge clk);
      end
      input_write=0;start=1;
      @(negedge clk);start=0;
      while(!done && !failed && cycles<350000000) begin
         @(negedge clk);cycles=cycles+1;
      end
      if(failed || !done || finished_mask!==3'b111)
         $fatal(1,"Failed: done=%b failed=%b reason=%d mask=%b after %d clocks",done,failed,error_reason,finished_mask,cycles);
      for(i=0;i<49152;i=i+1) begin
          read_addr=i;read_en=1;
          @(posedge clk); #1;
          if(!read_valid || read_data !== expected[i]) begin
             mismatches=mismatches+1;
             if(mismatches<=8) $display("MISMATCH %0d got %0d expected %0d valid=%b",i,read_data,expected[i],read_valid);
          end
          @(negedge clk);read_en=0;
      end
      if(mismatches) $fatal(1,"RGB bit-exact errors %0d",mismatches);
      $display("PASS: 3 RGB channels with REAL Stage-7E core, one outer x35 inner, 49152/49152 bit-exact");
      $display("PASS: autonomous scheduler R/G/B cycles %0d %0d %0d total=%0d",r_cycles,g_cycles,b_cycles,total_cycles);
      $display("ALL TESTS PASSED: Stage-8 RGB128 real-core 3x1-iteration XSim");
      $finish;
    end
    initial begin
      // Keep each delay within signed 32-bit range for XSim 2019.2.
        repeat (8) #1000000000;
      $fatal(1,"Stage-8 real-core 1-iteration 3-channel watchdog hit");
    end
endmodule
