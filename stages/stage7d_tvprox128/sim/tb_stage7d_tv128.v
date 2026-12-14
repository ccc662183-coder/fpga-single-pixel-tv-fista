`timescale 1ns/1ps
// Stage7D 128x128 standalone TV Prox; no FISTA/UART/real-board claims.
module tb_stage7d_tv128 #(
  parameter integer INNER_STEPS=1,
  parameter integer CASE_COUNT=3
);
 localparam integer N=16384;
 reg clk=0; always #10 clk=~clk;
 reg rst_n=0,load_we=0,start=0,read_en=0;
 reg [13:0] load_addr=0,read_addr=0;
 reg signed [15:0] load_data=0;
 wire ready,busy,done,read_valid;
 wire [15:0] read_data;
 reg [15:0] f[0:N-1];
 reg [15:0] expected[0:N-1];
 integer i,c,err,pass_count=0,cycles;
 tv_prox128_bram_q11 #(.INNER_STEPS(INNER_STEPS)) dut(
  .clk(clk),.rst_n(rst_n),.load_we(load_we),.load_addr(load_addr),
  .load_data(load_data),.start(start),.ready(ready),.busy(busy),.done(done),
  .read_en(read_en),.read_addr(read_addr),.read_valid(read_valid),.read_data(read_data));
 initial begin
  // Keep each delay within signed 32-bit range for XSim 2019.2.
        repeat (5) #500000000;
  $display("FAIL: Stage-7D global watchdog (maybe slow or stuck)");$fatal(1);
 end
 task select_case;
 input integer which;
 begin
  case(which)
   0:begin $readmemh("cat_f.mem",f);
    if(INNER_STEPS==1)$readmemh("cat_expected_1.mem",expected);
    else $readmemh("cat_expected_35.mem",expected);end
   1:begin $readmemh("rocket_f.mem",f);
    if(INNER_STEPS==1)$readmemh("rocket_expected_1.mem",expected);
    else $readmemh("rocket_expected_35.mem",expected);end
   2:begin $readmemh("rgb_r_f.mem",f);
    if(INNER_STEPS==1)$readmemh("rgb_r_expected_1.mem",expected);
    else $readmemh("rgb_r_expected_35.mem",expected);end
   default:$fatal(1,"bad case id");
  endcase
 end
 endtask
 task do_one;
 begin
  select_case(c);
  if(ready!==1'b1)$fatal(1,"DUT not ready at case start");
  for(i=0;i<N;i=i+1)begin
   @(negedge clk); load_we=1;load_addr=i;load_data=f[i];
  end
  @(negedge clk);load_we=0;load_addr=0;load_data=0;
  if(ready!==1'b1)$fatal(1,"DUT not ready after load");
  @(negedge clk);start=1;
  @(negedge clk);start=0;
  cycles=0;
  while(done!==1'b1)begin
   @(negedge clk);cycles=cycles+1;
   if(cycles>27000000)$fatal(1,"DUT per-case cycle timeout: %0d",cycles);
  end
  @(negedge clk);
  if(ready!==1'b1)$fatal(1,"DUT not ready after done");
  err=0;
  for(i=0;i<N;i=i+1)begin
   @(negedge clk);read_en=1;read_addr=i;
   @(posedge clk);#1;
   if(read_valid!==1'b1 || read_data!==expected[i])begin
    err=err+1;
    if(err<=8)$display("MISMATCH case=%0d steps=%0d i=%0d got=%0d expect=%0d valid=%b",c,INNER_STEPS,i,$signed(read_data),$signed(expected[i]),read_valid);
   end
  end
  @(negedge clk);read_en=0;
  if(err!=0)$fatal(1,"TV Prox incorrect: case=%0d errors=%0d",c,err);
  $display("PASS: Stage-7D case=%0d inner=%0d TV prox 16384/16384 exact, cycles=%0d",c,INNER_STEPS,cycles);
 end
 endtask
 initial begin
  if(INNER_STEPS!=1 && INNER_STEPS!=35)$fatal(1,"Only 1 and 35 golden steps provided");
  if(CASE_COUNT<1 || CASE_COUNT>3)$fatal(1,"CASE_COUNT out of bounds");
  repeat(8)@(negedge clk);rst_n=1;
  repeat(4)@(negedge clk);
  for(c=0;c<CASE_COUNT;c=c+1)begin do_one();pass_count=pass_count+1;end
  $display("ALL TESTS PASSED: Stage-7D 128x128 TV Prox inner=%0d cases=%0d values=%0d",INNER_STEPS,pass_count,pass_count*N);
  $finish;
 end
endmodule
