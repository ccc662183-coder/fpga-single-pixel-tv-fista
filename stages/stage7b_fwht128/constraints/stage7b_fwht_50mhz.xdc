# Stage-7B isolated FWHT timing exploration, NOT board IO pin constraints.
# 50MHz clock corresponds to one 20ns period. Input/output timing is not
# asserted: this report applies to constrained internal paths only.
create_clock -name clk50 -period 20.000 [get_ports clk]
