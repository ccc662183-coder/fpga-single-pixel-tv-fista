`timescale 1ns/1ps
module tb_project;
    reg clk=0,rst=1,vi=0;
    always #4 clk=~clk;
    reg signed [17:0] vx=0,vy=0;
    wire vo;
    wire signed [12:0] px,py;
    s8_project dut(clk,rst,vi,vx,vy,vo,px,py);
    integer i,j,k,t,seed=43219,issued=0,checked=0;
    integer edges[0:18];
    integer ex[0:63],ey[0:63],xs[0:63],ys[0:63],et[0:63];
    longint signed x,y,sum,n,ax,ay;
    always @(posedge clk) begin
        if(!rst) begin
            if(vi) begin
                x=$signed(vx);y=$signed(vy);sum=x*x+y*y;
                n=$rtoi($sqrt($itor((sum>>16))*65536.0+$itor(sum&65535)));
                if(n*n>sum || (n+1)*(n+1)<=sum) $fatal(1,"testbench sqrt");
                if(n<2048)n=2048;
                ax=(x<0?-x:x);ay=(y<0?-y:y);
                ax=(ax*2048+(n>>1))/n;ay=(ay*2048+(n>>1))/n;
                ex[issued%64]=(x<0?-ax:ax);ey[issued%64]=(y<0?-ay:ay);
                xs[issued%64]=x;ys[issued%64]=y;et[issued%64]=t;
                issued=issued+1;
            end
            if(vo)begin
                k=checked%64;
                if(t-et[k]!=36 || $signed(px)!==ex[k] || $signed(py)!==ey[k])
                  $fatal(1,"i=%0d in=(%0d,%0d) got=(%0d,%0d) expected=(%0d,%0d) delay=%0d",
                       checked,xs[k],ys[k],px,py,ex[k],ey[k],t-et[k]);
                checked=checked+1;
            end
            t=t+1;
        end
    end
    initial begin
        edges[0]=-131072;edges[1]=-131071;edges[2]=-65535;edges[3]=-32768;edges[4]=-2049;edges[5]=-2048;
        edges[6]=-2047;edges[7]=-1;edges[8]=0;edges[9]=1;edges[10]=1448;edges[11]=1449;
        edges[12]=2047;edges[13]=2048;edges[14]=2049;edges[15]=32767;edges[16]=65535;edges[17]=131070;edges[18]=131071;
        t=0;
        repeat(5)@(negedge clk); rst=0;
        for(i=0;i<19;i=i+1) for(j=0;j<19;j=j+1)begin
            vi=1;vx=edges[i];vy=edges[j];@(negedge clk);
        end
        for(i=-32768;i<32768;i=i+1) begin
            vi=1;vx=i;vy=$signed($random(seed))%4097;@(negedge clk);
        end
        for(i=0;i<100000;i=i+1)begin
            vi=(i%17!=0);vx=$random(seed);vy=$random(seed);@(negedge clk);
        end
        vi=0;repeat(45) @(negedge clk);
        if(issued!=checked || checked<150000)$fatal(1,"valid count mismatch");
        $display("PASS projection vectors=%0d signed 18-bit, latency=36, II=1, bubbles",checked);
        $finish;
    end
endmodule
