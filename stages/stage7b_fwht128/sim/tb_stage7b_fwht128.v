`timescale 1ns / 1ps
// Stage-7B 128x128 (16384-point) signed integer FWHT integration test.
// Drives ALL addresses via the public single-port BRAM interface, compares
// ALL raw S32 results and ALL normalized (arithmetic >>>7) results.
// This TB is standalone: not a FISTA pipeline or real-board test.
module tb_stage7b_fwht128;
    localparam integer LOG2_POINTS=14;
    localparam integer N=(1 << LOG2_POINTS);
    localparam integer FWHT_BUTTERFLIES=(N/2)*LOG2_POINTS;
    localparam integer EXPECTED_RUN_CYCLES=(4*FWHT_BUTTERFLIES+1);

    reg clk=1'b0;
    always #10 clk=~clk; // 50MHz
    reg rst_n=1'b0;
    reg start=1'b0;
    reg ext_we=1'b0;
    reg [LOG2_POINTS-1:0] ext_addr=0;
    reg signed [31:0] ext_wdata_s32=0;
    wire signed [31:0] ext_rdata_raw_s32, ext_rdata_norm_s32;
    wire ready,done;

    reg signed [31:0] input_words [0:N-1];
    reg signed [31:0] expected_raw [0:N-1];
    reg signed [31:0] expected_norm [0:N-1];
    integer i, t, cycles, raw_errors, norm_errors, cases_passed=0;

    fwht_q11_stage7b #(
       .LOG2_POINTS(LOG2_POINTS),
       .NORMALIZATION_SHIFT(7)
    ) dut (
       .clk(clk),.rst_n(rst_n),.start(start),.ready(ready),.done(done),
       .ext_we(ext_we),.ext_addr(ext_addr),.ext_wdata_s32(ext_wdata_s32),
       .ext_rdata_raw_s32(ext_rdata_raw_s32),
       .ext_rdata_norm_s32(ext_rdata_norm_s32)
    );

    // Stop deadlocks; full 5-case test should complete in well below 140ms
    // of SIMULATED 50MHz clock time (host wall-clock time is different).
    initial begin
        #140000000;
        $display("FAIL: Stage-7B global watchdog timeout");
        $fatal(1);
    end

    task load_vectors;
      input integer case_id;
      begin
        case (case_id)
          0: begin
            $readmemh("cat128_q11_input.mem",input_words);
            $readmemh("cat128_q11_raw.mem",expected_raw);
            $readmemh("cat128_q11_norm.mem",expected_norm);
          end
          1: begin
            $readmemh("signed_random_input.mem",input_words);
            $readmemh("signed_random_raw.mem",expected_raw);
            $readmemh("signed_random_norm.mem",expected_norm);
          end
          2: begin
            $readmemh("negative_impulses_input.mem",input_words);
            $readmemh("negative_impulses_raw.mem",expected_raw);
            $readmemh("negative_impulses_norm.mem",expected_norm);
          end
          3: begin
            $readmemh("constant_neg7_input.mem",input_words);
            $readmemh("constant_neg7_raw.mem",expected_raw);
            $readmemh("constant_neg7_norm.mem",expected_norm);
          end
          4: begin
            $readmemh("checker_pm2048_input.mem",input_words);
            $readmemh("checker_pm2048_raw.mem",expected_raw);
            $readmemh("checker_pm2048_norm.mem",expected_norm);
          end
          default: begin
            $display("FAIL: invalid case_id=%0d",case_id);
            $fatal(1);
          end
        endcase
      end
    endtask

    task run_case;
      input integer case_id;
      begin
        load_vectors(case_id);
        if (ready !== 1'b1) begin
          $display("FAIL: FWHT not ready before load case=%0d",case_id);
          $fatal(1);
        end

        // Load 16384 input words to the single-port BRAM.
        for (i=0;i<N;i=i+1) begin
          @(negedge clk);
          ext_we=1'b1;
          ext_addr=i[LOG2_POINTS-1:0];
          ext_wdata_s32=input_words[i];
        end
        @(negedge clk);
        ext_we=1'b0;
        ext_wdata_s32=0;
        if (ready !== 1'b1) begin
          $display("FAIL: FWHT not ready after loading");
          $fatal(1);
        end
        // Launch precisely one transform.
        start=1'b1;
        @(negedge clk);
        start=1'b0;
        cycles=0;
        while (done !== 1'b1) begin
          @(negedge clk);
          cycles=cycles+1;
          if (cycles>EXPECTED_RUN_CYCLES+10) begin
            $display("FAIL: FWHT timeout case=%0d cycles=%0d",case_id,cycles);
            $fatal(1);
          end
        end
        if (cycles<EXPECTED_RUN_CYCLES-3 || cycles>EXPECTED_RUN_CYCLES+3) begin
          $display("FAIL: unexpected 16384-point FWHT cycles=%0d expected~%0d",cycles,EXPECTED_RUN_CYCLES);
          $fatal(1);
        end
        @(negedge clk);
        if (ready !== 1'b1) begin
          $display("FAIL: FWHT not ready after DONE case=%0d",case_id);
          $fatal(1);
        end

        // Verify synchronous RAM read latency: assert address at falling
        // edge, sample AFTER following rising edge and 1ns settle.
        raw_errors=0;
        norm_errors=0;
        for (i=0;i<N;i=i+1) begin
          @(negedge clk);
          ext_addr=i[LOG2_POINTS-1:0];
          @(posedge clk);
          #1;
          if (ext_rdata_raw_s32 !== expected_raw[i]) begin
            raw_errors=raw_errors+1;
            if (raw_errors<=6)
              $display("RAW MISMATCH case=%0d index=%0d got=%0d expected=%0d",
                 case_id,i,ext_rdata_raw_s32,expected_raw[i]);
          end
          if (ext_rdata_norm_s32 !== expected_norm[i]) begin
            norm_errors=norm_errors+1;
            if (norm_errors<=6)
              $display("NORM MISMATCH case=%0d index=%0d got=%0d expected=%0d",
                  case_id,i,ext_rdata_norm_s32,expected_norm[i]);
          end
        end
        if (raw_errors!=0 || norm_errors!=0) begin
          $display("FAIL: case=%0d raw errors=%0d norm errors=%0d",case_id,raw_errors,norm_errors);
          $fatal(1);
        end
        cases_passed=cases_passed+1;
        $display("PASS: case %0d: raw 16384/16384 exact, >>>7 16384/16384 exact, cycles=%0d",
                 case_id,cycles);
      end
    endtask

    initial begin
      repeat(6) @(negedge clk);
      rst_n=1'b1;
      repeat(3) @(negedge clk);
      for(t=0;t<5;t=t+1) begin
        run_case(t);
      end
      if(cases_passed!==5) $fatal(1,"case count mismatch");
      $display("ALL TESTS PASSED: Stage-7B 16384-point FWHT raw+normalized (5 cases, 163840 values checked)");
      $finish;
    end
endmodule
