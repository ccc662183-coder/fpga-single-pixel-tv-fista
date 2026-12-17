`timescale 1ns/1ps
// 128x128 RGB only. One host START executes R/G/B entirely in the PL.
// Full RGB wall counter includes input setup, every transform, TV, retirement,
// output storage and inter-plane transitions (no UART transaction time).
// Single fixed Stage8_RGB128 quality setting. 40 FISTA steps, each with
// 35 complete TV updates, restart the dual at zero and apply final DC.
// The existing profile field is retained as a compatibility check only.
module s8_engine #(parameter LG=4,localparam integer L=1<<LG,A=14-LG)(
    input wire clk,rst_n,clear,
    input wire input_write,input wire [13:0] input_addr,input wire [31:0] input_data,
    input wire start,input wire [1:0] profile,
    output wire ready,running,done,failed,
    output reg [1:0] channel,output reg [2:0] finished_mask,output reg [5:0] iteration,
    output reg [31:0] total_cycles,cycles_r,cycles_g,cycles_b,
    output reg [1:0] error_reason,
    input wire host_read_en,input wire [15:0] host_read_addr,
    output wire host_read_valid,output wire [15:0] host_read_data
);
    localparam [3:0] IDLE=0,PREPARE=1,LAUNCH=3,TRANSFORM=4,
        SEED=5,TV_UPDATE=7,RETIRE=8,FINISH=9,ERR=10;
    reg [3:0] state;
    reg [1:0] kind;
    reg post;
    reg [31:0] plane_cycles;
    wire reset=!rst_n || clear;
    assign ready=state==IDLE;
    assign done=state==FINISH;
    assign failed=state==ERR;
    assign running=!(ready || done || failed);
    reg [13:0] accepted;
    reg input_protocol_error;

    // All coefficient changes occur while the TV path is quiescent.
    localparam [5:0] outer_n=6'd40, inner_n=6'd35;
    reg [5:0] lambda;
    reg [23:0] reciprocal;
    (* rom_style="distributed" *) reg [15:0] beta_rom[0:39];
    initial $readmemh("fista_beta_q15.hex",beta_rom);
    (* keep="true" *) reg [14:0] beta;
    wire boxed=1'b1;
    wire warm=1'b0;
    // Captured well before TV starts, not on the FWHT write enable path.
    reg last_outer;
    always @(posedge clk) last_outer<=iteration==outer_n-1'b1;
    always @(posedge clk)begin
        beta<=beta_rom[iteration][14:0];
        lambda<=iteration<10 ? 6'd8:6'd5;
        reciprocal<=iteration<10 ? 24'd8388608:24'd13421773;
    end

    wire rejected,y_valid,y_scan;
    wire [A-1:0] y_addr;
    wire [21*L-1:0] y_data;
    wire input_ok=ready && input_addr==accepted && accepted<12288;
    s8_input #(.LG(LG)) input_unit(clk,reset,input_write&&input_ok,input_addr,input_data,
                               y_scan,y_addr,channel,rejected,y_valid,y_data);
    wire dc_busy,dc_complete,dc_bad,dc_valid;
    wire [A-1:0] dc_addr;
    wire [16*L-1:0] dc_data;
    wire update_valid,update_bad;
    wire [A-1:0] update_addr;
    wire [16*L-1:0] x_next,z_next;
    wire seed=(kind==0);
    wire write_z=update_valid;
    s8_dc #(.LG(LG)) dc(clk,reset,y_scan,y_addr,y_valid,y_data,write_z,update_addr,z_next,
                       state==LAUNCH,kind,dc_busy,dc_complete,dc_bad,dc_valid,dc_addr,dc_data);

    wire tv_busy,tv_bad,tv_valid;
    wire [A-1:0] tv_addr;
    wire [16*L-1:0] tv_data;
    wire write_f=dc_valid && kind==2 && !post;
    // The first TV sweep consumes f exactly one group behind the DC write.
    // This removes one whole scan without a read/write collision.
    wire launch_tv=write_f && dc_addr==0;
    s8_tv #(.LG(LG)) tv(clk,reset,launch_tv,inner_n,lambda,reciprocal,boxed,warm,
                       write_f,dc_addr,dc_data,tv_busy,tv_bad,tv_valid,tv_addr,tv_data);

    // The final unextrapolated iterate x_K goes to the post-DC pass.
    s8_iteration #(.LG(LG)) update_unit(clk,reset,beta,last_outer,seed,
        seed ? dc_valid:tv_valid,seed ? dc_addr:tv_addr,seed ? dc_data:tv_data,
        update_valid,update_addr,x_next,z_next,update_bad);

    wire write_pixel=post && dc_valid && kind==2;
    s8_output #(.LG(LG)) output_unit(clk,reset,write_pixel,channel,
                   dc_addr,dc_data,
                   host_read_en&&done&&host_read_addr<49152,host_read_addr,host_read_valid,host_read_data);
    // Retire is one cycle after the last data beat. This register cuts
    // the long path from every per-lane overflow detector to the FSM.
    reg data_error;
    always @(posedge clk)begin
        if(reset)data_error<=0;
        else data_error<=rejected || dc_bad || update_bad || tv_bad;
    end
    wire update_last=update_valid && (&update_addr);
    always @(posedge clk)begin
        if(reset)begin
            accepted<=0;input_protocol_error<=0;
        end else if(input_write)begin
            if(input_ok)accepted<=accepted+1'b1;
            else input_protocol_error<=1;
        end
    end
    always @(posedge clk)begin
        if(reset)begin
            state<=IDLE;channel<=0;finished_mask<=0;iteration<=0;post<=0;kind<=0;
            total_cycles<=0;cycles_r<=0;cycles_g<=0;cycles_b<=0;plane_cycles<=0;error_reason<=0;
        end else begin
            if(running)begin
                total_cycles<=total_cycles+1'b1;
                plane_cycles<=plane_cycles+1'b1;
            end
            case(state)
                IDLE: if(start)begin
                    if(accepted!=12288||input_protocol_error||profile!=3)begin error_reason<=2;state<=ERR;end
                    else if(rejected)begin error_reason<=1;state<=ERR;end
                    else state<=PREPARE;
                end
                PREPARE:begin post<=0;iteration<=0;kind<=0;state<=LAUNCH;end
                LAUNCH:state<=TRANSFORM;
                TRANSFORM:if(dc_complete)begin
                    case(kind)
                        0:state<=SEED;
                        1:begin kind<=2;state<=LAUNCH;end
                        default:state<=post ? RETIRE:TV_UPDATE;
                    endcase
                end
                SEED:if(update_last)begin kind<=1;state<=LAUNCH;end
                TV_UPDATE:if(update_last)begin
                    if(last_outer)post<=1;
                    else iteration<=iteration+1'b1;
                    kind<=1;state<=LAUNCH;
                end
                RETIRE:if(!data_error)begin
                    case(channel)
                        0:cycles_r<=plane_cycles+1'b1;
                        1:cycles_g<=plane_cycles+1'b1;
                        2:cycles_b<=plane_cycles+1'b1;
                        default: ;
                    endcase
                    plane_cycles<=0;finished_mask[channel]<=1;
                    if(channel==2) state<=FINISH;
                    else begin channel<=channel+1'b1;state<=PREPARE;end
                end
                FINISH: ;
                ERR: ;
                default:begin state<=ERR;error_reason<=3;end
            endcase
            if(running)begin
                if(data_error)begin state<=ERR;error_reason<=1;end
                else if(input_protocol_error || start)begin state<=ERR;error_reason<=2;end
                else if(plane_cycles>=32'd16000000)begin state<=ERR;error_reason<=3;end
            end
        end
    end
endmodule
