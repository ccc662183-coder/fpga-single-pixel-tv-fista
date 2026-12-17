`timescale 1ns/1ps
`ifndef LG
`define LG 4
`endif
module tb_stream;
    localparam LG=`LG,L=1<<LG,A=14-LG,N=16384,M=N/L,LAT=M-1+LG+3*A;
    reg clk=0,rst=1,iv=0;
    always #4 clk=~clk;
    reg [24*L-1:0] x;
    wire ov,overflow;
    wire [32*L-1:0] y;
    s8_stream #(.LG(LG)) dut(.*);
    integer a[0:N-1],expected[0:9*N-1],timestamp[0:9*M-1];
    integer i,j,len,u,b,t,q,r,v,seed=534,checked=0,requested=0,errors=0;
    integer cycle=0;
    always @(posedge clk)begin
        if(!rst)begin
            if(iv)begin timestamp[requested]=cycle; requested=requested+1;end
            if(overflow===1)begin
                if(requested<8*M)$fatal(1,"false overflow");
                errors=errors+1;
            end
            if(ov)begin
                if(checked>=requested*L || cycle-timestamp[checked/L]!=LAT)
                    $fatal(1,"stream latency got=%d expected=%d",cycle-timestamp[checked/L],LAT);
                for(q=0;q<L;q=q+1)begin
                    if(y[q*32+:32]!==expected[checked])
                        $fatal(1,"stream mismatch frame=%d at %d got %d expected %d",checked/N,checked%N,$signed(y[q*32+:32]),expected[checked]);
                    checked=checked+1;
                end
            end
        end
        cycle=cycle+1;
    end
    initial begin
        repeat(6)@(negedge clk);rst=0;
        // Abort a partial frame. No stale valid or data may escape.
        iv=1;x=0;repeat(M/2)@(negedge clk);rst=1;iv=0;repeat(6)@(negedge clk);
        requested=0;rst=0;
        for(r=0;r<9;r=r+1)begin
            for(i=0;i<N;i=i+1)begin
                case(r)
                    0:a[i]=(i==13577)?-70370:0;
                    1:a[i]=i-8192;
                    2:a[i]=$signed($random(seed))%65536;
                    3:a[i]=$signed($random(seed))%262144;
                    4:a[i]=(i==0)?262144:0;
                    5:a[i]=(i&1)?-127921:127921;
                    6:a[i]=$signed($random(seed))%4300000;
                    7:a[i]=0;
                    8:a[i]=131072;
                endcase
            end
            for(i=0;i<M;i=i+1)begin
                iv=1;
                for(j=0;j<L;j=j+1)x[j*24+:24]=a[i*L+j];
                @(negedge clk);
            end
            iv=0;
            for(len=1;len<N;len=len*2)begin
                for(b=0;b<N;b=b+2*len)
                    for(u=b;u<b+len;u=u+1)begin
                        v=a[u]; a[u]=v+a[u+len];a[u+len]=v-a[u+len];
                    end
            end
            for(i=0;i<N;i=i+1)expected[r*N+i]=a[i];
            case(r)
                1:repeat(1)@(negedge clk);
                3:repeat(27)@(negedge clk);
                4:repeat(M+49)@(negedge clk);
                5:repeat(M/3)@(negedge clk);
                7:repeat(M+150)@(negedge clk);
            endcase
        end
        repeat(LAT+20)@(negedge clk);
        if(checked!=9*N || errors==0)$fatal(1,"checked=%d errors=%d",checked,errors);
        $display("PASS stream LG=%0d latency=%0d checked=%0d bubbles/back-to-back/abort/overflow",LG,LAT,checked);
        $finish;
    end
endmodule
