# The balls of the SQRL Acorn CLE-215+ that fpgas.online has wired (docs.fpgas.online, "Acorn
# specifications"). w0 J2 is GPIO 14 of the Pi (its TXD), w1 K2 is GPIO 15 (its RXD),
# w2 J5 is GPIO 3, w3 H5 is GPIO 4.
set_property LOC J19 [get_ports clk200_p]
set_property IOSTANDARD DIFF_SSTL15 [get_ports clk200_p]
set_property LOC H19 [get_ports clk200_n]
set_property IOSTANDARD DIFF_SSTL15 [get_ports clk200_n]
set_property LOC J2 [get_ports w0]
set_property IOSTANDARD LVCMOS33 [get_ports w0]
set_property PULLTYPE PULLUP [get_ports w0]
set_property LOC K2 [get_ports w1]
set_property IOSTANDARD LVCMOS33 [get_ports w1]
set_property PULLTYPE PULLUP [get_ports w1]
set_property LOC J5 [get_ports w2]
set_property IOSTANDARD LVCMOS33 [get_ports w2]
set_property PULLTYPE PULLUP [get_ports w2]
set_property LOC H5 [get_ports w3]
set_property IOSTANDARD LVCMOS33 [get_ports w3]
set_property PULLTYPE PULLUP [get_ports w3]
set_property LOC G3 [get_ports led[0]]
set_property IOSTANDARD LVCMOS33 [get_ports led[0]]
set_property LOC H3 [get_ports led[1]]
set_property IOSTANDARD LVCMOS33 [get_ports led[1]]
set_property LOC G4 [get_ports led[2]]
set_property IOSTANDARD LVCMOS33 [get_ports led[2]]
set_property LOC H4 [get_ports led[3]]
set_property IOSTANDARD LVCMOS33 [get_ports led[3]]

# What the placer aims at. The microcontroller runs at half the clock of the chip and must not take the
# good places from it. Everything without a line here gets --freq of build.sh
create_clock -period 28.0 [get_nets sclk]
create_clock -period 50.0 [get_nets jtck]
create_clock -period 20.0 [get_nets tck]
