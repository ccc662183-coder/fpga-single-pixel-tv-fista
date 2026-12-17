`timescale 1ns/1ps
// Packed raster, continuous Jacobi sweeps. At group i, old px[i-cols]
// supplies the upper neighbour and old py[i-1] supplies the left neighbour.
// u[i] supplies the lower neighbour for group i-cols. The right neighbour
// comes from the tap one clock ahead. Bottom and right edges are suppressed.
// The next sweep can start before the last output retires. Every p write is
// behind the read by COLS+51 clocks, much less than one image. The final
// primal-only sweep flushes the last dual updates and feeds FISTA directly.
module s8_tv #(parameter integer LG=3,localparam integer L=1<<LG,A=14-LG,C=7-LG,COLS=1<<C)(
    input wire clk,rst,start,
    input wire [5:0] inner,lambda,
    input wire [23:0] reciprocal,
    input wire boxed,keep_dual,
    input wire f_we, input wire [A-1:0] f_wa, input wire [16*L-1:0] f_wd,
    output reg busy,output reg bad,
    output wire result_valid,output wire [A-1:0] result_addr,output wire [16*L-1:0] result_data
);
    reg scanning;
    reg [A-1:0] count;
    reg [5:0] scan;
    reg first;
    wire is_last=scan==inner;
    wire [26*L-1:0] p_rd;
    wire [16*L-1:0] f_rd;
    wire [13*L-1:0] px_new,py_new;
    wire [L-1:0] proj_valid;
    wire p_we=proj_valid[0];
    wire [A-1:0] p_wa;
    s8_sdp #(.W(16*L),.A(A)) f_ram(clk,f_we,f_wa,f_wd,scanning,count,f_rd);
    s8_sdp #(.W(26*L),.A(A)) dual_ram(clk,p_we,p_wa,{py_new,px_new},scanning&&!first,count,p_rd);
    reg rv,zero,rv2;
    reg [A-1:0] ra,ra2;
    reg final1,final2;
    reg [13*L-1:0] px,py;
    reg [16*L-1:0] f;
    wire [13*L-1:0] px_above;
    reg [12:0] py_left;
    s8_delay #(.W(13*L),.D(COLS)) line_up(clk,px,px_above);
    always @(posedge clk)begin
        if(rst)begin
            scanning<=0;busy<=0;count<=0;scan<=0;first<=0;rv<=0;rv2<=0;
        end else begin
            if(start)begin
                scanning<=1;busy<=1;count<=0;scan<=0;first<=!keep_dual;
            end
            if(scanning)begin
                count<=count+1'b1;
                if(&count)begin
                    if(is_last)scanning<=0;
                    first<=0;scan<=scan+1'b1;
                end
            end
            if(result_valid&&(&result_addr))busy<=0;
            rv<=scanning; rv2<=rv;
        end
        ra<=count;ra2<=ra;zero<=first;
        final1<=is_last;final2<=final1;
        if(rv)begin
            f<=f_rd;
            px<=zero?0:p_rd[13*L-1:0];
            py<=zero?0:p_rd[26*L-1:13*L];
        end
        py_left<=py[13*L-1-:13];
    end
    wire [16*L-1:0] u,here;
    wire [13*L-1:0] px_here,py_here;
    wire [15:0] right;
    wire [L-1:0] u_bad,bx,by;
    wire [A-1:0] here_addr;
    reg [5:0] u_v;
    // The scan stream is contiguous. Reset the valid path, never the taps.
    reg [COLS-1:0] row_valid;
    reg [6:0] v_in;
    wire u_last;
    always @(posedge clk)begin
        if(rst)begin u_v<=0;row_valid<=0;v_in<=0;end
        else begin
            u_v<={u_v[4:0],rv2};
            row_valid<={row_valid[COLS-2:0],u_v[5]&&!u_last};
            v_in<={v_in[5:0],row_valid[COLS-1]};
        end
        if(rst||start)bad<=0;
        else if((u_v[5]&&(|u_bad)) || (v_in[6]&&(|bx|| |by)))bad<=1;
    end
    s8_delay #(.W(A+1),.D(6)) d_result(clk,{final2,ra2},{u_last,result_addr});
    s8_delay #(.W(A),.D(COLS)) d_here(clk,result_addr,here_addr);
    s8_delay #(.W(16*L),.D(COLS)) line_here(clk,u,here);
    s8_delay #(.W(16),.D(COLS-1)) line_right(clk,u[15:0],right);
    s8_delay #(.W(26*L),.D(COLS+6)) d_old(clk,{py,px},{py_here,px_here});
    s8_delay #(.W(A),.D(43)) d_wa(clk,here_addr,p_wa);
    assign result_valid=u_v[5] && u_last;
    assign result_data=u;
    wire [13*L-1:0] lefts={py[13*(L-1)-1:0],(|ra2[C-1:0])?py_left:13'd0};
    wire [13*L-1:0] ups=(|ra2[A-1:C]) ? px_above : 0;
    wire [16*L-1:0] rights={right,here[16*L-1:16]};
    wire bottom=&here_addr[A-1:C];
    wire last_group=&here_addr[C-1:0];
    genvar i;
    generate for(i=0;i<L;i=i+1)begin : lanes
        wire signed [17:0] vx,vy;
        s8_primal primal(clk,f[16*i+:16],px[13*i+:13],py[13*i+:13],
                     ups[13*i+:13],lefts[13*i+:13],lambda,boxed,u[16*i+:16],u_bad[i]);
        s8_update dx(clk,here[16*i+:16],u[16*i+:16],px_here[13*i+:13],
                     bottom,reciprocal,boxed,vx,bx[i]);
        s8_update dy(clk,here[16*i+:16],rights[16*i+:16],py_here[13*i+:13],
                     last_group && (i==L-1),reciprocal,boxed,vy,by[i]);
        s8_project project(clk,rst,v_in[6],vx,vy,proj_valid[i],px_new[13*i+:13],py_new[13*i+:13]);
    end endgenerate
`ifndef SYNTHESIS
    reg [A+5:0] count_p;
    always @(posedge clk)begin
        if(start)count_p<=0;
        if(p_we)begin
            if(p_wa!==count_p[A-1:0]||proj_valid!=={L{1'b1}} || (^{px_new,py_new})===1'bx)
                $fatal(1,"dual output order/unknown %d expected %d",p_wa,count_p[A-1:0]);
            count_p<=count_p+1'b1;
        end
        if(result_valid && (&result_addr) && count_p!={inner,{A{1'b0}}})
            $fatal(1,"dual write count");
        if(start&&busy)$fatal(1,"TV occupied");
    end
`endif
endmodule
