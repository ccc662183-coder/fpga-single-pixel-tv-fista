# Stage7D standalone TV proximal core (NOT full TV-FISTA).
set root [file normalize [file dirname [info script]]]
create_project sp_stage7d_tv128 [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {sp_bram_16384x16.v sdp_bram_16384x16.v tv_dual_project_q11.v tv_prox128_bram_q11.v} {
    add_files -norecurse [file join $root rtl $name]
}
add_files -fileset constrs_1 -norecurse [file join $root constraints stage7d_tv_50mhz.xdc]
foreach name {tb_stage7d_tv128.v tb_stage7d_tv128_full35.v} {
    add_files -fileset sim_1 -norecurse [file join $root sim $name]
}
foreach name {cat_f.mem rocket_f.mem rgb_r_f.mem cat_expected_1.mem rocket_expected_1.mem rgb_r_expected_1.mem cat_expected_35.mem rocket_expected_35.mem rgb_r_expected_35.mem} {
    add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top tv_prox128_bram_q11 [get_filesets sources_1]
set_property top tb_stage7d_tv128 [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts {Stage-7D: default XSim runs THREE independent 1-inner-step cases.}
puts {After that, close_sim; set_property top tb_stage7d_tv128_full35 [get_filesets sim_1]; update_compile_order -fileset sim_1; launch_simulation -simset sim_1 -mode behavioral; run all}
puts {NO Vivado/XSim or implementation verification claimed by this package.}
