`timescale 1ns/1ps
// Decode 8 signed measurements per block, one bit plane per input byte,
// sign plane first, bit i carries sample i. A zero-width encodes 8 zeros.
// Two phases: validate and stage a complete packet BEFORE any writes
// to the core. Even well-CRC'd malformed packets cannot corrupt its prefix.
module s8_unpack(
    input wire clk,rst,start,input wire [8:0] len,input wire last,
    output reg [7:0] addr,input wire [7:0] data,
    output reg done,bad,output wire wr,output wire [31:0] value
);
    localparam [3:0] IDLE=0,HEAD=1,BITS=2,STORE=3,CHECK=4,COMMIT=5,
                     DRAIN=6,REJECT=7,FETCH=8,PREFETCH=9;
    reg [3:0] state;
    reg [4:0] left;
    reg first;
    reg [19:0] a[0:7];
    (* ram_style="distributed" *)reg [19:0] ram[0:95];
    reg [2:0] lane;
    reg [6:0] count,index,words;
    reg [19:0] word;
    reg valid;
    reg [7:0] byte_q;
    wire [19:0] sample=a[lane];
    wire end_packet={1'b0,addr}>=len;
    assign wr=valid;
    assign value={{12{word[19]}},word};
    integer i;
    always @(posedge clk)begin
        if(state==STORE)ram[count]<=sample;
        if(state==COMMIT)word<=ram[index];
        byte_q<=data;
        if(rst)begin
            state<=IDLE;count<=0;done<=0;bad<=0;valid<=0;index<=0;addr<=2;
        end else begin
            done<=0;bad<=0;
            valid<=state==COMMIT;
            case(state)
                IDLE:if(start)begin
                    count<=0;index<=0;addr<=2;words<=last?64:96;state<=FETCH;
                end
                FETCH:state<=HEAD;
                HEAD:begin
                    if(end_packet || byte_q>20)state<=REJECT;
                    else begin
                        lane<=0;addr<=addr+1'b1;
                        left<=byte_q[4:0];first<=1;
                        for(i=0;i<8;i=i+1)a[i]<=0;
                        state<=byte_q==0?STORE:PREFETCH;
                    end
                end
                PREFETCH:state<=BITS;
                BITS:begin
                    if(end_packet)state<=REJECT;
                    else begin
                        for(i=0;i<8;i=i+1)
                            a[i]<=first ? {20{byte_q[i]}} : {a[i][18:0],byte_q[i]};
                        first<=0;left<=left-1'b1;addr<=addr+1'b1;
                        state<=left==1 ? STORE:PREFETCH;
                    end
                end
                STORE:begin
                    if($signed(sample)>20'sd262144 || $signed(sample)< -20'sd262144)
                        state<=REJECT;
                    else begin
                        count<=count+1'b1;lane<=lane+1'b1;
                        if(&lane)state<=CHECK;
                    end
                end
                CHECK:begin
                    if(count<words)state<=FETCH;
                    else state<=({1'b0,addr}==len) ? COMMIT:REJECT;
                end
                COMMIT:begin
                    index<=index+1'b1;
                    if(index+1'b1==words)state<=DRAIN;
                end
                DRAIN:begin done<=1;state<=IDLE;end
                REJECT:begin bad<=1;state<=IDLE;end
                default:state<=REJECT;
            endcase
        end
    end
endmodule
