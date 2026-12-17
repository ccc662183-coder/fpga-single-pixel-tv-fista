# Optional Vivado IDE wrapper. Rebuild the distributed .bit using rebuild.py.
# Batch: vivado -mode batch -source scripts/create_project.tcl -tclargs myproject
# GUI:   source <project root>/scripts/create_project.tcl
set root [file normalize [file join [file dirname [info script]] ..]]
set name Stage8_RGB128_40x35
set project_tag ide_[clock format [clock seconds] -format %Y%m%d_%H%M%S]
if {[info exists argv] && [llength $argv]>0 && [lindex $argv 0] ne ""} {
    set project_tag [lindex $argv 0]
}
if {![regexp {^[a-zA-Z0-9_]+$} $project_tag]} {error "Use an alphanumeric project directory name"}
if {[llength [get_projects -quiet]]} {error "Open a clean Vivado window first"}
set out [file join $root build $project_tag]
if {[file exists $out]} {error "Choose a fresh project directory, existing files are preserved: $out"}
create_project $name $out -part xc7z020clg400-2
set_property target_language Verilog [current_project]
set_property simulator_language Mixed [current_project]
set_property target_simulator XSim [current_project]
set rtl [lsort [glob -directory [file join $root rtl] *.sv]]
set legacy [lsort [glob -directory [file join $root rtl] *.v]]
add_files -norecurse -fileset sources_1 [concat $legacy $rtl]
set_property file_type SystemVerilog [get_files -of_objects [get_filesets sources_1] -filter {NAME =~ *.sv}]
reorder_files -front [get_files */s8_00_metadata.sv]
foreach file {fista_beta_q15.hex inv2048.hex lane_16.hex mask_16.hex lane_4.hex lane_8.hex mask_4.hex mask_8.hex} {
    set path [file join $root data $file]
    add_files -norecurse -fileset sources_1 $path
    set_property file_type {Memory Initialization Files} [get_files $path]
}
add_files -norecurse -fileset constrs_1 [file join $root constraints ax7020.xdc]
set_property top rgb128_top [get_filesets sources_1]
set_property generic {LG=4 MHZ=140 BAUD=1000000 GATE=1} [get_filesets sources_1]
add_files -norecurse -fileset sim_1 [file join $root sim tb_engine.sv]
foreach file {packed_rgb128_meas_12288.mem quality.mem} {
    set path [file join $root data $file]
    add_files -norecurse -fileset sim_1 $path
    set_property file_type {Memory Initialization Files} [get_files $path]
    set_property used_in_synthesis false [get_files $path]
    set_property used_in {simulation} [get_files $path]
}
set_property top tb_engine [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
set_property xsim.simulate.runtime all [get_filesets sim_1]
set_property xsim.elaborate.debug_level off [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
if {[get_property top [get_filesets sources_1]] ne "rgb128_top"} {error "synthesis top changed"}
if {[get_property top [get_filesets sim_1]] ne "tb_engine"} {error "simulation top changed"}
set synfiles [get_files -compile_order sources -used_in synthesis]
foreach f $synfiles {
    if {[file tail $f] in {packed_rgb128_meas_12288.mem quality.mem tb_engine.sv}} {error "Unexpected test input in synthesis sources: $f"}
}
puts "PASS Vivado IDE project [get_property NAME [current_project]] part=[get_property PART [current_project]] top=[get_property top [get_filesets sources_1]] simulation=[get_property top [get_filesets sim_1]]"
puts "Project: [file join $out $name.xpr]"
if {[info exists argv] && [llength $argv]>1 && [lindex $argv 1] eq "check"} {
    launch_simulation -scripts_only -simset sim_1 -mode behavioral
    # Vivado 2019.2 closes the Tcl stdout channel after this command.
}
