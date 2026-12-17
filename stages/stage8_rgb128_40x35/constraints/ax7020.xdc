# AX7020 v1.2 board-tested PL pins, 50 MHz crystal, active-low reset.
set_property PACKAGE_PIN U18 [get_ports clk_50m]
set_property PACKAGE_PIN N15 [get_ports rst_n]
set_property PACKAGE_PIN W19 [get_ports uart_rx_i]
set_property PACKAGE_PIN W18 [get_ports uart_tx_o]
set_property IOSTANDARD LVCMOS33 [get_ports {clk_50m rst_n uart_rx_i uart_tx_o}]
set_property PULLUP true [get_ports uart_rx_i]
set_property SLEW SLOW [get_ports uart_tx_o]
create_clock -name sys_clk_50m -period 20.000 [get_ports clk_50m]
# Vivado derives phase-aligned clocks on the two MMCM outputs automatically.
# UART and the reset button are asynchronous external signals. No fake input
# or output delays. No inter-clock or internal data paths are cut.
