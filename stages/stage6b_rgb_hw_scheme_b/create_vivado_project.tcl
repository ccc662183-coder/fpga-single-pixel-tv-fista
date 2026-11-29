# Vivado 2019.2; SCHEME B RGB autonomous single-core top.
# Create a NEW project; do not overwrite the frozen Stage-5B project.
set root [file normalize [file dirname [info script]]]
create_project sp_stage6b_rgb_scheme_b [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {
    uart_rx.v uart_tx.v uart_fifo.v uart_crc16.v uart_packet_rx.v uart_packet_tx.v
    sp_bram_4096x16.v sdp_bram_4096x16.v
    fwht_inplace.v fwht_q11_stage2.v data_consistency_fista_q11.v
    tv_dual_project_q11.v tv_prox64_bram_q11.v tv_fista_top_q11.v
    rgb_fista_scheduler.v stage6b_rgb_autonomous_top.v
} {
    add_files -norecurse [file join $root rtl $name]
}
add_files -fileset constrs_1 -norecurse [file join $root constraints stage5b_ax7020_50m_uart.xdc]
foreach name {fista_beta_q15.hex mask_4096_rowmajor.mem} {
    add_files -norecurse [file join $root data $name]
}
# Real-core three-channel, one-outer-iteration integration test.
# This is a simulation-only instantiation of rgb_fista_scheduler. The board top
# remains Stage-6B RGB UART and uses the default 40 outer iterations.
add_files -fileset sim_1 -norecurse [file join $root sim tb_rgb_scheduler_real_one_iter.v]
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage6b_rgb_uart_one_iter.v]
foreach name {fista_beta_q15.hex mask_4096_rowmajor.mem demo_rgb_packed_meas_3072.mem demo_rgb_expected_oneiter_12288.mem} {
    add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top tb_rgb_scheduler_real_one_iter [get_filesets sim_1]
update_compile_order -fileset sim_1
set_property top stage6b_rgb_autonomous_top [get_filesets sources_1]
update_compile_order -fileset sources_1
puts {Project Stage-6B Scheme B created.}
puts {NEXT: execute create_scheduler_testbench.tcl for the separate fast scheduler control test.}
puts {After first PASS, set simulation top to tb_stage6b_rgb_uart_one_iter; run all for real wire-level UART + 3x one-iter + 12288 readback.}
puts {NEVER PROGRAM BOARD UNTIL SYNTHESIS/IMPLEMENTATION/TIMING AND UART XSIM PASS.}
