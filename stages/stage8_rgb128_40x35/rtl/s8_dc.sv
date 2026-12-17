`timescale 1ns/1ps
// A single feedback FWHT handles all three kinds. Only the initialization
// requires a memory scan. Each contiguous z is forwarded directly from the
// momentum path, while a copy is retained for subtraction. Sampled forward
// coefficients minus y re-enter the transform as a contiguous stream. There
// is no full-frame transform scratchpad. The transform latency exceeds a
// full group train by >30 cycles, leaving time to change kind in the FSM.
module s8_dc #(parameter LG=4,localparam integer L=1<<LG,A=14-LG)(
    input wire clk,rst,
    output wire y_scan,output wire [A-1:0] y_addr,input wire y_valid,input wire [21*L-1:0] y,
    input wire z_valid,input wire [A-1:0] z_addr,input wire [16*L-1:0] z_data,
    input wire start,input wire [1:0] kind, // 0=init,1=forward,2=adjoint
    output wire busy,output wire complete,output wire bad,
    output wire valid,output wire [A-1:0] addr,output wire [16*L-1:0] values
);
    reg scan;
    wire y_read=y_valid && kind==0;
    reg [A-1:0] count,raw_addr;
    wire [16*L-1:0] z;
    wire [32*L-1:0] raw;
    reg [24*L-1:0] fw_in;
    reg fw_active;
    wire raw_valid,fw_bad;
    reg [4:0] v;
    reg [1:0] frames;
    wire residual_valid=v[4] && kind==1;
    wire [L-1:0] ov;
    assign y_scan=scan||(raw_valid&&kind==1);
    assign y_addr=scan?count:raw_addr;
    s8_sdp #(.W(16*L),.A(A)) z_grid(clk,z_valid,z_addr,z_data,raw_valid&&kind==2,raw_addr,z);
    s8_delay #(.W(A),.D(5)) d_addr(clk,raw_addr,addr);
    s8_stream #(.LG(LG)) hadamard(clk,rst,fw_active,fw_in,raw_valid,raw,fw_bad);
    assign busy=scan || y_read || fw_active || (|frames) || (|v);
    assign valid=v[4] && kind!=1;
    assign complete=v[4] && (&addr);
    assign bad=fw_bad || (v[4] && (|ov));
    reg prev_fw;
    always @(posedge clk)begin
        if(rst)begin
            scan<=0;count<=0;fw_active<=0;v<=0;raw_addr<=0;
            frames<=0;prev_fw<=0;
        end else begin
            if(start && kind==0)begin scan<=1;count<=0;end
            if(scan)begin
                count<=count+1'b1;
                if(&count)scan<=0;
            end
            fw_active<=y_read || z_valid || residual_valid;
            v<={v[3:0],raw_valid};
            if(raw_valid)raw_addr<=raw_addr+1'b1;
            prev_fw<=fw_active;
            case({fw_active&&!prev_fw,complete})
                2'b10:frames<=frames+1'b1;
                2'b01:frames<=frames-1'b1;
                default: ;
            endcase
        end
    end
    genvar i;
    generate for(i=0;i<L;i=i+1)begin : lane
        reg signed [24:0] norm0,norm1,norm2,coeff;
        reg signed [19:0] meas;
        reg sampled;
        reg signed [15:0] z1,z2,prior;
        reg signed [25:0] projected,residual;
        wire signed [19:0] packed_value=y[21*i+:20];
        wire signed [15:0] next_z=z_data[16*i+:16];
        always @(posedge clk)begin
            if(raw_valid)norm0<=raw[i*32+7+:25];
            if(v[0])begin norm1<=norm0;z1<=z[16*i+:16];end
            if(v[1])begin norm2<=norm1;z2<=z1;end
            if(v[2])begin
                coeff<=norm2;
                meas<=packed_value;
                sampled<=y[21*i+20];
                prior<=(kind==2)?z2:16'd0;
            end
            if(v[3])begin
                residual<=sampled ? $signed({coeff[24],coeff})-$signed({{6{meas[19]}},meas}) : 26'sd0;
                projected<=(kind==0) ? $signed({coeff[24],coeff}) :
                             $signed({{10{prior[15]}},prior})-$signed({coeff[24],coeff});
            end
            if(y_read)fw_in[i*24+:24]<={{4{packed_value[19]}},packed_value};
            else if(z_valid)fw_in[i*24+:24]<={{8{next_z[15]}},next_z};
            else if(residual_valid)fw_in[i*24+:24]<=residual[23:0];
        end
        assign values[i*16+:16]=projected[15:0];
        assign ov[i]=kind==1 ? residual[25:23]!={3{residual[23]}} :
                                projected[25:15]!={11{projected[15]}};
    end endgenerate
`ifndef SYNTHESIS
    always @(posedge clk) if(!rst)begin
        if((y_read && z_valid)||((y_read||z_valid)&&residual_valid))$fatal(1,"multiple FWHT sources");
        if(kind==1 && v[2]!=y_valid)$fatal(1,"measurement alignment");
        if(scan && raw_valid)$fatal(1,"two readers on measurement memory");
        if(raw_valid && frames==0)$fatal(1,"unmatched transform");
    end
`endif
endmodule
