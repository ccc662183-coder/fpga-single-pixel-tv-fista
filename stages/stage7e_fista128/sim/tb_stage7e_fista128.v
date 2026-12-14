`timescale 1ns/1ps
// Stage-7E: full 128x128 RTL top. Every test runs with the real 35-step TV Prox.
// No acceleration by bypassing TV or replacing Stage-7C with an ideal model.
module stage7e_fista128_case #(
    parameter integer OUTER_ITERS = 1,
    parameter integer CASE_ID = 0
) ();
    localparam integer N = 16384;
    localparam integer M = 4096;
    localparam integer MAX_COMPUTE_CYCLES = (OUTER_ITERS == 40) ? 1500000000 : 90000000;
    reg clk = 0;
    always #10 clk = ~clk;
    reg rst_n = 0;
    reg meas_load_we = 0;
    reg [11:0] meas_load_addr = 0;
    reg signed [31:0] meas_load_data = 0;
    wire meas_load_ready;
    reg start = 0;
    wire ready,busy,done,range_error,protocol_error;
    wire [5:0] outer_iter;
    reg result_read_en = 0;
    reg [13:0] result_read_addr = 0;
    wire result_read_valid;
    wire signed [15:0] result_read_data;
    reg signed [31:0] measurements [0:M-1];
    reg signed [15:0] expected [0:N-1];
    integer i,cycles,errors;
    reg finished = 0;
    integer min_out,max_out;
    reg signed [63:0] sum_out;

    tv_fista_top_stage7e #(.OUTER_ITERS(OUTER_ITERS),.TV_INNER_STEPS(35)) dut (
        .clk(clk),.rst_n(rst_n),
        .meas_load_we(meas_load_we),.meas_load_addr(meas_load_addr),
        .meas_load_data(meas_load_data),.meas_load_ready(meas_load_ready),
        .start(start),.ready(ready),.busy(busy),.done(done),
        .range_error(range_error),.protocol_error(protocol_error),
        .outer_iter(outer_iter),
        .result_read_en(result_read_en),.result_read_addr(result_read_addr),
        .result_read_valid(result_read_valid),.result_read_data(result_read_data)
    );

    initial begin : watchdog
        // Keep each delay within signed 32-bit range for XSim 2019.2.
        repeat (30) #1000000000;
        if (!finished) begin
            $display("FAIL: Stage7E global timeout, CASE=%0d OUTER=%0d iter=%0d",CASE_ID,OUTER_ITERS,outer_iter);
            $fatal(1);
        end
    end

    always @(outer_iter) begin
        if (rst_n && OUTER_ITERS == 40 && outer_iter > 0 && outer_iter < 40)
            $display("INFO: Stage7E completed %0d/40 FISTA rounds",outer_iter);
    end

    initial begin
        if (CASE_ID == 0) begin
            $readmemh("cat_meas.mem",measurements);
            if (OUTER_ITERS == 1) $readmemh("cat_expected_iter1.mem",expected);
            else $readmemh("cat_expected_final.mem",expected);
        end else if (CASE_ID == 1) begin
            $readmemh("rocket_meas.mem",measurements);
            if (OUTER_ITERS == 1) $readmemh("rocket_expected_iter1.mem",expected);
            else $readmemh("rocket_expected_final.mem",expected);
        end else if (CASE_ID == 2) begin
            $readmemh("rgb_r_meas.mem",measurements);
            if (OUTER_ITERS == 1) $readmemh("rgb_r_expected_iter1.mem",expected);
            else $readmemh("rgb_r_expected_final.mem",expected);
        end else begin
            $display("FAIL: unsupported CASE_ID %0d",CASE_ID);$fatal(1);
        end
        if (OUTER_ITERS != 1 && OUTER_ITERS != 40) begin
            $display("FAIL: supported OUTER_ITERS = 1 or 40");$fatal(1);
        end
        repeat (8) @(negedge clk);
        rst_n=1;
        for(i=0;i<M;i=i+1) begin
            @(negedge clk);
            if (meas_load_ready !== 1'b1) begin
                $display("FAIL: not ready to load measurement addr=%0d",i);$fatal(1);
            end
            meas_load_we=1;
            meas_load_addr=i[11:0];
            meas_load_data=measurements[i];
        end
        @(negedge clk);
        meas_load_we=0;
        meas_load_addr=0;
        meas_load_data=0;
        if (ready !== 1'b1 || meas_load_ready !== 1'b0) begin
            $display("FAIL: measurement count mismatch ready=%b load_ready=%b",ready,meas_load_ready);
            $fatal(1);
        end
        @(negedge clk);start=1;
        @(negedge clk);start=0;
        cycles=0;
        while (done !== 1'b1 && range_error !== 1'b1 && protocol_error !== 1'b1) begin
            @(negedge clk);
            cycles=cycles+1;
            if (cycles>MAX_COMPUTE_CYCLES) begin
                $display("FAIL: Stage7E compute timeout CASE=%0d outer=%0d cycles=%0d",CASE_ID,outer_iter,cycles);
                $fatal(1);
            end
        end
        if(done!==1'b1 || range_error!==1'b0 || protocol_error!==1'b0) begin
            $display("FAIL: Stage7E flags CASE=%0d done=%b range=%b protocol=%b iter=%0d",CASE_ID,done,range_error,protocol_error,outer_iter);
            $fatal(1);
        end
        errors=0;sum_out=0;min_out=32767;max_out=-32768;
        for(i=0;i<N;i=i+1) begin
            @(negedge clk);
            result_read_en=1;
            result_read_addr=i[13:0];
            @(posedge clk);#1;
            if (result_read_valid!==1'b1) begin
                errors=errors+1;
                if(errors<=10)$display("FAIL: read_valid at pixel %0d",i);
            end
            if (result_read_data!==expected[i]) begin
                errors=errors+1;
                if(errors<=10)$display("FAIL: pixel %0d got=%0d expected=%0d",i,$signed(result_read_data),$signed(expected[i]));
            end
            sum_out=sum_out+$signed(result_read_data);
            if ($signed(result_read_data)<min_out)min_out=$signed(result_read_data);
            if ($signed(result_read_data)>max_out)max_out=$signed(result_read_data);
        end
        @(negedge clk);result_read_en=0;
        if(errors!=0)begin $display("FAIL: Stage7E mismatches=%0d",errors);$fatal(1);end
        $display("PASS: Stage-7E case=%0d outer=%0d inner=35 output 16384/16384 exact, cycles=%0d min=%0d max=%0d sum=%0d",CASE_ID,OUTER_ITERS,cycles,min_out,max_out,sum_out);
        finished=1;
        $display("ALL TESTS PASSED: Stage-7E integrated FISTA 128x128 case=%0d outer=%0d inner=35 values=16384",CASE_ID,OUTER_ITERS);
        $finish;
    end
endmodule

module tb_stage7e_cat_one;
    stage7e_fista128_case #(.OUTER_ITERS(1),.CASE_ID(0)) testcase();
endmodule
module tb_stage7e_rocket_one;
    stage7e_fista128_case #(.OUTER_ITERS(1),.CASE_ID(1)) testcase();
endmodule
module tb_stage7e_rgb_r_one;
    stage7e_fista128_case #(.OUTER_ITERS(1),.CASE_ID(2)) testcase();
endmodule
module tb_stage7e_cat_full40;
    stage7e_fista128_case #(.OUTER_ITERS(40),.CASE_ID(0)) testcase();
endmodule
module tb_stage7e_rocket_full40;
    stage7e_fista128_case #(.OUTER_ITERS(40),.CASE_ID(1)) testcase();
endmodule
