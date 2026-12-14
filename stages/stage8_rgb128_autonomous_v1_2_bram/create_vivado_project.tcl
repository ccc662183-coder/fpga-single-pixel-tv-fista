# Stage-8 RGB128 true FPGA autonomous R->G->B; AX7020 50MHz.
# Independent from all previously verified Stage6 and Stage7 projects.
set root [file normalize [file dirname [info script]]]
create_project sp_stage8_rgb128_autonomous [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {
    fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v
    tv_dual_project_q11.v sp_bram_16384x16.v sdp_bram_16384x16.v
    tv_prox128_bram_q11.v tv_fista_top_stage7e.v
    uart_rx.v uart_tx.v uart_crc16.v uart_fifo.v uart_packet_rx.v uart_packet_tx.v
    rgb128_fista_scheduler.v stage8_rgb128_autonomous_top.v
} { add_files -norecurse [file join $root rtl $name] }
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex} {
    add_files -norecurse [file join $root data $name]
}
add_files -fileset constrs_1 -norecurse [file join $root constraints stage8_ax7020_uart.xdc]
# Compile first with the skeleton scheduler test as a separate project.
set_property top stage8_rgb128_autonomous_top [get_filesets sources_1]
update_compile_order -fileset sources_1
puts {Stage8 RGB128 autonomous synthesis project created; REAL TV-FISTA core one instance.}
puts {NEXT: Run Synthesis, inspect BRAM <= 140, all errors/latches/IO constraints, then Implementation.}
puts {A passing stub TB alone cannot authorize bitstream or board claims.}
