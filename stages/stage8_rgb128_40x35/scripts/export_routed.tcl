# Export the deployed design for a functional post-route test, from the DCP.
if {[llength $argv] != 1} {error "Supply the path to the routed DCP"}
set_param general.maxThreads 2
open_checkpoint [file normalize [lindex $argv 0]]
if {[get_property PART [current_design]] ne "xc7z020clg400-2" || 
    [lsort [get_property NAME [get_ports]]] ne [lsort {clk_50m rst_n uart_rx_i uart_tx_o}] ||
    [llength [get_cells link/core]]!=1} {
    error "unexpected design"
}
set bad [get_nets -hier -quiet -filter {ROUTE_STATUS == UNROUTED || ROUTE_STATUS == PARTIAL}]
if {[llength $bad]} {error "not completely routed"}
if {[file exists routed_func.v]} {error "use a new run directory"}
write_verilog -mode funcsim routed_func.v
puts "PASS exported functional netlist from RGB128 routed checkpoint"
close_design
exit
