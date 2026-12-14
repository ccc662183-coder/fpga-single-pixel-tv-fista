# Isolated data-consistency timing exploration at 50 MHz, not board IO mapping.
create_clock -name clk50 -period 20.000 [get_ports clk]
