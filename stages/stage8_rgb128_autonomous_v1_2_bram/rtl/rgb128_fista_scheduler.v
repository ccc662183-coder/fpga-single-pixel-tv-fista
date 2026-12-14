`timescale 1ns/1ps
// Stage-8 RGB128 autonomous scheduler, 50MHz only.
// Sequentially reuses ONE frozen tv_fista_top_stage7e core for three channels.
// Input SRAM: 12288 x32; output SRAM: 49152 x16; distributed over BRAM.
// All raw load and read addresses are packed channel-major, R then G then B.
// Every run resets the compute core between channels; never skips range checks.
module rgb128_fista_scheduler #(
    parameter integer OUTER_ITERS = 40,
    parameter integer TV_INNER_STEPS = 35
)(
    input wire clk,
    input wire rst_n,
    input wire clear,
    input wire input_write,
    input wire [13:0] input_addr,
    input wire [31:0] input_data,
    input wire start,
    output wire ready,
    output wire running,
    output wire done,
    output wire failed,
    output reg [1:0] channel,
    output reg [2:0] finished_mask,
    output wire [5:0] iteration,
    output reg [31:0] total_cycles,
    output reg [31:0] cycles_r,
    output reg [31:0] cycles_g,
    output reg [31:0] cycles_b,
    output reg [1:0] error_reason, // 1=range, 2=protocol, 3=core readiness
    input wire host_read_en,
    input wire [15:0] host_read_addr,
    output reg host_read_valid,
    output wire [15:0] host_read_data
);
    localparam [3:0] IDLE=0, RESET_CORE=1, FETCH_INPUT=2, FEED_INPUT=3,
        WAIT_READY=4, START_CORE=5, RUN_CORE=6, FETCH_PIXEL=7,
        SAVE_PIXEL=8, SWITCH_CHANNEL=9, FINISHED=10, ERROR=11;
    reg [3:0] state;
    reg [3:0] reset_count;
    reg [12:0] input_index;
    reg [14:0] pixel_index;
    reg [31:0] input_data_registered;
    reg [31:0] core_busy_cycles;
    reg [15:0] watchdog; // safeguards unexpected stalls during core loading

    (* ram_style="block" *) reg [31:0] measurements [0:12287];

    // Separate, full-depth 16K x 16 pixel banks. A monolithic 49152 x16
    // declaration may be rounded up to a 65536 x16 physical organization.
    // This is an inference candidate: check actual RAMB36 numbers in Vivado.
    (* ram_style="block" *) reg [15:0] pixels_r [0:16383];
    (* ram_style="block" *) reg [15:0] pixels_g [0:16383];
    (* ram_style="block" *) reg [15:0] pixels_b [0:16383];
    reg [15:0] pixels_r_rd;
    reg [15:0] pixels_g_rd;
    reg [15:0] pixels_b_rd;
    reg [1:0] host_read_bank;

    wire [13:0] input_read_addr = {channel, input_index[11:0]};
    wire pixel_write_en = state == SAVE_PIXEL && core_read_valid && pixel_index < 15'd16384;
    wire pixel_host_read = host_read_en && state == FINISHED && host_read_addr < 16'd49152;

    // All three banks have exactly one clocked read port and one write port.
    // Channel packing and host-side addresses remain R/G/B channel-major.
    always @(posedge clk) begin
        if (input_write && state == IDLE && input_addr < 14'd12288)
            measurements[input_addr] <= input_data;
        if (state == FETCH_INPUT)
            input_data_registered <= measurements[input_read_addr];
    end
    always @(posedge clk) begin
        if (pixel_write_en && channel == 2'd0)
            pixels_r[pixel_index[13:0]] <= core_read_data;
        if (pixel_host_read && host_read_addr[15:14] == 2'd0)
            pixels_r_rd <= pixels_r[host_read_addr[13:0]];
    end
    always @(posedge clk) begin
        if (pixel_write_en && channel == 2'd1)
            pixels_g[pixel_index[13:0]] <= core_read_data;
        if (pixel_host_read && host_read_addr[15:14] == 2'd1)
            pixels_g_rd <= pixels_g[host_read_addr[13:0]];
    end
    always @(posedge clk) begin
        if (pixel_write_en && channel == 2'd2)
            pixels_b[pixel_index[13:0]] <= core_read_data;
        if (pixel_host_read && host_read_addr[15:14] == 2'd2)
            pixels_b_rd <= pixels_b[host_read_addr[13:0]];
    end
    always @(posedge clk) begin
        host_read_valid <= pixel_host_read;
        if (pixel_host_read)
            host_read_bank <= host_read_addr[15:14];
    end
    assign host_read_data = (host_read_bank == 2'd0) ? pixels_r_rd :
                            (host_read_bank == 2'd1) ? pixels_g_rd :
                            (host_read_bank == 2'd2) ? pixels_b_rd : 16'd0;

    wire core_rst_n = rst_n && !clear && state != RESET_CORE;
    wire core_meas_ready, core_ready, core_busy, core_done;
    wire core_range_error, core_protocol_error;
    wire [5:0] core_iter;
    wire core_read_valid;
    wire signed [15:0] core_read_data;
    wire core_load_we = (state == FEED_INPUT) && core_meas_ready;
    wire core_start = (state == START_CORE);
    wire core_read_en = (state == FETCH_PIXEL);

    tv_fista_top_stage7e #(.OUTER_ITERS(OUTER_ITERS),.TV_INNER_STEPS(TV_INNER_STEPS)) u_compute (
        .clk(clk), .rst_n(core_rst_n),
        .meas_load_we(core_load_we), .meas_load_addr(input_index[11:0]),
        .meas_load_data(input_data_registered), .meas_load_ready(core_meas_ready),
        .start(core_start), .ready(core_ready), .busy(core_busy), .done(core_done),
        .range_error(core_range_error), .protocol_error(core_protocol_error),
        .outer_iter(core_iter),
        .result_read_en(core_read_en),.result_read_addr(pixel_index[13:0]),
        .result_read_valid(core_read_valid),.result_read_data(core_read_data)
    );
    assign ready = state == IDLE;
    assign running = (state != IDLE) && (state != FINISHED) && (state != ERROR);
    assign done = state == FINISHED;
    assign failed = state == ERROR;
    assign iteration = core_iter;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            reset_count <= 0;
            input_index <= 0;
            pixel_index <= 0;
            channel <= 0;
            finished_mask <= 0;
            total_cycles <= 0;
            cycles_r <= 0; cycles_g <= 0; cycles_b <= 0;
            core_busy_cycles <= 0;
            watchdog <= 0;
            error_reason <= 0;
        end else if (clear) begin
            state <= IDLE;
            reset_count <= 0;
            input_index <= 0;
            pixel_index <= 0;
            channel <= 0;
            finished_mask <= 0;
            total_cycles <= 0;
            cycles_r <= 0; cycles_g <= 0; cycles_b <= 0;
            core_busy_cycles <= 0;
            watchdog <= 0;
            error_reason <= 0;
        end else begin
            if (core_busy && state == RUN_CORE) begin
                core_busy_cycles <= core_busy_cycles + 1'b1;
                total_cycles <= total_cycles + 1'b1;
            end
            case (state)
              IDLE: if (start) begin
                channel <= 0;
                finished_mask <= 0;
                input_index <= 0;
                pixel_index <= 0;
                reset_count <= 4'd8;
                core_busy_cycles <= 0;
                total_cycles <= 0;
                cycles_r <= 0; cycles_g <= 0; cycles_b <= 0;
                error_reason <= 0;
                state <= RESET_CORE;
              end
              RESET_CORE: begin
                if (reset_count == 4'd0) begin
                    input_index <= 0;
                    watchdog <= 0;
                    state <= FETCH_INPUT;
                end else reset_count <= reset_count - 1'b1;
              end
              FETCH_INPUT: state <= FEED_INPUT;
              FEED_INPUT: begin
                if (core_meas_ready) begin
                    watchdog <= 0;
                    if (input_index == 13'd4095) state <= WAIT_READY;
                    else begin input_index <= input_index + 1'b1; state <= FETCH_INPUT; end
                end else begin
                    watchdog <= watchdog + 1'b1;
                    if (watchdog == 16'd65535) begin
                        error_reason <= 2'd3; state <= ERROR;
                    end
                end
              end
              WAIT_READY: begin
                if (core_range_error || core_protocol_error) begin
                    error_reason <= core_range_error ? 2'd1 : 2'd2;
                    state <= ERROR;
                end else if (core_ready) state <= START_CORE;
              end
              START_CORE: begin
                core_busy_cycles <= 0;
                state <= RUN_CORE;
              end
              RUN_CORE: begin
                if (core_range_error || core_protocol_error) begin
                    error_reason <= core_range_error ? 2'd1 : 2'd2;
                    state <= ERROR;
                end else if (core_done) begin
                    // core_busy is expected low on the first observed done edge.
                    case (channel)
                        2'd0: cycles_r <= core_busy_cycles;
                        2'd1: cycles_g <= core_busy_cycles;
                        2'd2: cycles_b <= core_busy_cycles;
                        default: ;
                    endcase
                    pixel_index <= 0;
                    state <= FETCH_PIXEL;
                end
              end
              FETCH_PIXEL: state <= SAVE_PIXEL;
              SAVE_PIXEL: if (core_read_valid) begin
                if (pixel_index == 15'd16383) state <= SWITCH_CHANNEL;
                else begin
                    pixel_index <= pixel_index + 1'b1;
                    state <= FETCH_PIXEL;
                end
              end
              SWITCH_CHANNEL: begin
                finished_mask[channel] <= 1'b1;
                if (channel == 2'd2) state <= FINISHED;
                else begin
                    channel <= channel + 1'b1;
                    reset_count <= 4'd8;
                    state <= RESET_CORE;
                end
              end
              FINISHED: ;
              ERROR: ;
              default: begin error_reason <= 2'd3; state <= ERROR; end
            endcase
        end
    end
endmodule
