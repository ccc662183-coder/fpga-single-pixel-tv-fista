# 3x ONE ITERATION TRUE UART RX/TX + 128x128 REAL Stage7E core.
# Heavy behavioral simulation: 198 inbound packets and 384 outbound packets.
set root [file normalize [file dirname [info script]]]
create_project stage8_rgb128_uart_one [file join $root vivado_uart_one] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {
 fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v
 tv_dual_project_q11.v sp_bram_16384x16.v sdp_bram_16384x16.v
 tv_prox128_bram_q11.v tv_fista_top_stage7e.v
 uart_rx.v uart_tx.v uart_crc16.v uart_fifo.v uart_packet_rx.v uart_packet_tx.v
 rgb128_fista_scheduler.v stage8_rgb128_autonomous_top.v
} {add_files -norecurse [file join $root rtl $name]}
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex} {
 add_files -norecurse [file join $root data $name]
 add_files -fileset sim_1 -norecurse [file join $root data $name]
}
foreach name {packed_rgb128_meas_12288.mem packed_rgb128_expected_oneiter_49152.mem} {
 add_files -fileset sim_1 -norecurse [file join $root data $name]
}
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage8_rgb128_uart_one_iter.v]
set_property top tb_stage8_rgb128_uart_one_iter [get_filesets sim_1]
update_compile_order -fileset sim_1
puts {Stage8 REAL UART+CORE simulation prepared; channels R,G,B, one FISTA outer iteration each.}
puts {Run launch_simulation; run all; verify 198 load packets, all 49152 pixels on 384 read packets.}
