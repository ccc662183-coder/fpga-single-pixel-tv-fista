`timescale 1ns/1ps
`ifndef LG
`define LG 4
`endif
`ifndef PROFILE
`define PROFILE 3
`endif
module tb_engine;
    localparam LG=`LG,L=1<<LG,A=14-LG,N=16384,MODE=`PROFILE;
    localparam integer K=40,T=35;
    localparam integer EXPECTED=4570395;
    reg clk=0,rst_n=0,clear=0,input_write=0,start=0,host_read_en=0;
    reg [13:0] input_addr;
    reg [31:0] input_data;
    reg [1:0] profile=MODE;
    reg [15:0] host_read_addr;
    wire ready,running,done,failed,host_read_valid;
    wire [15:0] host_read_data;
    wire [1:0] channel,error_reason;
    wire [2:0] finished_mask;
    wire [5:0] iteration;
    wire [31:0] total_cycles,cycles_r,cycles_g,cycles_b;
    s8_engine #(.LG(LG)) dut(.*);
    always #4 clk=~clk;
    reg [31:0] y[0:12287];
    reg [15:0] golden[0:49151];
    integer i,h,wall=0,retired=0,nf=0,nx=0,j,fw=0,tv=0;
    integer ff,fx,fz;
    integer o_count=0,dual_groups=0,round_groups=0,tv_starts=0,final_groups=0;
    integer dual_last=0;
    reg [15:0] e,ez;
    string name;
    task automatic match(input integer fd,input [15:0] got,input integer index,input integer part);
        integer rc;
        reg [15:0] refval;
        begin
            rc=$fscanf(fd,"%h",refval);
            if(rc!=1||got!==refval || (^got)===1'bx)
                $fatal(1,"component %0d mismatch ch=%d k=%d pixel=%d got=%d expected=%d",part,channel,iteration,index%N,$signed(got),$signed(refval));
        end
    endtask
    always @(posedge clk) if(rst_n && !clear) begin
        if(running)wall=wall+1;
        if(dut.dc.fw_active)fw=fw+1;
        if(dut.tv_busy)tv=tv+1;
        if(dut.launch_tv)begin
            if(dut.inner_n!==35 || dut.outer_n!==40 || !dut.boxed || dut.warm ||
               dut.lambda!==((iteration<10)?8:5) || dut.reciprocal!==((iteration<10)?8388608:13421773))
                $fatal(1,"wrong active quality configuration");
            if(round_groups!=0)$fatal(1,"overlap of successive TV problems");
            tv_starts=tv_starts+1;
        end
        if(dut.tv.p_we)begin
            if(dut.tv.proj_valid!=={L{1'b1}})$fatal(1,"invalid projection lanes");
            dual_groups=dual_groups+1;
            round_groups=round_groups+1;
            if(&dut.tv.p_wa)dual_last=dual_last+1;
        end
        if(dut.write_pixel)final_groups=final_groups+1;
        if(dut.write_f)begin
            if(dut.dc_addr!==(nf%N)/L)$fatal(1,"f address");
            for(j=0;j<L;j=j+1)begin
`ifdef TRACE
                match(ff,dut.dc_data[j*16+:16],nf,0);
`endif
                nf=nf+1;
            end
        end
        if(dut.update_valid && !dut.seed)begin
            if(dut.update_addr!==(nx%N)/L)$fatal(1,"x address");
            for(j=0;j<L;j=j+1)begin
`ifdef TRACE
                match(fx,dut.x_next[j*16+:16],nx,1);
                match(fz,dut.z_next[j*16+:16],nx,2);
                if(iteration==K-1 && dut.x_next[j*16+:16]!==dut.z_next[j*16+:16])$fatal(1,"final z");
