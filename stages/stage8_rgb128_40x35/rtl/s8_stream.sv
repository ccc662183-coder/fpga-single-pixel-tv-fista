`timescale 1ns/1ps
// Continuous natural-order 16384-point Sylvester transform, L signed
// samples per clock. All frames last N=16384/L clocks without bubbles.
// Separate frames can be contiguous or separated by any number of clocks.
// Width grows by one per level until 32. Detect (never hide) overflow.
// The input fits S24: y is signed 20; |H z|/128 <= 2^22 for S16 z;
// |residual| <= 2^22 + 2^18. With valid inputs there is no early rounding.
module s8_stream #(parameter integer LG=4,localparam integer L=1<<LG,A=14-LG)(
    input wire clk,rst,iv,input wire [24*L-1:0] x,
    output wire ov,output wire [32*L-1:0] y,output reg overflow
);
    // Local levels transform the lanes in one sample group. Later levels
    // use one delay-feedback butterfly per lane and binary index digit.
    wire [32*L-1:0] vec [0:14];
    wire [14:0] v;
    wire [13:0] bad;
    assign v[0]=iv;
    assign vec[0]={{(8*L){1'b0}},x};
    genvar k,i;
    generate for(k=0;k<14;k=k+1)begin : stage
        localparam integer IW=(24+k<32)?24+k:32;
        localparam integer OW=(IW<32)?IW+1:32;
        if(OW<32)assign vec[k+1][32*L-1:OW*L]=0;
        if(k<LG)begin : local_stage
            reg vq;
            always @(posedge clk)vq<=!rst && v[k];
            assign v[k+1]=vq;
            assign bad[k]=0;
            for(i=0;i<L;i=i+1)begin : lane
                localparam integer LO=i&~(1<<k),HI=LO+(1<<k);
                wire signed [IW-1:0] lo=vec[k][LO*IW+:IW],hi=vec[k][HI*IW+:IW];
                reg signed [OW-1:0] q;
                always @(posedge clk)if(v[k])q<=(LO==i)?lo+hi:lo-hi;
                assign vec[k+1][i*OW+:OW]=q;
            end
        end else begin : delayed_stage
            s8_distance #(.L(L),.A(A),.J(k-LG),.IW(IW),.OW(OW)) butterfly(
                clk,rst,v[k],vec[k][L*IW-1:0],v[k+1],vec[k+1][L*OW-1:0],bad[k]);
        end
    end endgenerate
    always @(posedge clk)overflow<=!rst && (|bad);
    assign ov=v[14];
    assign y=vec[14];
endmodule

// For distance H, the input is blocks A then B, H clocks each. Store A,
// issue A+B during B, and issue the buffered A-B during the next A.
// The last difference block is drained even with no subsequent input.
// Data delay per stage is H+3. Write-back occurs two cycles after capture,
// so H>=4 needs ONLY H-2 cycles of extra storage. H=1,2 use two short taps.
module s8_distance #(
    parameter integer L=16,A=10,J=0,IW=28,OW=29,
    localparam integer H=1<<J,W=L*OW
)(
    input wire clk,rst,iv,input wire [IW*L-1:0] x,
    output wire ov,output reg [W-1:0] y,output reg overflow
);
    reg [A-1:0] in_index,out_index;
    reg active;
    wire second=iv && in_index[J];
    wire issue=active || (iv && in_index==H[A-1:0]);
    wire live=issue || iv;
    reg [2:0] valid;
    reg run0,run1,b1;
    (* max_fanout=160 *) reg b0;
    always @(posedge clk)begin
        if(rst)begin
            in_index<=0;out_index<=0;active<=0;valid<=0;run0<=0;run1<=0;
        end else begin
            in_index<=iv ? in_index+1'b1:0;
            if(issue)begin
                active<=!(&out_index);
                out_index<=out_index+1'b1;
            end
            valid<={valid[1:0],issue};
            run0<=live;run1<=run0;
        end
        b0<=second;b1<=b0;
    end
    assign ov=valid[2];
    wire [W-1:0] ext,old,diff,sum,late;
    reg [W-1:0] x0,prev0;
    wire [L-1:0] error;
    genvar i;
    generate
        if(H<4)begin : tiny
            s8_delay #(.W(W),.D(H)) first(clk,ext,old);
            s8_delay #(.W(W),.D(H)) last(clk,diff,late);
        end else begin : feedback
            reg [W-1:0] x1,prev1;
            wire [W-1:0] wb=b1 ? diff : x1;
            always @(posedge clk)if(run0)begin x1<=x0;prev1<=prev0;end
            if(H<32)begin : srl
                s8_delay #(.W(W),.D(H-2)) save(clk,wb,old);
            end else begin : ring
                // Synchronous read at t-1 fetches the operand tagged t mod H.
                // At t+2 the result replaces that same tag. No collision.
                reg [J-1:0] ptr;
                always @(posedge clk)begin
                    if(rst)ptr<=0;
                    else if(live||run0||run1)ptr<=ptr+1'b1;
                end
                wire [J-1:0] wa=ptr-2,ra=ptr+1'b1;
                s8_sdp #(.A(J),.W(W)) buf_ab(clk,run1,wa,wb,live,ra,old);
            end
            assign late=prev1;
        end
        for(i=0;i<L;i=i+1)begin : lane
            wire signed [IW-1:0] inp=x[i*IW+:IW];
            wire signed [OW-1:0] a=prev0[i*OW+:OW],b=x0[i*OW+:OW];
            reg signed [OW:0] plus,minus;
            always @(posedge clk)if(b0)begin
                plus<=a+b;minus<=a-b;
            end
            if(IW==OW)assign ext[i*OW+:OW]=inp;
            else assign ext[i*OW+:OW]={inp[IW-1],inp};
            assign sum[i*OW+:OW]=plus[OW-1:0];
            assign diff[i*OW+:OW]=minus[OW-1:0];
            assign error[i]=(IW==OW) && ((plus[OW]^plus[OW-1]) || (minus[OW]^minus[OW-1]));
        end
    endgenerate
    always @(posedge clk)begin
        if(live)begin x0<=ext;prev0<=old;end
        
        if(run1)y<=b1?sum:late;
        overflow<=!rst && run1 && b1 && (|error);
    end
`ifndef SYNTHESIS
    always @(posedge clk)if(!rst && !iv && (|in_index))$fatal(1,"incomplete stream frame at distance %0d",H);
`endif
endmodule
