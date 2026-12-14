`timescale 1ns/1ps
// Stage-8 RGB128: versioned RGB autonomous controller, AX7020 50 MHz.
// New protocol commands 0x50..0x5B; old stage5b RTL is kept unchanged.
// PCM buffer channel-major; compute core remains single (NOT 3-way parallel).
module stage8_rgb128_autonomous_top #(
    parameter integer OUTER_ITERS = 40,
    parameter integer TV_INNER_STEPS = 35
)(
    input wire clk_50m,
    input wire rst_n,
    input wire uart_rx_i,
    output wire uart_tx_o
);
    reg [2:0] reset_sync = 3'b000;
    always @(posedge clk_50m or negedge rst_n) begin
        if (!rst_n) reset_sync <= 3'b000;
        else        reset_sync <= {reset_sync[1:0], 1'b1};
    end
    wire link_rst_n = reset_sync[2];
    // Independent compute reset is controlled by rgb_fista_scheduler.

    // Reuse proven Stage-5A PHY and framed packet modules.
    wire [7:0] rx_byte;
    wire rx_valid, rx_busy, rx_frame_error, rx_false_start;
    uart_rx #(.CLK_HZ(50_000_000),.MIN_CLKS_PER_BIT(16)) u_rx (
       .clk(clk_50m),.rst_n(link_rst_n),.rx_i(uart_rx_i),
       .baud_rate(27'd1000000),.rx_data(rx_byte),.rx_valid(rx_valid),
       .rx_frame_error(rx_frame_error),.rx_false_start(rx_false_start),.rx_busy(rx_busy)
    );

    wire [7:0] fifo_byte;
    wire fifo_valid, fifo_ready, fifo_in_ready;
    // 1024-entry receive FIFO is sufficient for the stop-and-wait UART protocol:
    // max 256-byte payload + 10-byte frame, with one outstanding packet.
    // Smaller FIFO reduces LUTRAM pressure on XC7Z020 without changing RGB scheduling.
    wire [10:0] fifo_level;
    wire fifo_full, fifo_empty;
    uart_fifo #(.ADDR_W(10)) u_fifo (
      .clk(clk_50m),.rst_n(link_rst_n),
      .in_data(rx_byte),.in_valid(rx_valid),.in_ready(fifo_in_ready),
      .out_data(fifo_byte),.out_valid(fifo_valid),.out_ready(fifo_ready),
      .level(fifo_level),.full(fifo_full),.empty(fifo_empty)
    );

    wire pkt_valid;
    wire pkt_ready;
    wire [7:0] pkt_type;
    wire [15:0] pkt_seq;
    wire [8:0] pkt_len;
    wire [7:0] pkt_payload_data;
    wire [31:0] crc_error_count, format_error_count, timeout_count, busy_drop_count;
    reg [7:0] pkt_payload_addr;
    assign fifo_ready = fifo_valid && !pkt_valid;
    uart_packet_rx #(.CLK_HZ(50_000_000),.TIMEOUT_CYCLES(5_000_000)) u_pkt_rx (
       .clk(clk_50m),.rst_n(link_rst_n),
       .byte_data(fifo_byte),.byte_valid(fifo_valid && !pkt_valid),
       .packet_valid(pkt_valid),.packet_ready(pkt_ready),
       .packet_type(pkt_type),.packet_seq(pkt_seq),.packet_len(pkt_len),
       .payload_addr(pkt_payload_addr),.payload_data(pkt_payload_data),
       .crc_error_count(crc_error_count),.format_error_count(format_error_count),
       .timeout_count(timeout_count),.busy_drop_count(busy_drop_count)
    );

    wire [7:0] tx_byte;
    wire tx_valid, tx_ready, tx_done, tx_busy;
    wire packet_tx_busy, packet_tx_done;
    wire [7:0] packet_tx_addr;
    wire [7:0] packet_tx_data;
    reg [7:0] response_type;
    reg [15:0] response_seq;
    reg [8:0] response_len;
    wire packet_tx_start;
    uart_packet_tx u_pkt_tx (
      .clk(clk_50m),.rst_n(link_rst_n),
      .packet_start(packet_tx_start),.packet_type(response_type),
      .packet_seq(response_seq),.packet_len(response_len),
      .payload_addr(packet_tx_addr),.payload_data(packet_tx_data),
      .tx_data(tx_byte),.tx_valid(tx_valid),.tx_ready(tx_ready),.tx_done(tx_done),
      .packet_busy(packet_tx_busy),.packet_done(packet_tx_done),.invalid_len()
    );
    uart_tx #(.CLK_HZ(50_000_000)) u_tx (
      .clk(clk_50m),.rst_n(link_rst_n),.baud_rate(27'd1000000),
      .tx_data(tx_byte),.tx_valid(tx_valid),.tx_ready(tx_ready),
      .tx_o(uart_tx_o),.tx_busy(tx_busy),.tx_done(tx_done)
    );

    wire rgb_ready,rgb_running,rgb_done,rgb_failed;
    wire [1:0] rgb_channel, rgb_error_reason;
    wire [2:0] rgb_finished_mask;
    wire [5:0] rgb_iter;
    wire [31:0] rgb_total_cycles,rgb_cycles_r,rgb_cycles_g,rgb_cycles_b;
    wire rgb_read_valid;
    wire [15:0] rgb_read_data;
    reg [13:0] uploaded_total;
    reg [12:0] uploaded_channel_words;
    reg [1:0] upload_channel;
    reg [6:0] upload_chunk;

    reg [3:0] fsm;
    localparam [3:0] S_IDLE=0,S_LOAD_CHECK=1,S_LOAD_BYTES=2,
       S_READ_CHECK=3,S_READ_REQ=4,S_READ_CAPTURE=5,S_ECHO=6,
       S_RELEASE=7,S_TX_START=8,S_TX_WAIT=9;
    reg [5:0] load_word_index;
    reg [5:0] load_words_target;
    reg [1:0] load_byte_index;
    reg [23:0] load_partial;
    reg [8:0] echo_byte_index;
    reg [1:0] read_channel;
    reg [6:0] read_chunk;
    reg [6:0] read_pixel_index;

    wire rgb_clear = (fsm==S_IDLE && pkt_valid && pkt_type==8'h58 && pkt_len==0 && !rgb_running);
    wire rgb_start = (fsm==S_IDLE && pkt_valid && pkt_type==8'h52 && pkt_len==0 &&
                      uploaded_total==14'd12288 && rgb_ready);
    wire rgb_input_write = (fsm==S_LOAD_BYTES && load_byte_index==2'd3);
    wire rgb_host_read = (fsm==S_READ_REQ);
    wire [15:0] rgb_host_addr = {read_channel,read_chunk,read_pixel_index};
    rgb128_fista_scheduler #(.OUTER_ITERS(OUTER_ITERS),.TV_INNER_STEPS(TV_INNER_STEPS)) u_rgb (
        .clk(clk_50m), .rst_n(link_rst_n), .clear(rgb_clear),
        .input_write(rgb_input_write), .input_addr(uploaded_total),
        .input_data({pkt_payload_data,load_partial}), .start(rgb_start),
        .ready(rgb_ready),.running(rgb_running),.done(rgb_done),.failed(rgb_failed),
        .channel(rgb_channel),.finished_mask(rgb_finished_mask),.iteration(rgb_iter),
        .total_cycles(rgb_total_cycles),.cycles_r(rgb_cycles_r),
        .cycles_g(rgb_cycles_g),.cycles_b(rgb_cycles_b),.error_reason(rgb_error_reason),
        .host_read_en(rgb_host_read),.host_read_addr(rgb_host_addr),
        .host_read_valid(rgb_read_valid),.host_read_data(rgb_read_data)
    );

    (* ram_style="distributed" *) reg [7:0] echo_buffer [0:255];
    (* ram_style="distributed" *) reg [15:0] pixel_buffer [0:127];
    always @(posedge clk_50m) begin
        if (link_rst_n && fsm==S_ECHO && echo_byte_index < pkt_len)
            echo_buffer[echo_byte_index[7:0]] <= pkt_payload_data;
        if (link_rst_n && fsm==S_READ_CAPTURE && rgb_read_valid)
            pixel_buffer[read_pixel_index] <= rgb_read_data;
    end

    reg [13:0] snap_total_loaded;
    reg [12:0] snap_channel_loaded;
    reg [1:0] snap_upload_channel;
    reg [6:0] snap_upload_chunk;
    reg [7:0] snap_flags;
    reg [1:0] snap_active_channel;
    reg [2:0] snap_finished_mask;
    reg [5:0] snap_iter;
    reg [31:0] snap_total_cycles,snap_r_cycles,snap_g_cycles,snap_b_cycles;
    reg [7:0] error_request,error_code;

    reg [7:0] response_byte;
    always @(*) begin
        response_byte=8'h00;
        case(response_type)
            8'h11: begin  // GET_STATUS, unchanged from Stage-5B
                case(packet_tx_addr)
                    8'd0: response_byte=8'h40;
                    8'd1: response_byte=8'h42;
                    8'd2: response_byte=8'h0F;
                    8'd3: response_byte=8'h00;
                    default: response_byte=8'h00;
                endcase
            end
            8'h21: response_byte=echo_buffer[packet_tx_addr];
            8'h5B: begin // RGB_CAPS ["RGB8",version=1,channels=3,M4096LE,N16384LE]
                case(packet_tx_addr)
                    8'd0: response_byte="R";
                    8'd1: response_byte="G";
                    8'd2: response_byte="B";
                    8'd3: response_byte="8";
                    8'd4: response_byte=8'd1;
                    8'd5: response_byte=8'd3;
                    8'd6: response_byte=8'h00;
                    8'd7: response_byte=8'h10;
                    8'd8: response_byte=8'h00;
                    8'd9: response_byte=8'h40;
                    default: response_byte=8'h00;
                endcase
            end
            8'h51: begin // LOAD_RGB_ACK [channel,chunk,channel_countLE16]
                case(packet_tx_addr)
                    8'd0: response_byte={6'b0,snap_upload_channel};
                    8'd1: response_byte={1'b0,snap_upload_chunk};
                    8'd2: response_byte=snap_channel_loaded[7:0];
                    8'd3: response_byte={3'b0,snap_channel_loaded[12:8]};
                    default: response_byte=8'h00;
                endcase
            end
            8'h53,8'h59: response_byte=8'h00; // RGB_START/RESET ACK
            8'h55: begin // 22B snapshot: flags,ch,loadedLE16,mask,iter,totalLE32,R/G/B LE32
                case(packet_tx_addr)
                    8'd0: response_byte=snap_flags;
                    8'd1: response_byte={6'd0,snap_active_channel};
                    8'd2: response_byte=snap_total_loaded[7:0];
                    8'd3: response_byte={2'd0,snap_total_loaded[13:8]};
                    8'd4: response_byte={5'd0,snap_finished_mask};
                    8'd5: response_byte={2'd0,snap_iter};
                    8'd6: response_byte=snap_total_cycles[7:0];
                    8'd7: response_byte=snap_total_cycles[15:8];
                    8'd8: response_byte=snap_total_cycles[23:16];
                    8'd9: response_byte=snap_total_cycles[31:24];
                    8'd10: response_byte=snap_r_cycles[7:0];
                    8'd11: response_byte=snap_r_cycles[15:8];
                    8'd12: response_byte=snap_r_cycles[23:16];
                    8'd13: response_byte=snap_r_cycles[31:24];
                    8'd14: response_byte=snap_g_cycles[7:0];
                    8'd15: response_byte=snap_g_cycles[15:8];
                    8'd16: response_byte=snap_g_cycles[23:16];
                    8'd17: response_byte=snap_g_cycles[31:24];
                    8'd18: response_byte=snap_b_cycles[7:0];
                    8'd19: response_byte=snap_b_cycles[15:8];
                    8'd20: response_byte=snap_b_cycles[23:16];
                    8'd21: response_byte=snap_b_cycles[31:24];
                    default: response_byte=8'h00;
                endcase
            end
            8'h57: response_byte=packet_tx_addr[0] ?
                        pixel_buffer[packet_tx_addr[7:1]][15:8]:
                        pixel_buffer[packet_tx_addr[7:1]][7:0];
            8'h7F: response_byte=(packet_tx_addr==0)?error_request:error_code;
            default: response_byte=8'h00;
        endcase
    end
    assign packet_tx_data=response_byte;
    assign packet_tx_start=(fsm==S_TX_START) && !packet_tx_busy;
    assign pkt_ready=(fsm==S_RELEASE);

    always @(*) begin
        pkt_payload_addr=8'd0;
        case (fsm)
            S_LOAD_CHECK,S_READ_CHECK: pkt_payload_addr=8'd1;
            S_LOAD_BYTES: pkt_payload_addr=8'd2 + {load_word_index,2'b0} + {6'd0,load_byte_index};
            S_ECHO: pkt_payload_addr=echo_byte_index[7:0];
            default: pkt_payload_addr=8'd0;
        endcase
    end

    always @(posedge clk_50m or negedge link_rst_n) begin
        if(!link_rst_n) begin
            fsm<=S_IDLE;
            uploaded_total<=0;
            uploaded_channel_words<=0;
            upload_channel<=0;
            upload_chunk<=0;
            response_type<=0;response_seq<=0;response_len<=0;
            load_word_index<=0;load_words_target<=0;load_byte_index<=0;load_partial<=0;
            echo_byte_index<=0;
            read_channel<=0;read_chunk<=0;read_pixel_index<=0;
            snap_total_loaded<=0;snap_channel_loaded<=0;
            snap_upload_channel<=0;snap_upload_chunk<=0;
            snap_flags<=0;snap_active_channel<=0;snap_finished_mask<=0;snap_iter<=0;
            snap_total_cycles<=0;snap_r_cycles<=0;snap_g_cycles<=0;snap_b_cycles<=0;
            error_request<=0;error_code<=0;
        end else begin
            case(fsm)
                S_IDLE: if(pkt_valid) begin
                    response_seq<=pkt_seq;
                    case(pkt_type)
                        8'h10: if(pkt_len==0) begin
                            response_type<=8'h11;response_len<=9'd4;fsm<=S_RELEASE;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd1;fsm<=S_RELEASE;
                        end
                        8'h20: begin
                            response_type<=8'h21;response_len<=pkt_len;echo_byte_index<=0;
                            fsm<=(pkt_len==0)?S_RELEASE:S_ECHO;
                        end
                        8'h5A: if(pkt_len==0) begin
                            response_type<=8'h5B;response_len<=9'd10;fsm<=S_RELEASE;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd1;fsm<=S_RELEASE;
                        end
                        8'h58: if(pkt_len==0 && !rgb_running) begin
                            uploaded_total<=0;
                            uploaded_channel_words<=0;
                            upload_channel<=0;
                            upload_chunk<=0;
                            response_type<=8'h59;response_len<=9'd1;fsm<=S_RELEASE;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd3;fsm<=S_RELEASE;
                        end
                        8'h50: if(upload_channel<2'd3 && !rgb_running && !rgb_done && !rgb_failed &&
                          rgb_ready && pkt_len==((upload_chunk==7'd65)?9'd6:9'd254) &&
                          pkt_payload_data=={6'd0,upload_channel}) begin
                            fsm<=S_LOAD_CHECK;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd2;fsm<=S_RELEASE;
                        end
                        8'h52: if(pkt_len==0 && uploaded_total==14'd12288 && rgb_ready) begin
                            response_type<=8'h53;response_len<=9'd1;fsm<=S_RELEASE;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd3;fsm<=S_RELEASE;
                        end
                        8'h54: if(pkt_len==0) begin
                            response_type<=8'h55;response_len<=9'd22;
                            snap_flags<={3'd0,(uploaded_total==14'd12288),rgb_failed,rgb_done,rgb_running,rgb_ready};
                            snap_active_channel<=rgb_channel;
                            snap_finished_mask<=rgb_finished_mask;
                            snap_total_loaded<=uploaded_total;
                            snap_iter<=rgb_iter;
                            snap_total_cycles<=rgb_total_cycles;
                            snap_r_cycles<=rgb_cycles_r;
                            snap_g_cycles<=rgb_cycles_g;
                            snap_b_cycles<=rgb_cycles_b;
                            fsm<=S_RELEASE;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd1;fsm<=S_RELEASE;
                        end
                        8'h56: if(pkt_len==9'd2 && rgb_done && !rgb_running && pkt_payload_data<8'd3) begin
                            read_channel<=pkt_payload_data[1:0];fsm<=S_READ_CHECK;
                        end else begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd3;fsm<=S_RELEASE;
                        end
                        default: begin
                            response_type<=8'h7F;response_len<=9'd2;
                            error_request<=pkt_type;error_code<=8'd1;fsm<=S_RELEASE;
                        end
                    endcase
                end
                S_LOAD_CHECK: if(pkt_payload_data=={1'b0,upload_chunk}) begin
                    load_word_index<=0;
                    load_byte_index<=0;
                    load_partial<=0;
                    load_words_target<=(upload_chunk==7'd65)?6'd1:6'd63;
                    fsm<=S_LOAD_BYTES;
                end else begin
                    response_type<=8'h7F;response_len<=9'd2;
                    error_request<=8'h50;error_code<=8'd2;fsm<=S_RELEASE;
                end
                S_LOAD_BYTES: begin
                    case(load_byte_index)
                        2'd0: begin load_partial[7:0]<=pkt_payload_data;load_byte_index<=2'd1;end
                        2'd1: begin load_partial[15:8]<=pkt_payload_data;load_byte_index<=2'd2;end
                        2'd2: begin load_partial[23:16]<=pkt_payload_data;load_byte_index<=2'd3;end
                        2'd3: begin
                            uploaded_total<=uploaded_total+1'b1;
                            uploaded_channel_words<=uploaded_channel_words+1'b1;
                            load_byte_index<=0;
                            if(load_word_index+1'b1==load_words_target) begin
                                response_type<=8'h51;response_len<=9'd4;
                                snap_upload_channel<=upload_channel;
                                snap_upload_chunk<=upload_chunk;
                                snap_channel_loaded<=uploaded_channel_words+1'b1;
                                if(upload_chunk==7'd65) begin
                                    upload_channel<=upload_channel+1'b1;
                                    upload_chunk<=0;
                                    uploaded_channel_words<=0;
                                end else upload_chunk<=upload_chunk+1'b1;
                                fsm<=S_RELEASE;
                            end else load_word_index<=load_word_index+1'b1;
                        end
                    endcase
                end
                S_READ_CHECK: if(pkt_payload_data<8'd128) begin
                    read_chunk<=pkt_payload_data[6:0];
                    read_pixel_index<=0;
                    response_type<=8'h57;response_len<=9'd256;
                    fsm<=S_READ_REQ;
                end else begin
                    response_type<=8'h7F;response_len<=9'd2;
                    error_request<=8'h56;error_code<=8'd5;fsm<=S_RELEASE;
                end
                S_READ_REQ: fsm<=S_READ_CAPTURE;
                S_READ_CAPTURE: if(rgb_read_valid) begin
                    if(read_pixel_index==7'd127) fsm<=S_RELEASE;
                    else begin read_pixel_index<=read_pixel_index+1'b1;fsm<=S_READ_REQ;end
                end
                S_ECHO: begin
                    if(echo_byte_index+1'b1>=pkt_len) fsm<=S_RELEASE;
                    echo_byte_index<=echo_byte_index+1'b1;
                end
                S_RELEASE: fsm<=S_TX_START;
                S_TX_START: if(!packet_tx_busy) fsm<=S_TX_WAIT;
                S_TX_WAIT: if(packet_tx_done) fsm<=S_IDLE;
                default: fsm<=S_IDLE;
            endcase
        end
    end
endmodule
