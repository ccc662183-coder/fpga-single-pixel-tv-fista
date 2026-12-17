`timescale 1ns/1ps
module tb_codec;
    reg clk=0,rst=1;
    always #4 clk=~clk;
    reg begin_up=0,begin_row=0,last;
    reg [8:0] len;
    reg [1:0] plane;
    reg [6:0] row;
    reg [7:0] mem[0:255],encoded[0:255];
    reg [31:0] meas[0:12287];
    reg [15:0] px[0:49151];
    wire [7:0] idx;
    wire done,bad,wr;
    wire [31:0] value;
    s8_unpack dec(clk,rst,begin_up,len,last,idx,mem[idx],done,bad,wr,value);
    wire re,we,finish;
    wire [15:0] addr;
    wire [7:0] pos,q;
    wire [8:0] length;
    reg [15:0] a1,a2,pixel;
    reg [2:0] pending;
    s8_rice enc(clk,rst,begin_row,plane,row,re,addr,pending[2],pixel,we,pos,q,finish,length);
    integer u,d,i,j,k,ch,rc,m,nin=0,nout=0,nbytes=0,max_ticks=0,ticks=0;
    reg illegal;
    always @(posedge clk)begin
        pending<={pending[1:0],re};a1<=addr;a2<=a1;pixel<=px[a2];
        if(wr)begin
            if(illegal || value!==meas[nin])$fatal(1,"input at %d got %h want %h",nin,value,meas[nin]);
            nin=nin+1;
        end
        if(we)begin
            if(pos!=nout || q!==encoded[pos])$fatal(1,"row %d:%d byte %d got %h expected %h",plane,row,pos,q,encoded[pos]);
            nout=nout+1;nbytes=nbytes+1;
        end
    end
    task automatic upload(input bit malformed);
        integer waitcnt;
        begin
            illegal=malformed;
            begin_up=1;@(negedge clk);begin_up=0;waitcnt=0;
            while(!done&&!bad&&waitcnt<2048)begin waitcnt=waitcnt+1;@(negedge clk);end
            if(done!==!malformed || bad!==malformed)$fatal(1,"decoder status");
            @(negedge clk);
        end
    endtask
    initial begin
        $readmemh("codec_y.mem",meas);$readmemh("codec_x.mem",px);
        u=$fopen("lossless_input.mem","r");d=$fopen("lossless_output.mem","r");
        if(!u || !d)$fatal(1,"codec files");
        repeat(6)@(negedge clk);rst=0;
        for(i=0;i<256;i=i+1)mem[i]=0;
        last=0;len=15;upload(1);len=13;upload(1);len=14;mem[13]=21;upload(1);
        mem[13]=20;len=34;mem[14]=8'h80;mem[15]=8'h00;upload(1);
        for(ch=0;ch<3;ch=ch+1)for(j=0;j<43;j=j+1)begin
            if($fscanf(u,"%h",len)!=1)$fatal(1,"decoder length");
            last=j==42;
            for(i=0;i<len;i=i+1)begin
                if($fscanf(u,"%h",m)!=1)$fatal(1,"decoder input");
                mem[i]=m;
            end
            upload(0);
        end
        if(nin!=12288)$fatal(1,"input count");
        for(ch=0;ch<3;ch=ch+1)for(j=0;j<128;j=j+1)begin
            plane=ch;row=j;
            if($fscanf(d,"%h",len)!=1)$fatal(1,"encoder length");
            for(i=0;i<len;i=i+1)begin
                if($fscanf(d,"%h",m)!=1)$fatal(1,"encoder data");
                encoded[i]=m;
            end
            nout=0;begin_row=1;@(negedge clk);begin_row=0;ticks=0;
            while(!finish&&ticks<5500)begin @(negedge clk);ticks=ticks+1;end
            if(ticks>max_ticks)max_ticks=ticks;
            if(!finish || length!==len || nout!=len)$fatal(1,"encoder length at %d %d %d",row,length,nout);
            @(negedge clk);
        end
        $display("PASS codec 12288 signed input + 4 atomic rejects, 384 rows / 49152 Q11 outputs, payload bytes=%d max row cycles=%d",nbytes,max_ticks);
        $finish;
    end
endmodule
