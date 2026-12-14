# True Stage7E core, 3 channels, 1 FISTA outer iteration each, 35 TV inner.
set root [file normalize [file dirname [info script]]]
create_project stage8_rgb128_realcore_one [file join $root vivado_realcore_one] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {
 fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v
 tv_dual_project_q11.v sp_bram_16384x16.v sdp_bram_16384x16.v
 tv_prox128_bram_q11.v tv_fista_top_stage7e.v rgb128_fista_scheduler.v
} {add_files -norecurse [file join $root rtl $name]}
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex} {
 add_files -norecurse [file join $root data $name]
 add_files -fileset sim_1 -norecurse [file join $root data $name]
}
foreach name {packed_rgb128_meas_12288.mem packed_rgb128_expected_oneiter_49152.mem} {
 add_files -fileset sim_1 -norecurse [file join $root data $name]
}
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage8_rgb128_real_one_iter.v]
set_property top tb_stage8_rgb128_real_one_iter [get_filesets sim_1]
update_compile_order -fileset sim_1
puts {Stage8 REAL CORE simulation prepared: one iteration per channel, all 49152 pixels must match Stage7A GOLDEN.}
puts {Run launch_simulation; run all; do not confuse this with full 40-round or UART simulation.}
