`timescale 1ns/1ps
// Real bit-level 8N1 transactions, independent CRC and host sampling. Physical
// MMCM/BUFGCE under TOP. Otherwise ideal same-phase clocks isolate protocol.
`ifndef LG
`define LG 4
`endif
`ifndef MHZ
`define MHZ 140
`endif
`ifndef PROFILE
`define PROFILE 3
`endif
`ifndef BAUD_M
`define BAUD_M 1
`endif
module tb_uart;
    localparam integer MHZ=`MHZ,LG=`LG,MODE=`PROFILE,RATE=`BAUD_M;
    localparam integer K=40;
    localparam integer T=35;
    localparam integer N=16384>>LG;
    localparam integer LAT=N-1+LG+3*(14-LG);
    localparam integer PLANE=17+LAT+N+K*(2*LAT+T*N+27)+1+
                           (2*LAT+12);
    reg clk_50m=0, rst_n=0, uart_rx_i=1;
    always #10 clk_50m=~clk_50m;
    wire uart_tx_o;
`ifdef TOP
    rgb128_top #(.LG(LG),.MHZ(MHZ)) dut(.*);
    wire link_clk=dut.link_clk,core_clk=dut.core_clk,live=dut.active;
    wire running=dut.link.running,done=dut.link.done,failed=dut.link.failed;
    wire [31:0] ticks=dut.link.total;
    wire [1:0] ch_dbg=dut.link.channel;
    wire [5:0] iter_dbg=dut.link.iter;
