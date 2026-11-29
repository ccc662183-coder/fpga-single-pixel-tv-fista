`timescale 1ns/1ps
// RTL integration simulation: actual frozen Stage-4C compute, not a stub.
// THREE RGB channels each do one FISTA outer iteration x 35 TV inner steps.
// Expected pixels generated separately by frozen Stage-0.2 Q5.11 Python model.
// Run this after scheduler stub control TB, before implementing 40-round board.
module tb_rgb_scheduler_real_one_iter;
    reg clk=0; always #10 clk=~clk;
    reg rst_n=0,clear=0,input_write=0,start=0,read_en=0;
    reg [11:0] input_addr=0;
    reg [31:0] input_data=0;
    reg [13:0] read_addr=0;
    wire ready,running,done,failed,read_valid;
    wire [1:0] channel,error_reason;
    wire [2:0] finished_mask;
    wire [5:0] iteration;
    wire [31:0] total_cycles,r_cycles,g_cycles,b_cycles;
    wire [15:0] read_data;
    reg [31:0] measured[0:3071];
    reg [15:0] expected[0:12287];
    integer i,cycles=0,mismatches=0;
    rgb_fista_scheduler #(.OUTER_ITERS(1),.TV_INNER_STEPS(35)) dut(
      .clk(clk),.rst_n(rst_n),.clear(clear),.input_write(input_write),
      .input_addr(input_addr),.input_data(input_data),.start(start),
      .ready(ready),.running(running),.done(done),.failed(failed),
      .channel(channel),.finished_mask(finished_mask),.iteration(iteration),
      .total_cycles(total_cycles),.cycles_r(r_cycles),.cycles_g(g_cycles),.cycles_b(b_cycles),
      .error_reason(error_reason),.host_read_en(read_en),.host_read_addr(read_addr),
      .host_read_valid(read_valid),.host_read_data(read_data)
    );
    initial begin
      $readmemh("demo_rgb_packed_meas_3072.mem",measured);
      $readmemh("demo_rgb_expected_oneiter_12288.mem",expected);
      repeat(8) @(negedge clk); rst_n=1;
      repeat(4) @(negedge clk);
      if(!ready) $fatal(1,"RGB real-core scheduler not idle");
      for(i=0;i<3072;i=i+1) begin
        input_write=1;input_addr=i;input_data=measured[i];
        @(negedge clk);
      end
      input_write=0;start=1;
      @(negedge clk);start=0;
      while(!done && !failed && cycles<55000000) begin
         @(negedge clk);cycles=cycles+1;
      end
      if(failed || !done || finished_mask!==3'b111)
         $fatal(1,"Failed: done=%b failed=%b reason=%d mask=%b after %d clocks",done,failed,error_reason,finished_mask,cycles);
      for(i=0;i<12288;i=i+1) begin
          read_addr=i;read_en=1;
          @(negedge clk);read_en=0;
          if(!read_valid || read_data !== expected[i]) begin
             mismatches=mismatches+1;
             if(mismatches<=8) $display("MISMATCH %0d got %0d expected %0d valid=%b",i,read_data,expected[i],read_valid);
          end
          @(negedge clk);
      end
      if(mismatches) $fatal(1,"RGB bit-exact errors %0d",mismatches);
      $display("PASS: 3 RGB channels with REAL Stage-4C core, one outer x35 inner, 12288/12288 bit-exact");
      $display("PASS: autonomous scheduler R/G/B cycles %0d %0d %0d total=%0d",r_cycles,g_cycles,b_cycles,total_cycles);
      $display("ALL TESTS PASSED: Stage-6B Scheme-B real-core 3x1-iteration XSim");
      $finish;
    end
    initial begin
      #1200000000;
      $fatal(1,"Scheme-B real-core 1-iteration 3-channel watchdog hit");
    end
endmodule
