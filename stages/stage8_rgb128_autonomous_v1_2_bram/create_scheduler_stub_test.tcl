# STUB ONLY: never mark this as full TV-FISTA pass.
set root [file normalize [file dirname [info script]]]
create_project stage8_rgb128_scheduler_stub [file join $root vivado_scheduler_stub] -part xc7z020clg400-2 -force
set_property target_language Verilog [current_project]
add_files -norecurse [file join $root rtl rgb128_fista_scheduler.v]
add_files -fileset sim_1 -norecurse [file join $root sim tb_rgb128_scheduler_stub.v]
set_property top tb_rgb128_scheduler_stub [get_filesets sim_1]
update_compile_order -fileset sim_1
puts {Stage8 scheduler STUB prepared. launch_simulation; run all.}
puts {This is synthetic compute only. No real TV-FISTA numerical guarantee.}
