# Stage-7C standalone 128x128 coefficient projection using Stage-7B FWHT.
# Run with: source "./create_vivado_project.tcl"
set root [file normalize [file dirname [info script]]]
create_project sp_stage7c_dc128 [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
foreach name {fwht_inplace.v fwht_q11_stage7b.v data_consistency_fista_q11_stage7c.v} {
    add_files -norecurse [file join $root rtl $name]
}
add_files -norecurse [file join $root data mask_16384_rowmajor.mem]
add_files -fileset constrs_1 -norecurse [file join $root constraints stage7c_dc_50mhz.xdc]
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage7c_dc128.v]
foreach name {mask_16384_rowmajor.mem
 cat_meas.mem cat_z.mem cat_init_expected.mem cat_project_expected.mem
 rocket_meas.mem rocket_z.mem rocket_init_expected.mem rocket_project_expected.mem
 rgb_r_meas.mem rgb_r_z.mem rgb_r_init_expected.mem rgb_r_project_expected.mem} {
    add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top data_consistency_fista_q11_stage7c [get_filesets sources_1]
set_property top tb_stage7c_dc128 [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts {Stage7C project created. In XSim: launch_simulation -simset sim_1 -mode behavioral; run all}
puts {Expected: Stage-7C 128x128 init+data-consistency (3 cases, 98304 values checked)}
puts {This is not a full TV-FISTA test. Do NOT Generate Bitstream.}
