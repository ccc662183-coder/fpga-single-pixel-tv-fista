# Stage7E 128x128 full TV-FISTA RTL integration (independent, not board-ready).
set root [file normalize [file dirname [info script]]]
create_project sp_stage7e_fista128 [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v
              tv_dual_project_q11.v sp_bram_16384x16.v sdp_bram_16384x16.v
              tv_prox128_bram_q11.v tv_fista_top_stage7e.v} {
    add_files -norecurse [file join $root rtl $name]
}
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex} {
    add_files -norecurse [file join $root data $name]
}
add_files -fileset constrs_1 -norecurse [file join $root constraints stage7e_internal_50mhz.xdc]
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage7e_fista128.v]
foreach name {mask_16384_rowmajor.mem fista_beta_q15.hex
              cat_meas.mem cat_expected_iter1.mem cat_expected_final.mem
              rocket_meas.mem rocket_expected_iter1.mem rocket_expected_final.mem
              rgb_r_meas.mem rgb_r_expected_iter1.mem rgb_r_expected_final.mem} {
    add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top tv_fista_top_stage7e [get_filesets sources_1]
set_property top tb_stage7e_cat_one [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts {Stage-7E project created; default: 128x128 cat, one FISTA outer iteration, 35 TV inner iterations.}
puts {Start with launch_simulation -simset sim_1 -mode behavioral ; run all}
puts {Internal benchmark only. Do not generate bitstream.}
