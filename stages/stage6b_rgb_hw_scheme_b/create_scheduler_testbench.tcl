# Isolated, fast XSim control test. Synthetic tv_fista_top stub in testbench.
# It DOES NOT test the complete TV-FISTA mathematical algorithm or full UART.
set root [file normalize [file dirname [info script]]]
create_project sp_stage6b_scheduler_tb [file join $root scheduler_tb_project] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
add_files -norecurse [file join $root rtl rgb_fista_scheduler.v]
add_files -fileset sim_1 -norecurse [file join $root sim tb_rgb_scheduler_stub.v]
set_property top tb_rgb_scheduler_stub [get_filesets sim_1]
update_compile_order -fileset sim_1
puts {Select Run Behavioral Simulation -> Tcl Console: run all.}
puts {Expected: R/G/B 12288/12288 outputs exact, ALL TESTS PASSED.}
