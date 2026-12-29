# The flash memory of the card, for `build.sh synth flash`. The balls are those of LiteX
# (litex_boards/platforms/sqrl_acorn.py). Its clock is the configuration clock (STARTUPE2).
set_property LOC T19 [get_ports f_cs]
set_property IOSTANDARD LVCMOS33 [get_ports f_cs]
set_property LOC P22 [get_ports f_mosi]
set_property IOSTANDARD LVCMOS33 [get_ports f_mosi]
set_property LOC R22 [get_ports f_miso]
set_property IOSTANDARD LVCMOS33 [get_ports f_miso]
set_property LOC P21 [get_ports f_wp]
set_property IOSTANDARD LVCMOS33 [get_ports f_wp]
set_property LOC R21 [get_ports f_hold]
set_property IOSTANDARD LVCMOS33 [get_ports f_hold]
