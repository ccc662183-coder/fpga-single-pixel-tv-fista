`timescale 1ns/1ps
// Full RGB integration in XSim with the real MMCM/BUFGCE. Test-only
// transactors replace JUST the slow UART byte pins at the PHY boundary.
// Actual FIFO, packet CRC, commands, unpacker, clock enables, DSP datapath,
// MMCM, RAM, native counters, row coder and packet TX remain instantiated.
// The separate tb_uart.sv covers bit-level 1 Mbps 8N1, including the PHY.
module tb_gated;
    reg clk_50m=0,rst_n=0,uart_rx_i=1;
    wire uart_tx_o;
    rgb128_top #(.LG(4),.MHZ(140),.BAUD(1000000),.GATE(1)) dut(.*);
    always #10 clk_50m=~clk_50m;
    wire clk=dut.link_clk,core=dut.core_clk,live=dut.active;
    wire busy=dut.link.running;
    wire [31:0] count=dut.link.total;
    integer edges=0,seen=0,wall=0,starts=0,requests=0,returned=0;
    integer pc=0,rr=0,fu,fd,i,b,ch,row,ln,val,nword,watch,back;
    reg [15:0] seq=16'hffc0;
    reg [7:0] p[0:255],answer[0:255],rx[0:65535],drive;
    reg [15:0] crc,have;
    always @(posedge core) if(live)begin
        edges=edges+1;
        if(dut.link.start)starts=starts+1;
        if(busy)seen=seen+1;
    end
    always @(posedge clk) if(live)begin
        if(busy)wall=wall+1;
        if(dut.link.failed!==0)$fatal(1,"failed flag time=%t",$time);
        if(dut.link.tx_valid && dut.link.tx_ready)begin
            if(pc>=65536 || (^dut.link.tx_byte)===1'bx)$fatal(1,"invalid TX byte");
            rx[pc]=dut.link.tx_byte;pc=pc+1;
        end
    end
    // Each accepted TX byte sees four cycles of backpressure and one DONE.
    initial begin
        force dut.link.tx_ready=1'b1;force dut.link.tx_done=1'b0;
        forever begin
            @(posedge clk);
            if(live && dut.link.tx_valid && dut.link.tx_ready)begin
                @(negedge clk);force dut.link.tx_ready=1'b0;
                repeat(3)@(negedge clk);
                force dut.link.tx_done=1'b1;
                @(negedge clk);force dut.link.tx_done=1'b0;force dut.link.tx_ready=1'b1;
            end
        end
    end
    function automatic [15:0] update(input [15:0] x,input [7:0] y);
        integer t;
        reg [15:0] r;
        begin
            r=x;
            for(t=7;t>=0;t=t-1)r={r[14:0],1'b0}^((r[15]^y[t])?16'h1021:16'h0000);
            update=r;
        end
    endfunction
    function automatic [31:0] le(input integer j);
        le={answer[j+3],answer[j+2],answer[j+1],answer[j]};
    endfunction
    task automatic emit(input [7:0] x);
        begin
            @(negedge clk);
            if(dut.link.in_ready!==1)$fatal(1,"RX backpressure");
            drive=x;
            force dut.link.rx_byte=drive;force dut.link.rx_valid=1'b1;
            @(negedge clk);force dut.link.rx_valid=1'b0;
            crc=update(crc,x);
        end
    endtask
    task automatic request(input [7:0] op,input integer n);
        integer t;
        reg [15:0] save;
        begin
            emit(8'ha5);emit(8'h5a);crc=16'hffff;emit(1);emit(op);
            emit(seq[7:0]);emit(seq[15:8]);emit(n[7:0]);emit(n[15:8]);
            for(t=0;t<n;t=t+1)emit(p[t]);
            save=crc;emit(save[7:0]);emit(save[15:8]);requests=requests+1;
        end
    endtask
    task automatic receive(input [7:0] op,input integer n);
        integer t,guard;
        begin
            guard=0;
            while(pc<rr+10+n && guard<16000)begin @(negedge clk);guard=guard+1;end
            if(pc<rr+10+n)$fatal(1,"timeout op=%h pc=%d rr=%d",op,pc,rr);
            if({rx[rr],rx[rr+1],rx[rr+2],rx[rr+3]}!=={24'ha55a01,op} ||
               {rx[rr+5],rx[rr+4]}!==seq || {rx[rr+7],rx[rr+6]}!==n[15:0])
                $fatal(1,"header op=%h seq=%h",op,seq);
            have=16'hffff;
            for(t=2;t<8+n;t=t+1)have=update(have,rx[rr+t]);
            if({rx[rr+9+n],rx[rr+8+n]}!==have)$fatal(1,"reply CRC");
            for(t=0;t<n;t=t+1)answer[t]=rx[rr+8+t];
            rr=rr+10+n;seq=seq+1'b1;returned=returned+1;
        end
    endtask
    task automatic exchange(input [7:0] op,input integer n,input integer m);
        begin
            request(op,n);receive(op+1'b1,m);
            repeat(24)@(negedge clk);
        end
    endtask
    task automatic stopped;
        begin
            repeat(24)@(negedge clk);back=edges;
            $display("IDLE_CHECK t=%t active=%b requests=%d replies=%d state=%d running=%b ce=%b pkt=%b ready=%b",$time,live,requests,returned,dut.link.state,busy,dut.ce,dut.link.pkt_valid,dut.link.ready);
            repeat(70)@(negedge clk);
            if(edges!=back || dut.ce!==0 || !live)$fatal(1,"not idle time=%t back=%0d edges=%0d live=%b ce=%b state=%d pkt=%b",$time,back,edges,live,dut.ce,dut.link.state,dut.link.pkt_valid);
        end
    endtask
    task automatic clear_and_select;
        begin
            exchange(8'h58,0,1);stopped;
            p[0]=3;exchange(8'h5e,1,1);if(answer[0]!==3)$fatal(1,"mode");
        end
    endtask
    initial begin #65000000;$fatal(1,"integration watchdog");end
    initial begin
        force dut.link.rx_valid=1'b0;
        #520;rst_n=1;wait(live===1);stopped;
        // Reset a nonempty input store through the real MMCM lock path.
        clear_and_select;
        p[0]=0;p[1]=0;for(i=2;i<254;i=i+1)p[i]=0;
        exchange(8'h50,254,4);if(le(0)!==32'h003f0000)$fatal(1,"partial load");
        stopped;
        rst_n=0;#2000;
        if(dut.lock!==0 || dut.release_pipe!==0)$fatal(1,"reset must drop lock");
        rst_n=1;
        // While MMCM is stopped, a synchronous active flop can still
        // carry the old value. First observe reset on the returning clock.
        wait(dut.lock===1);wait(live===0);wait(live===1);stopped;
        exchange(8'h54,0,22);if(answer[0]!==1||{answer[3],answer[2]}!==0)$fatal(1,"reset");
        clear_and_select;
        fu=$fopen("lossless_input.mem","r");fd=$fopen("lossless_output.mem","r");
        if(!fu||!fd)$fatal(1,"run tests/codec.py first");
        for(ch=0;ch<3;ch=ch+1)begin
            for(b=0;b<43;b=b+1)begin
                if($fscanf(fu,"%h",ln)!=1 || ln>254)$fatal(1,"load size");
                for(i=0;i<ln;i=i+1)begin
                    if($fscanf(fu,"%h",val)!=1)$fatal(1,"load data");
                    p[i]=val;
                end
                exchange(8'h66,ln,4);
                nword=(b==42)?4096:(b+1)*96;
                if(answer[0]!==ch || answer[1]!==b || {answer[3],answer[2]}!==nword[15:0])
                    $fatal(1,"load ack");
                if(dut.ce!==0)$fatal(1,"input idle gate");
            end
            $display("CLOCK loaded channel=%0d cycles=%0d",ch,edges);
        end
        stopped;
        exchange(8'h52,0,1);
        if(busy!==1 || starts!=1)$fatal(1,"no START");
        exchange(8'h5c,0,40);
        if(answer[6]!==18 || answer[4]!==3)$fatal(1,"busy status");
        for(ch=0;ch<3;ch=ch+1)begin
            wait(dut.link.completed[ch]===1);
            $display("CLOCK completed channel=%0d count=%0d wall=%0d edges=%0d",ch,count,wall,seen);
            if(count!==1523465*(ch+1))$fatal(1,"channel time");
        end
        stopped;
        exchange(8'h5c,0,40);
        if(le(0)!==32'h36563853 || answer[4]!==3 || answer[5]!==16 || answer[6]!==20 ||
           answer[7]!==0 || le(8)!==140000000 || le(12)!==1000000 || le(16)!==4570395 ||
           le(20)!==1523465 || le(24)!==1523465 || le(28)!==1523465 || le(32)!==0 ||
           answer[36]!==2 || answer[37]!==7 || answer[38]!==39 || answer[39]!==0)
            $fatal(1,"incorrect final native status");
        if(wall!=4570395 || seen!=wall || starts!=1)$fatal(1,"gated clock discontinuity");
        request(8'h68,0);
        for(ch=0;ch<3;ch=ch+1)begin
            for(row=0;row<128;row=row+1)begin
                if($fscanf(fd,"%h",ln)!=1 || ln>256)$fatal(1,"output size");
                receive(8'h69,ln);
                for(i=0;i<ln;i=i+1)begin
                    if($fscanf(fd,"%h",val)!=1 || answer[i]!==val[7:0])
                        $fatal(1,"CHW mismatch at %d:%d byte %d",ch,row,i);
                end
            end
            $display("CLOCK output channel=%0d rows=128",ch);
        end
        stopped;
        exchange(8'h58,0,1);stopped;
        if(dut.link.ready!==1||count!==0||pc!=rr||starts!=1||dut.link.faults!==0)
            $fatal(1,"post clear");
        $display("PASS gated TOP MMCM BUFGCE quality ticks=%0d wall=%0d starts=%0d matched=49152 packets=%0d byte interface, no PHY",seen,wall,starts,returned);
        $finish;
    end
endmodule
