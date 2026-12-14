# Stage-7F AX7020 128x128 grayscale full TV-FISTA + 1Mbps UART
set root [file normalize [file dirname [info script]]]
create_project sp_stage7f_gray128_uart [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {
    fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v
    tv_dual_project_q11.v sp_bram_16384x16.v sdp_bram_16384x16.v
    tv_prox128_bram_q11.v tv_fista_top_stage7e.v
    uart_rx.v uart_tx.v uart_crc16.v uart_fifo.v uart_packet_rx.v uart_packet_tx.v
    stage7f_uart_fista128_top.v
} {
    add_files -norecurse [file join $root rtl $name]
}
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex} {
    add_files -norecurse [file join $root data $name]
}
add_files -fileset constrs_1 -norecurse [file join $root constraints stage7f_ax7020_uart.xdc]
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage7f_uart128_one.v]
foreach name {
    mask_16384_rowmajor.mem fista_beta_q15.hex
    cat_meas.mem cat_expected_iter1.mem cat_expected_final.mem
    rocket_meas.mem rocket_expected_iter1.mem rocket_expected_final.mem
    rgb_r_meas.mem rgb_r_expected_iter1.mem rgb_r_expected_final.mem
} {
    add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top stage7f_uart_fista128_top [get_filesets sources_1]
set_property top tb_stage7f_uart128_one [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts {Stage-7F independent project created, TOP=stage7f_uart_fista128_top, default board OUTER_ITERS=40.}
puts {Simulation TOP=tb_stage7f_uart128_one, OUTER_ITERS=1 and TV_INNER_STEPS=35.}
puts {Next: launch_simulation -simset sim_1 -mode behavioral ; run all}
puts {Recheck simulation, implementation and timing before board use.}
