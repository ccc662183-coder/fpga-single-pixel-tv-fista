`timescale 1ns/1ps
// Stage-8 scheduler-only stress. This test deliberately uses an artificial
// TV-FISTA stub: proves 3-way sequencing, addresses, input/output buffering.
// It does NOT prove the real TV-FISTA arithmetic or on-board UART.
module tb_rgb128_scheduler_stub;
    reg clk=0;always #10 clk=~clk;
    reg rst_n=0, clear=0,input_write=0,start=0,host_read_en=0;
    reg [13:0] input_addr=0;
    reg [31:0] input_data=0;
    reg [15:0] host_read_addr=0;
    wire ready,running,done,failed,host_read_valid;
    wire [1:0] channel,error_reason;
    wire [2:0] finished_mask;
    wire [5:0] iteration;
    wire [31:0] total_cycles,cycles_r,cycles_g,cycles_b;
    wire [15:0] host_read_data;
    integer j,errors=0,cycles=0,expected,read_value;

    rgb128_fista_scheduler #(.OUTER_ITERS(1),.TV_INNER_STEPS(35)) dut (
      .clk(clk),.rst_n(rst_n),.clear(clear),.input_write(input_write),
      .input_addr(input_addr),.input_data(input_data),.start(start),
      .ready(ready),.running(running),.done(done),.failed(failed),
      .channel(channel),.finished_mask(finished_mask),.iteration(iteration),
      .total_cycles(total_cycles),.cycles_r(cycles_r),.cycles_g(cycles_g),
      .cycles_b(cycles_b),.error_reason(error_reason),
      .host_read_en(host_read_en),.host_read_addr(host_read_addr),
      .host_read_valid(host_read_valid),.host_read_data(host_read_data)
    );

    initial begin
      repeat(10) @(negedge clk);
      rst_n=1;
      // Channel markers: each of the 4096 words has its channel ID in bits[31:24].
      for(j=0;j<12288;j=j+1)begin
        @(negedge clk);
        input_write=1;
        input_addr=j;
        input_data=((j/4096)<<24) | (j%4096);
      end
      @(negedge clk);input_write=0;
      if(!ready) $fatal(1,"Scheduler not READY after loading buffers");
      @(negedge clk);start=1;
      @(negedge clk);start=0;
      while(!done && !failed && cycles<300000)begin
        @(negedge clk);cycles=cycles+1;
      end
      if(failed || !done)$fatal(1,"Scheduler did not finish 3 channels; reason=%0d ch=%0d mask=%b",error_reason,channel,finished_mask);
      if(finished_mask!==3'b111)$fatal(1,"finished_mask expected 111 got %b",finished_mask);
      if(cycles_r==0 || cycles_g==0 || cycles_b==0 || total_cycles!=(cycles_r+cycles_g+cycles_b))
        $fatal(1,"Cycle accounting failed total=%0d rgb=%0d/%0d/%0d",total_cycles,cycles_r,cycles_g,cycles_b);
      // Exhaustive 49,152 output values using a synchronous host read pulse.
      for(j=0;j<49152;j=j+1)begin
        @(negedge clk); host_read_en=1;host_read_addr=j;
        @(posedge clk);#1;
        if(host_read_valid!==1) $fatal(1,"Read valid missing at %0d",j);
        expected=(((j/16384)*300)+(j%16384))%2048;
        read_value=host_read_data;
        if(read_value!==expected)begin
          errors=errors+1;
          if(errors<=8)$display("Mismatch index=%0d actual=%0d expected=%0d",j,read_value,expected);
        end
        @(negedge clk);host_read_en=0;
      end
      if(errors)$fatal(1,"Scheduler stub pixel errors=%0d",errors);
      $display("PASS: scheduler automatically completed channels R/G/B (one start)");
      $display("PASS: 12288 input words, 49152 output pixels (synthetic compute stub), all addresses exact");
      $display("PASS: independent channel cycle accounting and final mask 111");
      $display("ALL TESTS PASSED: Stage-8 scheduler STUB ONLY (NOT REAL TV-FISTA)");
      $finish;
    end
endmodule

// Stub ONLY. Mimics Stage7E's synchronous result latency and sequential load
// interface. Initial output depends on first word's channel marker.
module tv_fista_top_stage7e #(
    parameter integer OUTER_ITERS=1,parameter integer TV_INNER_STEPS=35
)(
    input wire clk,rst_n,
    input wire meas_load_we,input wire [11:0] meas_load_addr,input wire signed [31:0] meas_load_data,
    output wire meas_load_ready,input wire start,
    output wire ready,output wire busy,output reg done,
    output reg range_error,protocol_error,
    output reg [5:0] outer_iter,
    input wire result_read_en,input wire [13:0] result_read_addr,
    output reg result_read_valid,output reg signed [15:0] result_read_data
);
  reg [12:0] loaded=0;
  reg [7:0] channel_marker=0;
  reg [4:0] count=0;
  reg [1:0] state=0;
  assign meas_load_ready=(loaded<4096 && state==0);
  assign ready=(loaded==4096 && state==0);
  assign busy=state==1;
  reg [13:0] read_hold=0;
  always @(posedge clk)begin
    if(!rst_n)begin
      loaded<=0;channel_marker<=0;count<=0;state<=0;
      done<=0;outer_iter<=0;result_read_valid<=0;range_error<=0;protocol_error<=0;
      result_read_data<=0;
    end else begin
      done<=0;
      if(meas_load_we && meas_load_ready) begin
        if(meas_load_addr!=loaded[11:0]) protocol_error<=1;
        else begin
          loaded<=loaded+1;
          if(loaded==0)channel_marker<=meas_load_data[31:24];
          if(meas_load_data[31:24] != channel_marker && loaded!=0)protocol_error<=1;
        end
      end
      if(start && ready)begin state<=1;count<=0;end
      if(state==1)begin
        count<=count+1;
        if(count==10)begin state<=0;outer_iter<=OUTER_ITERS-1;done<=1;end
      end
      result_read_valid<=result_read_en && loaded==4096 && state==0;
      if(result_read_en) result_read_data<=((channel_marker*300)+result_read_addr)%2048;
    end
  end
endmodule
