# Stage-7B: FWHT-only 16384-point proof; independent from all frozen designs.
# Run in Vivado 2019.2 Tcl Console from ANY working directory:
# source "./create_vivado_project.tcl"
set root [file normalize [file dirname [info script]]]
create_project sp_stage7b_fwht128 [file join $root vivado_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
add_files -norecurse [file join $root rtl fwht_inplace.v]
add_files -norecurse [file join $root rtl fwht_q11_stage7b.v]
add_files -fileset constrs_1 -norecurse [file join $root constraints stage7b_fwht_50mhz.xdc]
add_files -fileset sim_1 -norecurse [file join $root sim tb_stage7b_fwht128.v]
foreach name {
 cat128_q11_input.mem cat128_q11_raw.mem cat128_q11_norm.mem
 signed_random_input.mem signed_random_raw.mem signed_random_norm.mem
 negative_impulses_input.mem negative_impulses_raw.mem negative_impulses_norm.mem
 constant_neg7_input.mem constant_neg7_raw.mem constant_neg7_norm.mem
 checker_pm2048_input.mem checker_pm2048_raw.mem checker_pm2048_norm.mem
} {
   add_files -fileset sim_1 -norecurse [file join $root data $name]
}
set_property top fwht_q11_stage7b [get_filesets sources_1]
set_property generic {LOG2_POINTS=14 NORMALIZATION_SHIFT=7} [get_filesets sources_1]
set_property top tb_stage7b_fwht128 [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts {Stage-7B project created. First launch behavioral simulation, run all.}
puts {Only after the five test cases pass, Run Synthesis and Run Implementation.}
puts {No board pin mapping in this benchmark: do NOT attempt Generate Bitstream.}
puts {Inspect post-route LUT/BRAM/FF and 50MHz *constrained path* timing; I/O paths require Stage-7F board XDC.}
