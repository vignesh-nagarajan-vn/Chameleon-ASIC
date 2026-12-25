# One timing run for scripts/layout_margin.py: slacks of a routed layout in one
# corner, with the wires' resistance and capacitance as given in the SPEF.
set corner $::env(CORNER)
array set cells {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m40C}
array set sram {slow slow_1p08V_125C typ typ_1p20V_25C fast fast_1p32V_m55C}
read_liberty /pdk/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$cells($corner).lib
read_liberty /pdk/libs.ref/sg13cmos5l_sram/lib/RM_IHPSG13_1P_1024x32_c2_bm_bist_$sram($corner).lib
read_verilog /work/top.nl.v
link_design tt_um_vignesh_nagarajan_vn_chameleon
read_sdc /work/top.sdc
read_spef /work/$::env(SPEF)
puts "RESULT setup [worst_slack -max]"
puts "RESULT hold [worst_slack -min]"
foreach {name group} {logic clk reset asynchronous} {
  foreach {kind delay} {setup max hold min} {
    foreach path [find_timing_paths -path_delay $delay -path_group $group -group_path_count 1] {
      puts "RESULT $name-$kind [get_property $path slack]"
    }
  }
}
foreach pin [split $::env(PINS) ,] {
  set p [get_pins $pin]
  puts "PIN $pin [get_property $p slack_max] [get_property $p slack_min]"
}
exit