`else
    reg clock=0;
    always #(500.0/MHZ)clock=~clock;
    wire live=rst_n,link_clk=clock;
    wire ce;
    reg ce_q=1,en=1;
    always @(posedge clock)ce_q<=ce||!rst_n;
    always @(negedge clock)en<=ce_q;
    wire core_clk=clock&&en;
    rgb128_link #(.LG(LG),.MHZ(MHZ)) link(.clk(link_clk),.core_clk(core_clk),.rst_n(live),
                  .uart_rx_i(uart_rx_i),.uart_tx_o(uart_tx_o),.request_clk(ce));
    wire running=link.running,done=link.done,failed=link.failed;
    wire [31:0] ticks=link.total;
    wire [1:0] ch_dbg=link.channel;
    wire [5:0] iter_dbg=link.iter;
`endif
    integer active_edges=0,wall=0;
    integer fu,fd,got_len,datum,seen_ack=0;
    integer wire_bytes_in=0,wire_bytes_out=0;
    reg [7:0] coded[0:255];
    always @(posedge core_clk) if(live)active_edges=active_edges+1;
    always @(posedge link_clk) if(live&&running)wall=wall+1;
    always @(posedge failed) if(live)$fatal(1,"engine failed ch=%d iter=%d",ch_dbg,iter_dbg);
    always @(posedge done) if(live)#1 $display("WIRE_DONE ticks=%d wall=%d time=%t",ticks,wall,$time);
    reg [7:0] p[0:255],out[0:255],rxbuf[0:149999];
    reg [31:0] measurements[0:12287];
    reg [15:0] golden[0:49151];
    reg [7:0] serial_byte;
    reg [15:0] seq=16'hffc0,crc,crc_rx;
    real bitns=1000.0,period;
    integer used=0,put=0,bit_idx,packets=0,txbytes=0,checked=0;
    integer i,j,k,ch,chunk,offset,word_id,nwords,ln,want_seq,base,edge_count,pack;
    reg [39:0] wordpair;
    reg [23:0] combined;
    reg [31:0] native;
    time begin_load,begin_run,begin_read,end_read;
    function automatic [15:0] step(input [15:0] c,input [7:0] x);
        integer b;
        reg [15:0] tmp;
        begin
            tmp=c;
            for(b=7;b>=0;b=b-1)
                tmp={tmp[14:0],1'b0}^((tmp[15]^x[b])?16'h1021:16'h0);
            step=tmp;
        end
    endfunction
    function automatic [31:0] le(input integer b);
        le={out[b+3],out[b+2],out[b+1],out[b]};
    endfunction
    always @(negedge uart_tx_o)if(live)begin
        period=bitns;
        #(period/2);
        if(uart_tx_o!==0)$fatal(1,"bad START");
        for(bit_idx=0;bit_idx<8;bit_idx=bit_idx+1)begin
            #(period);serial_byte[bit_idx]=uart_tx_o;
        end
        #(period);
        if(uart_tx_o!==1 || (^serial_byte)===1'bx)$fatal(1,"bad STOP/unknown byte");
        if(put>=150000)$fatal(1,"RX testbench capacity");
        rxbuf[put]=serial_byte;put=put+1;
    end
    task automatic send_byte(input [7:0] val);
        integer b;
        begin
            uart_rx_i=0;#(bitns);
            for(b=0;b<8;b=b+1)begin uart_rx_i=val[b];#(bitns);end
            uart_rx_i=1;#(bitns);txbytes=txbytes+1;
        end
    endtask
    task automatic body_byte(input [7:0] val);
        begin send_byte(val);crc=step(crc,val);end
    endtask
    task automatic send(input [7:0] op,input integer len,input bit corrupt);
        integer a;
        begin
            crc=16'hffff;
            send_byte(8'ha5);send_byte(8'h5a);
            body_byte(1);body_byte(op);body_byte(seq[7:0]);body_byte(seq[15:8]);
            body_byte(len[7:0]);body_byte(len[15:8]);
            for(a=0;a<len;a=a+1)body_byte(p[a]);
            send_byte(crc[7:0]^corrupt);send_byte(crc[15:8]);
        end
    endtask
    task automatic receive(input [7:0] op,input integer len);
        integer off,a,retries;
        reg [15:0] c;
        begin
            retries=0;
            while(put<used+10+len && retries<4000)begin #(bitns);retries=retries+1;end
            if(put<used+10+len)$fatal(1,"timeout %h seq %h buffered %d/%d",op,seq,put-used,10+len);
            off=used;
            if({rxbuf[off],rxbuf[off+1],rxbuf[off+2],rxbuf[off+3]}!=={24'ha55a01,op} ||
               {rxbuf[off+5],rxbuf[off+4]}!==seq || {rxbuf[off+7],rxbuf[off+6]}!==len[15:0])
                $fatal(1,"header expected %h seq %h len %d got %h %h %h",op,seq,len,rxbuf[off+3],{rxbuf[off+5],rxbuf[off+4]},{rxbuf[off+7],rxbuf[off+6]});
            c=16'hffff;
            for(a=2;a<8+len;a=a+1)c=step(c,rxbuf[off+a]);
            if(c!=={rxbuf[off+9+len],rxbuf[off+8+len]})$fatal(1,"CRC at %d",off);
            for(a=0;a<len;a=a+1)out[a]=rxbuf[off+8+a];
            used=used+10+len;seq=seq+1'b1;packets=packets+1;
            #(bitns);
        end
    endtask
    task automatic query(input [7:0] cmd,input integer length,input [7:0] reply,input integer bytes);
        begin send(cmd,length,0);receive(reply,bytes);end
    endtask
    task automatic check_native;
        begin
            query(8'h5c,0,8'h5d,40);
            if(le(0)!==32'h36563853 || out[4]!==3 || out[5]!==(1<<LG)||le(8)!==MHZ*1000000)
                $fatal(1,"native caps %h %d %d",le(0),out[5],le(8));
        end
    endtask
    initial begin
        repeat(5) #1000000000;$fatal(1,"UART watchdog");
    end
    initial begin
        $readmemh("packed_rgb128_meas_12288.mem",measurements);
        if(MODE!=3 || LG!=4 || MHZ!=140)$fatal(1,"S8V6 configuration required");
        $readmemh("quality.mem",golden);
        #500;rst_n=1;wait(live===1);#4000;
        edge_count=active_edges;#8000;
        if(edge_count!=active_edges)$fatal(1,"idle gated clock active");
        query(8'h10,0,8'h11,4);
        if(le(0)!==1000000)$fatal(1,"default rate");
        query(8'h5a,0,8'h5b,10);
        if(le(0)!==32'h38424752||out[4]!==1||out[5]!==3||le(6)!==32'h40001000)$fatal(1,"legacy RGB8");
        check_native;
        if(le(12)!==1000000||le(32)!==0||out[6]!==1)$fatal(1,"reset");
        query(8'h52,0,8'h7f,2);
        if(out[1]!=3)$fatal(1,"early start");
        p[0]=4;query(8'h5e,1,8'h7f,2);
        p[0]=0;query(8'h5e,1,8'h7f,2);
        p[0]=1;query(8'h5e,1,8'h7f,2);
        p[0]=2;query(8'h5e,1,8'h7f,2);
        p[0]=0;p[1]=0;query(8'h56,2,8'h7f,2);
        send(8'h52,0,1);#20000;
        check_native;
        if(le(32)!==1||out[6]!==1)$fatal(1,"CRC rejection");
        for(i=0;i<256;i=i+1)p[i]=i^8'ha5;
        query(8'h20,256,8'h21,256);
        for(i=0;i<256;i=i+1)if(out[i]!==p[i])$fatal(1,"echo %d",i);
        $display("WIRE preflight legacy/caps/reset/CRC/echo/control PASS");
        if(RATE!=1)$fatal(1,"fixed 1 Mbps");
        p[0]=2;query(8'h64,1,8'h7f,2);
        check_native;
        if(le(12)!==1000000)$fatal(1,"baud changed");
        query(8'h58,0,8'h59,1);
        p[0]=MODE;query(8'h5e,1,8'h5f,1);
        if(out[0]!==MODE)$fatal(1,"mode");
        p[0]=0;p[1]=1;query(8'h60,252,8'h7f,2);
        if(out[0]!==8'h60||out[1]!==2)$fatal(1,"skipped packet");
        p[0]=0;p[1]=0;query(8'h50,6,8'h7f,2);
        query(8'h54,0,8'h55,22);
        if({out[3],out[2]}!==0)$fatal(1,"unexpected upload");
        $display("WIRE preflight at %d Mbps OK",RATE);
`ifdef SMOKE
        p[0]=0;p[1]=0;query(8'h60,252,8'h61,4);
        if(le(0)!==32'h00640000)$fatal(1,"packed count");
        query(8'h60,252,8'h7f,2);
        query(8'h50,254,8'h7f,2);
        query(8'h58,0,8'h59,1);check_native;
        if(out[4]!==3)$fatal(1,"CLEAR must retain the fixed quality setting");
        p[0]=0;p[1]=0;query(8'h50,254,8'h51,4);
        if(le(0)!==32'h003f0000)$fatal(1,"legacy count");
        rst_n=0;#2000;rst_n=1;wait(live===1);#4000;bitns=1000.0;check_native;
        if(le(12)!==1000000||le(32)!==0||out[6]!==1)$fatal(1,"reset after transfer");
        $display("PASS UART smoke %0d MHz %0d Mbps commands=%0d gate/CRC/negative/legacy",MHZ,RATE,packets);
        $finish;
`endif
        // A correct CRC with a bad final width must have no side effects.
        for(i=0;i<14;i=i+1)p[i]=0;
        p[13]=21;query(8'h66,14,8'h7f,2);
        query(8'h54,0,8'h55,22);
        if(le(2)!==0)$fatal(1,"partial update after bad width");
        begin_load=$time;
`ifdef LOSSLESS
        fu=$fopen("lossless_input.mem","r");
        fd=$fopen("lossless_output.mem","r");
        if(!fu||!fd)$fatal(1,"no compressed files");
        for(ch=0;ch<3;ch=ch+1)begin
            for(chunk=0;chunk<43;chunk=chunk+1)begin
                if($fscanf(fu,"%h",ln)!=1)$fatal(1,"payload length");
                for(i=0;i<ln;i=i+1)begin
                    if($fscanf(fu,"%h",datum)!=1)$fatal(1,"payload byte");
                    p[i]=datum;
                end
                wire_bytes_in=wire_bytes_in+ln+10;
                query(8'h66,ln,8'h67,4);
                word_id=chunk==42 ? 4096:(chunk+1)*96;
                if(out[0]!==ch||out[1]!==chunk||{out[3],out[2]}!==word_id)$fatal(1,"lossless load ACK");
            end
            $display("WIRE lossless load ch=%0d words=%d time=%t",ch,word_id,$time);
        end
`else
`ifdef LEGACY
        pack=0;
`else
        pack=1;
`endif
        for(ch=0;ch<3;ch=ch+1)begin
            word_id=0;
            for(chunk=0;chunk<(pack?41:66);chunk=chunk+1)begin
                p[0]=ch;p[1]=chunk;
                nwords=pack?(chunk==40?96:100):(chunk==65?1:63);
                ln=2;
                if(pack)begin
                    for(i=0;i<nwords;i=i+2)begin
                        base=ch*4096+word_id;
                        wordpair={measurements[base+1][19:0],measurements[base][19:0]};
                        for(j=0;j<5;j=j+1)begin p[ln]=wordpair[8*j+:8];ln=ln+1;end
                        word_id=word_id+2;
                    end
                end else begin
                    for(i=0;i<nwords;i=i+1)begin
                        for(j=0;j<4;j=j+1)begin p[ln]=measurements[ch*4096+word_id][8*j+:8];ln=ln+1;end
                        word_id=word_id+1;
                    end
                end
                query(pack?8'h60:8'h50,ln,pack?8'h61:8'h51,4);
                if(out[0]!==ch||out[1]!==chunk||{out[3],out[2]}!==word_id)$fatal(1,"load ACK");
            end
            $display("WIRE load ch=%0d words=%d time=%t",ch,word_id,$time);
        end
`endif
        query(8'h54,0,8'h55,22);
        if(out[0]!==17||{out[3],out[2]}!==12288)$fatal(1,"load");
        begin_run=$time;
        query(8'h52,0,8'h53,1);
        query(8'h58,0,8'h7f,2);
        check_native;
        if(out[6]!==18 || out[4]!==MODE)$fatal(1,"busy flags");
        wait(done===1);#1000;
        check_native;
        native=le(16);
        if(out[6]!==20 || out[7]!==0 || out[37]!==7 || out[38]!==K-1 || out[39]!==0 ||
           native!==3*PLANE||native!==wall||le(20)+le(24)+le(28)!==native||le(20)!==le(24)||le(24)!==le(28))
            $fatal(1,"native status %h %h wall=%d ticks=%d",out[6],out[39],wall,native);
        query(8'h54,0,8'h55,22);
        if(out[0]!==20 || out[4]!==7 || le(6)!==(native*50)/MHZ || le(10)+le(14)+le(18)!==le(6))
            $fatal(1,"legacy ticks %d expected %d",le(6),(native*50)/MHZ);
        p[0]=2;p[1]=128;query(8'h56,2,8'h7f,2);
        p[0]=0;p[1]=0;query(8'h56,2,8'h57,256);
        for(i=0;i<128;i=i+1)if({out[2*i+1],out[2*i]}!==golden[i])$fatal(1,"legacy read %d",i);
        begin_read=$time;
`ifdef LOSSLESS
        send(8'h68,0,0);
        for(ch=0;ch<3;ch=ch+1)begin
            for(chunk=0;chunk<128;chunk=chunk+1)begin
                if($fscanf(fd,"%h",got_len)!=1)$fatal(1,"coded row length");
                for(j=0;j<got_len;j=j+1)begin
                    if($fscanf(fd,"%h",datum)!=1)$fatal(1,"coded row byte");
                    coded[j]=datum;
                end
                receive(8'h69,got_len);
                wire_bytes_out=wire_bytes_out+got_len+10;
                for(j=0;j<got_len;j=j+1)
                    if(out[j]!==coded[j])$fatal(1,"coded wire mismatch at %d:%d byte %d",ch,chunk,j);
                checked=checked+128;
            end
            $display("WIRE lossless output ch=%d matched=%d time=%t",ch,checked,$time);
        end
        $display("PROFILE LOSSLESS upload=%d ACK=1806 read=%d read_command=10",wire_bytes_in,wire_bytes_out);
        pack=2;
`else
        if(pack)send(8'h62,2,0);
        for(ch=0;ch<3;ch=ch+1)begin
            for(chunk=0;chunk<128;chunk=chunk+1)begin
                if(pack)begin
                    receive(8'h63,194);
                    if(out[0]!==ch||out[1]!==chunk)$fatal(1,"read tag");
                    for(i=0;i<64;i=i+1)begin
                        combined={out[4+3*i],out[3+3*i],out[2+3*i]};
                        if(combined!=={golden[checked+1][11:0],golden[checked][11:0]})
                            $fatal(1,"packed read %d",checked);
                        checked=checked+2;
                    end
                end else begin
                    p[0]=ch;p[1]=chunk;query(8'h56,2,8'h57,256);
                    for(i=0;i<128;i=i+1)begin
                        if({out[2*i+1],out[2*i]}!==golden[checked])$fatal(1,"read %d",checked);
                        checked=checked+1;
                    end
                end
            end
            $display("WIRE output ch=%d matched=%d time=%t",ch,checked,$time);
        end
`endif
        end_read=$time;
        if(checked!=49152)$fatal(1,"count");
        if(pack!=0)begin
            p[0]=2;p[1]=127;query(8'h62,2,8'h63,194);
            if(out[0]!=2||out[1]!=127)$fatal(1,"resume");
        end
        query(8'h58,0,8'h59,1);check_native;
        if(out[4]!==3 || out[6]!==1 || le(16)!==0)$fatal(1,"end clear");
        $display("PROFILE UART load_ns=%0d read_ns=%0d ticks=%0d sim_session_ns=%0d active_clock_edges=%0d",begin_run-begin_load,end_read-begin_read,native,end_read-begin_load,active_edges);
        $display("PASS UART lanes=%0d mode=%0d MHz=%0d Mbps=%0d compact=%0d packets=%0d matched=49152",1<<LG,MODE,MHZ,RATE,pack,packets);
        $finish;
    end
endmodule
