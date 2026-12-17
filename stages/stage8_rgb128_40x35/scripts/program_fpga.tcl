# Vivado 2019.2 Hardware Manager automated JTAG programming.
# Usage: vivado.bat -mode batch -nojournal -nolog -source program_fpga.tcl -tclargs C:/path/to/xxx.bit
# DO NOT declare success until program_hw_devices returns without error.
if {[llength $argv] < 1} { error "Expected bitstream path in -tclargs" }
set bitfile [file normalize [lindex $argv 0]]
if {![file isfile $bitfile]} {error "Bitstream not found: $bitfile"}
if {[string tolower [file extension $bitfile]] ne ".bit"} {error "Not a .bit file: $bitfile"}
puts "GUI_PROGRAM_START $bitfile"
open_hw_manager
connect_hw_server
set targets [get_hw_targets *]
if {[llength $targets] > 1} {error "Multiple JTAG targets. Leave only the intended AX7020 connected."}
if {[llength $targets] == 0} {error "No JTAG targets found. Check cable, board power, and Hardware Manager conflicts."}
set found_devices {}
foreach target $targets {
    current_hw_target $target
    if {[catch {open_hw_target} err]} { puts "GUI_TARGET_WARNING $target $err"; continue }
    foreach d [get_hw_devices *xc7z020*] {
        if {[lsearch -exact $found_devices $d] < 0} {lappend found_devices $d}
    }
}
if {[llength $found_devices] != 1} {
    error "Expected exactly one xc7z020 JTAG device, found [llength $found_devices]: $found_devices"
}
set device [lindex $found_devices 0]
current_hw_device $device
set_property PROGRAM.FILE $bitfile $device
puts "GUI_PROGRAM_DEVICE $device"
program_hw_devices $device
catch {refresh_hw_device $device}
puts "GUI_PROGRAM_OK $device"
catch {close_hw_manager}