`endif
                nx=nx+1;
            end
            if(&dut.update_addr)begin
                if(round_groups!=35*N/L)$fatal(1,"TV sweeps at %d:%d groups=%d",channel,iteration,round_groups);
                round_groups=0;
                o_count=o_count+1;
                $display("OUTER channel=%0d k=%0d ticks=%0d",channel,iteration+1,total_cycles+1);
            end
        end
        if(host_read_valid)begin
            if(host_read_data!==golden[retired] || (^host_read_data)===1'bx)
                $fatal(1,"final mismatch at %d expected %d got %d",retired,golden[retired],host_read_data);
            retired=retired+1;
        end
    end
    initial begin
        if(MODE!=3 || LG!=4)$fatal(1,"S8V6 release settings");
        name="quality";
        $readmemh("packed_rgb128_meas_12288.mem",y);
        $readmemh("quality.mem",golden);
        if((^golden[0])===1'bx || (^golden[49151])===1'bx)$fatal(1,"bad output vector");
`ifdef TRACE
        ff=$fopen("quality_f.mem","r");fx=$fopen("quality_x.mem","r");fz=$fopen("quality_z.mem","r");
        if(!ff||!fx||!fz)$fatal(1,"missing trace files");
`endif
        repeat(6)@(negedge clk);rst_n=1;@(negedge clk);
        if(!ready)$fatal(1,"not ready");
        start=1;@(negedge clk);start=0;
        if(!failed || error_reason!=2)$fatal(1,"early start");
        clear=1;@(negedge clk);clear=0;@(negedge clk);
        for(h=0;h<2;h=h+1)begin
            for(i=0;i<12288;i=i+1)begin
                input_addr=i;input_write=1;input_data=(h==0 && i==255) ? 32'h7fffffff:y[i];
                @(negedge clk);
            end
            input_write=0;start=1;@(negedge clk);start=0;
            if(h==0)begin
                if(!failed || error_reason!=1)$fatal(1,"range error");
                clear=1;@(negedge clk);clear=0;@(negedge clk);
            end
        end
        if(!running)$fatal(1,"not running");
        // External profile changes during execution cannot influence this frame.
        profile=~profile;
        while(!done && !failed && wall<30000000) @(negedge clk);
        if(done!==1 || failed!==0 || finished_mask!==7 || iteration!==K-1)
            $fatal(1,"state error tick=%d ch=%d k=%d reason=%d",wall,channel,iteration,error_reason);
        if(cycles_r!==cycles_g || cycles_r!==cycles_b || total_cycles!==3*cycles_r || total_cycles!==wall)
            $fatal(1,"counter mismatch");
        if(nx!=3*N*K || nf!=nx || o_count!=3*K)$fatal(1,"iteration count");
        if(fw!==3*(1+2*(K+1))*(N/L) || tv!==3*K*((T+1)*(N/L)+8))$fatal(1,"functional unit counts");
        if(dual_groups*L!=68812800 || dual_last!=4200 || tv_starts!=120 ||
           final_groups*L!=49152 || wall!=EXPECTED || cycles_r!=EXPECTED/3)$fatal(1,"work audit");
        $display("WORK fwht=%0d tv_starts=%0d inner_sweeps=%0d projected_pairs=%0d output_samples=%0d",
                 fw/(N/L),tv_starts,dual_last,dual_groups*L,final_groups*L);
        for(i=0;i<49152;i=i+1)begin
            host_read_en=1;host_read_addr=i;@(negedge clk);
            if(i%37==11)begin host_read_en=0;@(negedge clk);end
        end
        host_read_en=0; repeat(6)@(negedge clk);
        if(retired!=49152)$fatal(1,"retire count");
        $display("PROFILE mode=%s lanes=%0d K=%0d T=%0d plane=%0d total=%0d wall=%0d fwht_groups=%0d tv_busy=%0d",name,L,K,T,cycles_r,total_cycles,wall,fw,tv);
        clear=1;@(negedge clk);clear=0;@(negedge clk);
        if(ready!==1 || finished_mask!==0 || total_cycles!==0)$fatal(1,"clear failed");
`ifdef TRACE
        $display("PASS engine %s 49152/49152 RGB trace f/x/z=%0d each, protocol/range/clear",name,nx);
`else
        $display("PASS engine %s 49152/49152 RGB protocol/range/clear",name);
`endif
        $finish;
    end
endmodule
