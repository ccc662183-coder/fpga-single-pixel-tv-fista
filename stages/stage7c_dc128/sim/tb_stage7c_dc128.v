`timescale 1ns / 1ps
// Stage-7C independent 128x128 data-consistency verification.
// LOAD y[4096], INIT W'y [16384], LOAD z[16384], PROJECT z-W'(Wz-y)[16384].
module tb_stage7c_dc128;
 localparam integer N=16384, K=4096;
 reg clk=0; always #10 clk=~clk;
 reg rst_n=0, start=0, init_start=0, load_we=0, load_kind=0, read_en=0;
 reg [13:0] load_addr=0, read_addr=0;
 reg signed [31:0] load_data=0;
 wire ready,busy,done,range_error,read_valid;
 wire signed [15:0] read_data;
 data_consistency_fista_q11_stage7c dut(
   .clk(clk), .rst_n(rst_n),.start(start),.init_start(init_start),
   .ready(ready),.busy(busy),.done(done),.range_error(range_error),
   .load_we(load_we),.load_kind(load_kind),.load_addr(load_addr),.load_data(load_data),
   .read_en(read_en),.read_addr(read_addr),.read_valid(read_valid),.read_data(read_data));
 reg signed [31:0] y[0:K-1];
 reg signed [15:0] z[0:N-1],init_expected[0:N-1],project_expected[0:N-1];
 integer i,c,t,err,pass_count=0,cycle_counter;
 initial begin
  #160000000;
  $display("FAIL: Stage-7C global watchdog timeout");$fatal(1);
 end
 task load_case;
 input integer case_id;
 begin
  case(case_id)
   0: begin
    $readmemh("cat_meas.mem",y);$readmemh("cat_z.mem",z);
    $readmemh("cat_init_expected.mem",init_expected);$readmemh("cat_project_expected.mem",project_expected);
   end
   1: begin
    $readmemh("rocket_meas.mem",y);$readmemh("rocket_z.mem",z);
    $readmemh("rocket_init_expected.mem",init_expected);$readmemh("rocket_project_expected.mem",project_expected);
   end
   2: begin
    $readmemh("rgb_r_meas.mem",y);$readmemh("rgb_r_z.mem",z);
    $readmemh("rgb_r_init_expected.mem",init_expected);$readmemh("rgb_r_project_expected.mem",project_expected);
   end
   default:$fatal(1,"unknown case");
  endcase
 end
 endtask
 task load_measurements;
 begin
   if(ready!==1'b1)$fatal(1,"not ready for measurements");
   for (i=0;i<K;i=i+1)begin
     @(negedge clk);load_we=1;load_kind=1;load_addr=i;load_data=y[i];
   end
   @(negedge clk);load_we=0;load_kind=0;load_addr=0;load_data=0;
 end
 endtask
 task load_image;
 begin
   if(ready!==1'b1)$fatal(1,"not ready for image z");
   for(i=0;i<N;i=i+1)begin
     @(negedge clk);load_we=1;load_kind=0;load_addr=i;load_data={{16{z[i][15]}},z[i]};
   end
   @(negedge clk);load_we=0;load_kind=0;load_addr=0;load_data=0;
 end
 endtask
 task launch_and_wait;
 input integer init_mode;
 begin
   if (ready!==1'b1) $fatal(1,"module not ready to start");
   @(negedge clk);if(init_mode) init_start=1;else start=1;
   @(negedge clk);start=0;init_start=0;
   cycle_counter=0;
   while(done!==1'b1)begin
      @(negedge clk);cycle_counter=cycle_counter+1;
      if(cycle_counter>1700000)$fatal(1,"Stage7C timeout mode=%0d",init_mode);
   end
   @(negedge clk);
   if(ready!==1'b1 || range_error!==1'b0)
      $fatal(1,"Stage7C bad ready/range_error init_mode=%0d ready=%b range_error=%b",init_mode,ready,range_error);
 end
 endtask
 task verify_outputs;
 input integer init_mode;
 begin
   err=0;
   for(i=0;i<N;i=i+1)begin
      @(negedge clk);read_en=1;read_addr=i;
      @(posedge clk);#1;
      if(read_valid!==1'b1)$fatal(1,"read valid missing index=%0d",i);
      if(init_mode)begin
        if(read_data!==init_expected[i])begin
          err=err+1;
          if(err<=5)$display("INIT MISMATCH case=%0d i=%0d got=%0d expected=%0d",c,i,read_data,init_expected[i]);
        end
      end else begin
        if(read_data!==project_expected[i])begin
          err=err+1;
          if(err<=5)$display("PROJECT MISMATCH case=%0d i=%0d got=%0d expected=%0d",c,i,read_data,project_expected[i]);
        end
      end
   end
   @(negedge clk);read_en=0;
   if(err!=0)$fatal(1,"Stage7C mismatches mode=%0d err=%0d",init_mode,err);
   $display("PASS: case %0d: %s 16384/16384 exact, cycles=%0d",c,
         init_mode?"INIT W'y":"PROJECT z-W'(Wz-y)",cycle_counter);
 end
 endtask
 initial begin
   repeat(6)@(negedge clk);rst_n=1;
   repeat(4)@(negedge clk);
   for(c=0;c<3;c=c+1)begin
      load_case(c);load_measurements();launch_and_wait(1);verify_outputs(1);
      load_image();launch_and_wait(0);verify_outputs(0);
      pass_count=pass_count+1;
   end
   if(pass_count!=3)$fatal(1,"case count");
   $display("ALL TESTS PASSED: Stage-7C 128x128 init+data-consistency (3 cases, 98304 values checked)");
   $finish;
 end
endmodule
