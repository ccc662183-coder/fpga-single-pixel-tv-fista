`timescale 1ns/1ps
`ifndef LG
`define LG 4
`endif
module tb_tv;
    localparam LG=`LG,L=1<<LG,A=14-LG,N=16384;
    reg clk=0,rst=1,start=0;
    always #4 clk=~clk;
    reg [5:0] inner,lambda;
    reg [23:0] reciprocal;
    reg boxed,keep_dual,f_we=0;
    reg [A-1:0] f_wa;
    reg [16*L-1:0] f_wd;
    wire busy,bad,result_valid;
    wire [A-1:0] result_addr;
    wire [16*L-1:0] result_data;
    s8_tv #(.LG(LG)) dut(.*);
    reg [15:0] inputs[0:2*N-1],outputs[0:2*N-1];
    reg [25:0] duals[0:70*N-1];
    integer i,j,k,r,t,np=0,no=0;
    always @(posedge clk)if(!rst)begin
        if(dut.p_we)begin
            for(k=0;k<L;k=k+1)begin
                if({dut.py_new[k*13+:13],dut.px_new[k*13+:13]}!==duals[np])
                    $fatal(1,"dual mismatch at %d x=%d y=%d expected x=%d y=%d",np,
                        $signed(dut.px_new[k*13+:13]),$signed(dut.py_new[k*13+:13]),
                        $signed(duals[np][12:0]),$signed(duals[np][25:13]));
                np=np+1;
            end
        end
        if(result_valid)begin
            if(result_addr!==(no%N)/L)$fatal(1,"unexpected addr");
            for(k=0;k<L;k=k+1)begin
                if(result_data[16*k+:16]!==outputs[no])$fatal(1,"primal mismatch %d",no);
                no=no+1;
            end
        end
    end
    initial begin
        $readmemh("tv_inputs.mem",inputs);
        $readmemh("tv_prox.mem",outputs);
        $readmemh("tv_dual.mem",duals);
        repeat(8)@(negedge clk);rst=0;
        for(r=0;r<2;r=r+1)begin
            inner=35;
            boxed=1;keep_dual=0;
            lambda=(r==0)?8:5;
            reciprocal=((1<<26)+lambda-1)/lambda;
            for(i=0;i<N/L;i=i+1)begin
                f_we=1;f_wa=i;
                for(j=0;j<L;j=j+1)f_wd[16*j+:16]=inputs[r*N+i*L+j];
                @(negedge clk);
            end
            f_we=0; start=1;@(negedge clk); start=0;t=0;
            while(busy && t<60000)begin @(negedge clk);t=t+1;end
            if(bad!==0||t!=(inner+1)*N/L+8)$fatal(1,"tv status t=%d bad=%b",t,bad);
        end
        if(np!=70*N||no!=2*N)$fatal(1,"output count");
        $display("PASS tv LG=%0d dual_pairs=%0d primal_samples=%0d 35 sweeps each, lambda=8/5, zero dual, edge+boxed",LG,np,no);
        $finish;
    end
endmodule
