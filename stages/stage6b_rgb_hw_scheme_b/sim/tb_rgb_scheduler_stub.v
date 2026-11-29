`timescale 1ns/1ps
// SCHEME-B SCHEDULER CONTROL TEST: standalone synthetic compute STUB.
// No TV-FISTA math in this simulation. Proves reset/loading/channel order,
// 12288 16-bit pixels are correctly buffered, and PC reads exact channel.
module tb_rgb_scheduler_stub;
    reg clk=0; always #10 clk=~clk;
    reg rst_n=0,clear=0,wr=0,start=0,read_en=0;
    reg [11:0] wr_addr=0;
    reg [31:0] wr_data=0;
    reg [13:0] read_addr=0;
    wire ready,running,done,failed,host_valid;
    wire [1:0] channel,error_reason;
    wire [2:0] finished_mask;
    wire [5:0] iteration;
    wire [31:0] total_cycles,r_cycles,g_cycles,b_cycles;
    wire [15:0] host_data;

    rgb_fista_scheduler #(.OUTER_ITERS(1),.TV_INNER_STEPS(1)) dut (
      .clk(clk),.rst_n(rst_n),.clear(clear),.input_write(wr),
      .input_addr(wr_addr),.input_data(wr_data),.start(start),
      .ready(ready),.running(running),.done(done),.failed(failed),
      .channel(channel),.finished_mask(finished_mask),.iteration(iteration),
      .total_cycles(total_cycles),.cycles_r(r_cycles),.cycles_g(g_cycles),.cycles_b(b_cycles),
      .error_reason(error_reason),.host_read_en(read_en),.host_read_addr(read_addr),
      .host_read_valid(host_valid),.host_read_data(host_data)
    );

    integer i,j,k,err=0, expected, cycles=0;
    initial begin
        repeat(7) @(negedge clk);
        rst_n=1;
        repeat(3) @(negedge clk);
        if(!ready) $fatal(1,"scheduler not idle after reset");
        for(i=0;i<3072;i=i+1) begin
            wr=1; wr_addr=i;
            wr_data=(i<1024)? 32'd11 : ((i<2048)?32'd22:32'd33);
            @(negedge clk);
        end
        wr=0;
        start=1;
        @(negedge clk);
        start=0;
        if(!running) $fatal(1,"scheduler never started");
        while(!done && !failed && cycles<200000) begin
            @(negedge clk);
            cycles=cycles+1;
        end
        if(failed || !done || finished_mask!=3'b111)
            $fatal(1,"controller did not finish R/G/B: done=%b failed=%b mask=%b",done,failed,finished_mask);
        if(total_cycles != (r_cycles+g_cycles+b_cycles) || r_cycles==0 || g_cycles==0 || b_cycles==0)
            $fatal(1,"bad core cycle account %d %d %d %d",total_cycles,r_cycles,g_cycles,b_cycles);
        $display("PASS: autonomous R->G->B; total busy cycles=%0d; R/G/B=%0d/%0d/%0d",total_cycles,r_cycles,g_cycles,b_cycles);
        for(i=0;i<12288;i=i+1) begin
            read_addr=i;
            read_en=1;
            @(negedge clk);
            read_en=0;
            if(!host_valid) $fatal(1,"host output not valid at %0d",i);
            expected=((i<4096)?11:((i<8192)?22:33)) + (i%128);
            if(host_data !== expected) begin
                err=err+1;
                if(err<=5) $display("FAIL pixel=%0d actual=%0d wanted=%0d",i,host_data,expected);
            end
            @(negedge clk);
        end
        if(err) $fatal(1,"output mismatch %0d",err);
        $display("PASS: R/G/B 12288/12288 outputs exact, channel-major buffer and readout");
        clear=1;@(negedge clk);clear=0;
        if(!ready || done || finished_mask!=0 || total_cycles!=0)
            $fatal(1,"clear did not reset autonomous scheduler");
        $display("ALL TESTS PASSED: RGB Scheme-B three-channel scheduler (synthetic compute only)");
        $finish;
    end
    initial begin #6000000;$fatal(1,"scheduler TB watchdog exceeded");end
endmodule

// Synthetic behavior stub replacing frozen RTL only in isolated control test.
module tv_fista_top_q11 #(
  parameter integer OUTER_ITERS=1,
  parameter integer TV_INNER_STEPS=1
)(
 input wire clk,input wire rst_n,
 input wire meas_load_we,input wire [9:0] meas_load_addr,
 input wire signed [31:0] meas_load_data,output wire meas_load_ready,
 input wire start,output wire ready,output wire busy,output reg done,
 output wire range_error,output wire protocol_error,
 output wire [5:0] outer_iter,
 input wire result_read_en,input wire [11:0] result_read_addr,
 output reg result_read_valid,output reg signed [15:0] result_read_data
);
 reg [10:0] n;
 reg [2:0] task_count;
 reg active;
 reg finished;
 reg [15:0] marker;
 assign meas_load_ready=(n<1024) && !active;
 assign ready=(n==1024) && !active;
 assign busy=active;
 assign outer_iter=0;
 assign range_error=0;
 assign protocol_error=0;
 always @(posedge clk) begin
   if(!rst_n) begin
     n<=0;marker<=0;finished<=0;active<=0;task_count<=0;
     done<=0;result_read_valid<=0;result_read_data<=0;
   end else begin
     done<=0;
     if(meas_load_we && meas_load_ready && meas_load_addr==n[9:0]) begin
       n<=n+1'b1;
       if(n==0) marker<=meas_load_data[15:0];
     end
     if(start && ready) begin active<=1;task_count<=3;finished<=0;end
     if(active) begin
       if(task_count>0) task_count<=task_count-1'b1;
       else begin active<=0;done<=1;finished<=1;end
     end
     result_read_valid<=finished && result_read_en;
     if(finished && result_read_en)
       result_read_data<=marker + {9'd0,result_read_addr[6:0]};
   end
 end
endmodule
