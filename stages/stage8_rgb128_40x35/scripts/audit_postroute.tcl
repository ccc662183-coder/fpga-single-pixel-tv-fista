# Read-only audit of the final routed netlist. Run through audit_postroute.py.
if {[llength $argv]!=1} {error "One routed checkpoint is required"}
set_param general.maxThreads 3
open_checkpoint [file normalize [lindex $argv 0]]
if {[get_property PART [current_design]] ne "xc7z020clg400-2"} {error "Wrong device"}
set mmcm [get_cells -hierarchical -filter {REF_NAME == MMCME2_ADV}]
set ce [get_cells -hierarchical -filter {REF_NAME == BUFGCTRL}]
puts "NETLIST target=[get_property PART [current_design]] top=[get_property NAME [current_design]]"
puts "NETLIST mmcm=$mmcm bufgctrl=$ce"
if {[llength $mmcm]!=1 || [llength $ce]!=1} {error "Clock generator mismatch"}
report_property -file mmcm.rpt $mmcm
report_property -file clock_enable.rpt $ce
report_io -file io.rpt
check_timing -verbose -file checks.rpt
report_exceptions -file exceptions.rpt
report_cdc -details -file cdc.rpt
report_high_fanout_nets -max_nets 30 -file fanout.rpt
set syncs [get_cells -hierarchical -filter {ASYNC_REG == TRUE}]
puts "NETLIST Synchronizer count [llength $syncs] cells=$syncs"
if {[llength $syncs]<7} {error "Expected 5 LOCK and 2 RX marked synchronizer flops"}
foreach port {clk_50m rst_n uart_rx_i uart_tx_o} pin {U18 N15 W19 W18} {
    set q [get_ports $port]
    puts "PORT $port [get_property PACKAGE_PIN $q] [get_property IOSTANDARD $q]"
    if {[get_property PACKAGE_PIN $q] ne $pin || [get_property IOSTANDARD $q] ne "LVCMOS33"} {
        error "Check AX7020 pinout $port"
    }
}
foreach a {raw_core raw_link} {
    set period [get_property PERIOD [get_clocks $a]]
    if {abs(1000.0/$period-140.0)>0.01} {error "Unexpected clock $a"}
    foreach b {raw_core raw_link} {
        foreach delay {max min} {
            set path [get_timing_paths -from [get_clocks $a] -to [get_clocks $b] -delay_type $delay -max_paths 1]
            if {[llength $path]!=1} {error "No constrained paths $a to $b"}
            set slack [get_property SLACK $path]
            puts "PAIR from=$a to=$b type=$delay slack=$slack"
            if {$slack<0} {error "Timing violation"}
        }
    }
}
puts "PASS postroute target, pins, synchronizer attributes and clocks"
close_design
exit
