# All Programs

One row for each program, written by [page.py](page.py). The words are explained in [rules.md](rules.md), and the page to start with is [README.md](README.md).

- **Who can hold up an edge:** the lines with a wait behind which an edge comes or a lane needs bits, and the lines where a word can be lost.
- **Shortest deadlines:** *send* is the time for the next word after one was taken. With two words sent ahead it is the second number. *Read* is the time to fetch a word. All in clocks at 60 MHz with the settings of the test, as the shortest way through the program. A wait on the way only makes it longer.
- **Late host:** how many of the waits on the host the protocol allows, breaks or leaves unknown ([verdicts/](verdicts)).
- **Answer:** shortest and longest time from an input edge at the pad to an output edge at the pad.
- **Right:** deadlines that the golden model met to the clock. The others hold with room to spare or were not measured ([model_results.json](model_results.json)).

<!-- programs -->
| Program | States | Who can hold up an edge or lose a word, and at which line | Shortest deadlines, clocks | Late host | Answer, clocks | Right |
|---|---|---|---|---|---|---|
| [eth10_rx](../../programs/10base_t/eth10_rx.cham) | 89 | host: 55 | send 179, send, two ahead 359, read 503 | 2 broken |  | 3 of 3 |
| [eth10_tx](../../programs/10base_t/eth10_tx.cham) | 751 | host: 35 | send 1,503, send, two ahead 3,015 | 2 allowed |  | 2 of 2 |
| [ac97_codec](../../programs/ac97/ac97_codec.cham) | 1,876 | host: 34 | read 43,031 | 1 broken |  | 1 of 1 |
| [ac97_controller](../../programs/ac97/ac97_controller.cham) | 1,385 | another engine: 17; host: 26 | read 11,279 | 1 broken | 9 to 12 | 1 of 1 |
| [ad5626_dac](../../programs/ad5626/ad5626_dac.cham) | 62 | host: 10 | send 319, send, two ahead 639 | 1 allowed |  | 2 of 2 |
| [ad79x0_adc](../../programs/ad79x0/ad79x0_adc.cham) | 11 | host: 11 | send 111, send, two ahead 223, read 223 | 2 allowed |  | 3 of 3 |
| [ade77xx_spi](../../programs/ade77xx/ade77xx_spi.cham) | 41 | host: 12, 16, 20 | send 39, send, two ahead 627, read 1,179 | 1 allowed, 2 unknown |  | 8 of 8 |
| [spi_3wire](../../programs/adns5020/spi_3wire.cham) | 44 | host: 13, 31 | send 899, send, two ahead 1,799, read 1,799 | 1 allowed, 1 unknown |  | 3 of 3 |
| [am230x_host](../../programs/am230x/am230x_host.cham) | 433 | host: 25; time or value from the data: 28 | send 1,711, send, two ahead 3,423, read 1,679 | 5 allowed |  | 9 of 9 |
| [am230x_sensor](../../programs/am230x/am230x_sensor.cham) | 953 | other device: 20; host: 21 | send 30,263, send, two ahead 60,527 | 1 allowed | 221 to 40972 | 2 of 2 |
| [aud_receive](../../programs/aud/aud_receive.cham) | open | address 258 jumps through a table with an unknown index |  |  |  |  |
| [aud_target](../../programs/aud/aud_target.cham) | 211 | host: 31 | send 75, send, two ahead 171 | 3 allowed |  | 4 of 4 |
| [pdi_programmer](../../programs/avr_pdi/pdi_programmer.cham) | 1,305 | host: 31, 49, 60 | send 207, send, two ahead 447, read 1,439 | 2 allowed, 2 broken |  | 4 of 6 |
| [pdi_target](../../programs/avr_pdi/pdi_target.cham) | 310 | host: 28, 33, 57, 69; other device: 37, 44 | send 203, send, two ahead 415, read 379 | 1 allowed, 3 broken, 2 unknown | 9 to 12 | 12 of 12 |
| [afsk_tone](../../programs/ax25/afsk_tone.cham) | 29 | nobody | none |  |  |  |
| [ax25_tx](../../programs/ax25/ax25_tx.cham) | 64 | host: 20, 38, 47; lane: 49 | send 19, send, two ahead 55 | 2 allowed, 1 broken |  | 16 of 16 |
| [caliper](../../programs/caliper/caliper.cham) | 77 | host: 18, 34; time or value from the data: 33 | send 2,599, send, two ahead 5,207 | 2 allowed |  | 4 of 4 |
| [caliper_reader](../../programs/caliper/caliper_reader.cham) | 207 | host: 35, 39 | read 1,903 | 2 broken |  | 4 of 4 |
| [can_node_tx](../../programs/can/can_node_tx.cham) | 313 | host: 28; time or value from the data: 41; other device: 66, 85, 94, 102; lane: 109 | send 1,751, send, two ahead 3,503, read 3,503 | 2 allowed | 13 to 28 | 0 of 3 |
| [can_rx](../../programs/can/can_rx.cham) | 3,485 | lane: 79; host: 94 | read 2,575 | 1 allowed, 1 broken |  | 0 of 1 |
| [can_tx](../../programs/can/can_tx.cham) | 21 | host: 19, 26; lane: 26 | send 23, send, two ahead 47 | 1 allowed, 1 broken |  | 7 of 7 |
| [capture](../../programs/capture_replay/capture.cham) | 12 | nobody | none | 1 allowed |  |  |
| [replay](../../programs/capture_replay/replay.cham) | 14 | host: 10 | send 11 | 2 unknown |  | 1 of 1 |
| [cec_rx](../../programs/cec/cec_rx.cham) | 513 | other device: 52; host: 63 | read 5,255 | 3 allowed | 53 to 364 | 1 of 1 |
| [cec_tx](../../programs/cec/cec_tx.cham) | 259 | other device: 16; host: 48 | send 179, send, two ahead 359, read 13,247 | 3 allowed, 1 broken | 77 to 6556 | 18 of 18 |
| [cjtag_probe](../../programs/cjtag/cjtag_probe.cham) | 177 | host: 22, 29 | send 55, send, two ahead 167, read 703 | 3 unknown |  | 8 of 8 |
| [cjtag_target](../../programs/cjtag/cjtag_target.cham) | 405 | other device: 23, 38, 45, 56, 63, 65, 67 | none |  | 9 to 32 |  |
| [dali_controller](../../programs/dali/dali_controller.cham) | 367 | host: 28; other device: 113 | send 26,699, send, two ahead 53,399, read 42,075 | 5 allowed |  | 18 of 18 |
| [dali_gear](../../programs/dali/dali_gear.cham) | 736 | other device: 53; host: 57, 58, 59, 62 | send 23, send, two ahead 5,439, read 33,923 | 2 allowed, 2 broken |  | 7 of 7 |
| [dcf77_receiver](../../programs/dcf77/dcf77_receiver.cham) | 73 | nobody | read 1,423 | 4 broken |  | 8 of 8 |
| [dcf77_source](../../programs/dcf77/dcf77_source.cham) | 339 | host: 19, 23 | send 1,987, send, two ahead 7,987 | 2 broken |  | 4 of 8 |
| [dmx512_rx](../../programs/dmx512/dmx512_rx.cham) | 132 | host: 34, 50 | read 5,039 | 2 broken |  | 4 of 4 |
| [dmx512_tx](../../programs/dmx512/dmx512_tx.cham) | 353 | host: 17, 28, 39 | send 179, send, two ahead 359 | 3 broken |  | 9 of 15 |
| [dsi_controller](../../programs/dsi/dsi_controller.cham) | 54 | host: 14 | send 13,559, send, two ahead 27,123 | 1 allowed |  | 2 of 2 |
| [dsi_gear](../../programs/dsi/dsi_gear.cham) | 111 | host: 43, 48 | read 4,311 | 2 broken |  | 4 of 4 |
| [eeprom24xx](../../programs/eeprom24xx/eeprom24xx.cham) | 90,942 | other device: 32, 44, 59, 67, 81, 99 | none |  | 9 to 48 |  |
| [em4100_reader](../../programs/em4100/em4100_reader.cham) | 6,066 | nobody | read 2,575 | 2 broken |  | 0 of 2 |
| [em4100_tag](../../programs/em4100/em4100_tag.cham) | 1,276 | host: 24 | send 119, send, two ahead 8,763 | 2 allowed, 1 broken |  | 4 of 4 |
| [em4305_carrier](../../programs/em4305/em4305_carrier.cham) | 4 | another engine: 7 | none |  |  |  |
| [em4305_reader](../../programs/em4305/em4305_reader.cham) | 1,827 | host: 20, 25 | send 39, send, two ahead 4,447 | 2 allowed |  | 6 of 7 |
| [em4305_tag](../../programs/em4305/em4305_tag.cham) | 1,191 | nobody | read 1,623 | 2 broken |  | 2 of 2 |
| [gray_in](../../programs/graycode/gray_in.cham) | 21 | nobody | read 119 | 1 broken |  | 1 of 1 |
| [gray_out](../../programs/graycode/gray_out.cham) | 49 | host: 12; time or value from the data: 36 | send 107, send, two ahead 215 | 1 allowed |  | 2 of 2 |
| [i2c_break](../../programs/i2c_break/i2c_break.cham) | 13,702 | other device: 19, 36, 74, 93, 121, 170, 180, 200, 212, 216; host: 289 | read 3,555 | 1 broken | 9 to 400 | 0 of 1 |
| [i2c_controller](../../programs/i2c_controller/i2c_controller.cham) | 123 | other device: 10, 19, 25, 31 | send 547, send, two ahead 1,095, read 1,095 | 2 allowed | 9 to 32 | 3 of 3 |
| [i2c_transfer](../../programs/i2c_controller/i2c_transfer.cham) | 86 | host: 12, 32; other device: 18, 28, 37 | send 315, send, two ahead 631, read 631 | 2 allowed | 17 to 48 | 3 of 3 |
| [i2c_target](../../programs/i2c_target/i2c_target.cham) | 284 | other device: 24, 36, 61, 69, 87, 101, 109; host: 66, 84, 90, 116 | send 255, send, two ahead 515, read 367 | 7 allowed | 9 to 60 | 8 of 8 |
| [i2s_controller](../../programs/i2s/i2s_controller.cham) | 53 | host: 19, 37, 39, 50, 52, 60 | send 27, send, two ahead 203, read 231 | 3 allowed, 4 broken |  | 16 of 16 |
| [i2s_target](../../programs/i2s/i2s_target.cham) | 37 | host: 15, 27, 36, 37, 44, 45; other device: 17, 30, 39 | send 27, send, two ahead 59, read 59 | 2 allowed, 4 broken | 9 to 12 | 16 of 16 |
| [gpib_acceptor](../../programs/ieee488/gpib_acceptor.cham) | 12 | other device: 10, 13; another engine: 16 | none |  | 9 to 16 |  |
| [gpib_dio](../../programs/ieee488/gpib_dio.cham) | 9 | another engine: 10 | send 15, send, two ahead 31 | 1 allowed |  | 2 of 2 |
| [gpib_source](../../programs/ieee488/gpib_source.cham) | 70 | host: 10; other device: 28, 30 | send 179, send, two ahead 359 | 1 allowed | 9 to 12 | 2 of 2 |
| [gpib_take](../../programs/ieee488/gpib_take.cham) | 5 | nobody | read 39 | 1 allowed |  | 1 of 1 |
| [samsung_rx](../../programs/ir_irmp/samsung_rx.cham) | 906 | host: 112, 118 | read 1,887 | 2 broken |  | 2 of 4 |
| [samsung_tx](../../programs/ir_irmp/samsung_tx.cham) | 554 | host: 14 | send 18,575, send, two ahead 37,151 | 1 allowed |  | 0 of 2 |
| [nec_rx](../../programs/ir_nec/nec_rx.cham) | 710 | host: 75, 91 | read 1,763 | 2 broken |  | 2 of 4 |
| [nec_tx](../../programs/ir_nec/nec_tx.cham) | 10,937 | host: 14 | send 12,959, send, two ahead 25,919 | 1 allowed |  | 2 of 2 |
| [rc5_rx](../../programs/ir_rc5/rc5_rx.cham) | 167 | host: 41, 47 | read 711 | 2 broken |  | 4 of 4 |
| [rc5_tx](../../programs/ir_rc5/rc5_tx.cham) | 383 | host: 16 | send 8,715, send, two ahead 17,431 | 1 allowed |  | 2 of 2 |
| [ir_rc6_rx](../../programs/ir_rc6/ir_rc6_rx.cham) | 1,286 | nobody | read 1,323 | 2 broken |  | 2 of 2 |
| [ir_rc6_tx](../../programs/ir_rc6/ir_rc6_tx.cham) | 1,289 | host: 21; time or value from the data: 50 | send 31, send, two ahead 1,631 | 2 allowed |  | 1 of 4 |
| [ir_sirc_rx](../../programs/ir_sirc/ir_sirc_rx.cham) | 634 | host: 71 | read 2,519 | 1 broken |  | 1 of 1 |
| [ir_sirc_tx](../../programs/ir_sirc/ir_sirc_tx.cham) | 1,066 | host: 14; time or value from the data: 46 | send 1,663, send, two ahead 3,327 | 1 allowed |  | 0 of 2 |
| [jtag](../../programs/jtag/jtag.cham) | 34 | host: 14, 15 | send 1,023, send, two ahead 2,047, read 2,047 | 2 unknown |  | 3 of 3 |
| [lane_uart_rx](../../programs/lane_uart/lane_uart_rx.cham) | 4 | nobody | read 15 | 1 broken |  | 1 of 1 |
| [lane_uart_tx](../../programs/lane_uart/lane_uart_tx.cham) | 4 | host: 10 | send 7, send, two ahead 15 | 1 allowed |  | 2 of 2 |
| [lfast_rx](../../programs/lfast/lfast_rx.cham) | 67,972 | nobody | read 255 | 1 broken |  | 1 of 1 |
| [lfast_tx](../../programs/lfast/lfast_tx.cham) | 15 | host: 11 | send 35, send, two ahead 71 | 1 allowed |  | 2 of 2 |
| [lin_node](../../programs/lin/lin_node.cham) | 68,648 | host: 18, 141; other device: 195 | send 6,375, send, two ahead 12,759, read 10,899 | 2 allowed, 1 broken |  | 3 of 3 |
| [lpc_host](../../programs/lpc/lpc_host.cham) | 14 | host: 11, 14 | send 127, send, two ahead 255, read 255 | 2 unknown |  | 3 of 3 |
| [maple_rx](../../programs/maple_bus/maple_rx.cham) | 13,506 | nobody | read 519 | 1 broken |  | 1 of 1 |
| [maple_tx](../../programs/maple_bus/maple_tx.cham) | 808 | host: 17 | send 1,583, send, two ahead 3,167 | 1 allowed |  | 2 of 2 |
| [mcs48_cpu_control](../../programs/mcs48/mcs48_cpu_control.cham) | 15 | another engine: 9, 15 | none |  |  |  |
| [mcs48_cpu_data](../../programs/mcs48/mcs48_cpu_data.cham) | 17 | host: 8; another engine: 14 | send 63, send, two ahead 127, read 127 | 2 unknown |  | 3 of 3 |
| [mcs48_rom_control](../../programs/mcs48/mcs48_rom_control.cham) | 10 | other device: 13, 16 | none |  | 9 to 16 |  |
| [mcs48_rom_data](../../programs/mcs48/mcs48_rom_data.cham) | 69 | another engine: 8 | none |  |  |  |
| [mdio_phy](../../programs/mdio/mdio_phy.cham) | 254 | host: 62; other device: 73, 77, 81, 84 | read 1,495 | 1 broken | 9 to 12 | 1 of 1 |
| [mdio_sta](../../programs/mdio/mdio_sta.cham) | 222 | host: 19, 43 | send 1,603, send, two ahead 3,207, read 3,207 | 2 allowed |  | 3 of 3 |
| [microwire_controller](../../programs/microwire/microwire_controller.cham) | 61 | host: 24, 44; other device: 55 | send 11, send, two ahead 135, read 159 | 3 allowed, 1 unknown | 13 to 16 | 8 of 8 |
| [microwire_eeprom](../../programs/microwire/microwire_eeprom.cham) | 32,532 | other device: 35, 46, 51, 108, 113, 142 | none |  | 9 to 1808 |  |
| [miller_rx](../../programs/miller/miller_rx.cham) | 712 | nobody | read 1,023 | 9 broken |  | 80 of 80 |
| [miller_tx](../../programs/miller/miller_tx.cham) | 532 | host: 18, 22, 39 | send 527, send, two ahead 2,899 | 1 allowed, 2 broken |  | 16 of 16 |
| [modbus_rx](../../programs/modbus/modbus_rx.cham) | 5,749 | nobody | send 2,011, send, two ahead 4,031, read 4,035 | 2 allowed, 3 broken |  | 0 of 4 |
| [modbus_tx](../../programs/modbus/modbus_tx.cham) | 6,519 | host: 14 | send 4,895, send, two ahead 9,791 | 1 allowed |  | 2 of 2 |
| [morse_rx](../../programs/morse/morse_rx.cham) | 462 | host: 44, 51 | read 1,279 | 2 broken |  | 0 of 4 |
| [morse_tx](../../programs/morse/morse_tx.cham) | 257 | host: 19 | send 47, send, two ahead 95 | 1 broken |  | 2 of 2 |
| [nes_console](../../programs/nes_gamepad/nes_console.cham) | 39 | host: 9 | send 7,019, send, two ahead 14,039, read 14,039 | 2 allowed |  | 3 of 3 |
| [nes_pad](../../programs/nes_gamepad/nes_pad.cham) | 12 | another engine: 12, 15, 16 | none |  | 9 to 12 |  |
| [onewire_controller](../../programs/onewire_link/onewire_controller.cham) | 339 | host: 18 | send 5,519, send, two ahead 11,039, read 11,039 | 1 allowed, 1 unknown |  | 3 of 3 |
| [onewire_device](../../programs/onewire_network/onewire_device.cham) | 79,727 | other device: 20, 137; host: 90 | read 1,911 | 1 broken | 9 to 612 | 1 of 1 |
| [ook_rx](../../programs/ook/ook_rx.cham) | 362 | nobody | read 1,079 | 3 broken |  | 8 of 8 |
| [ook_tx](../../programs/ook/ook_tx.cham) | 392 | host: 14 | send 359, send, two ahead 3,479 | 1 allowed, 1 broken |  | 7 of 7 |
| [ook_sensor](../../programs/ook_sensor/ook_sensor.cham) | 4,561 | host: 18; time or value from the data: 72, 83, 88 | send 275, send, two ahead 551 | 1 allowed |  | 0 of 2 |
| [parallel_clock](../../programs/parallel/parallel_clock.cham) | 5 | another engine: 8 | none |  |  |  |
| [parallel_rx](../../programs/parallel/parallel_rx.cham) | 16 | nobody | read 127 | 1 broken |  | 1 of 1 |
| [parallel_tx](../../programs/parallel/parallel_tx.cham) | 10 | host: 8 | send 127, send, two ahead 255 | 1 allowed |  | 2 of 2 |
| [ping_answer](../../programs/ping/ping_answer.cham) | 12,878 | nobody | none |  |  |  |
| [ping_send](../../programs/ping/ping_send.cham) | 65 | another engine: 19 | none |  |  |  |
| [pjdl_receive](../../programs/pjdl/pjdl_receive.cham) | 240 | host: 42, 43, 44, 67, 90, 97; other device: 75, 92 | send 95, send, two ahead 191, read 5,263 | 4 allowed, 5 broken | 101 to 23796 | 29 of 29 |
| [pjdl_send](../../programs/pjdl/pjdl_send.cham) | 202 | other device: 29, 64; time or value from the data: 38; host: 50 | send 387, send, two ahead 875, read 74,099 | 5 allowed, 1 broken |  | 19 of 19 |
| [pocsag_tx](../../programs/pocsag/pocsag_tx.cham) | 3,224 | host: 23, 46; lane: 106 | send 171, send, two ahead 347 | 2 allowed, 1 broken |  | 6 of 8 |
| [ps2_device](../../programs/ps2/ps2_device.cham) | 192 | other device: 32 | send 49,047, send, two ahead 98,099 | 1 unknown |  | 2 of 2 |
| [pwm_in](../../programs/pwm/pwm_in.cham) | 13 | nobody | read 87 | 1 broken |  | 1 of 1 |
| [pwm_out](../../programs/pwm/pwm_out.cham) | 16 | host: 9, 19; time or value from the data: 16, 20 | send 43, send, two ahead 95 | 2 allowed |  | 4 of 4 |
| [qi_rx](../../programs/qi/qi_rx.cham) | 1,090 | host: 58, 66 | read 3,407 | 2 broken |  | 4 of 4 |
| [qi_tx](../../programs/qi/qi_tx.cham) | 160 | host: 11, 33 | send 7,039, send, two ahead 14,079 | 1 broken, 1 unknown |  | 8 of 8 |
| [rc_encode_rx](../../programs/rc_encode/rc_encode_rx.cham) | 187 | host: 36 | read 4,343 | 1 broken |  | 1 of 1 |
| [rc_encode_tx](../../programs/rc_encode/rc_encode_tx.cham) | 312 | host: 13 | send 16,479, send, two ahead 32,959 | 1 allowed |  | 2 of 2 |
| [rgb_led](../../programs/rgb_led_spi/rgb_led.cham) | 222 | host: 20; another engine: 22, 24 | read 60,823 | 1 broken | 9 to 28 | 1 of 1 |
| [sae_j1850_vpw_rx](../../programs/sae_j1850_vpw/sae_j1850_vpw_rx.cham) | 45,630 | nobody | read 1,503 | 2 broken |  | 4 of 4 |
| [sae_j1850_vpw_tx](../../programs/sae_j1850_vpw/sae_j1850_vpw_tx.cham) | 22,351 | other device: 25, 97; host: 45 | send 63, send, two ahead 127, read 4,703 | 4 allowed, 1 broken | 13 to 532 | 18 of 18 |
| [sbus_rx](../../programs/sbus_futaba/sbus_rx.cham) | 24 | nobody | read 6,971 | 1 broken |  | 1 of 1 |
| [sbus_tx](../../programs/sbus_futaba/sbus_tx.cham) | 32 | host: 11 | send 3,899, send, two ahead 7,799 | 1 unknown |  | 2 of 2 |
| [sda2506](../../programs/sda2506/sda2506.cham) | 197 | host: 15 | send 1,807, send, two ahead 3,615, read 3,615 | 3 allowed |  | 6 of 6 |
| [sd_clock](../../programs/sdcard_sd/sd_host.cham) | 3 | nobody | none |  |  |  |
| [sd_host](../../programs/sdcard_sd/sd_host.cham) | 472 | host: 37 | send 7, send, two ahead 163, read 47 | 5 allowed |  | 13 of 13 |
| [sdq_device](../../programs/sdq/sdq_device.cham) | 650 | other device: 23, 68; host: 56 | read 32,039 | 1 broken | 65 to 8764 | 1 of 1 |
| [sdq_host](../../programs/sdq/sdq_host.cham) | 83 | host: 15 | send 36,599, send, two ahead 73,199, read 73,139 | 2 allowed, 1 unknown |  | 6 of 6 |
| [digit_select](../../programs/seven_segment/digit_select.cham) | 11 | another engine: 6, 8, 10, 12 | none |  |  |  |
| [segment_read](../../programs/seven_segment/segment_read.cham) | 11 | nobody | read 4,799 | 1 broken |  | 1 of 1 |
| [seven_segment](../../programs/seven_segment/seven_segment.cham) | 64 | nobody | none |  |  |  |
| [sig_analyser](../../programs/signature/sig_analyser.cham) | 35 | host: 49 | read 175 | 1 broken |  | 1 of 1 |
| [sig_stimulus](../../programs/signature/sig_stimulus.cham) | 29 | host: 10 | send 407, send, two ahead 815 | 1 allowed |  | 2 of 2 |
| [sle44xx_reader](../../programs/sle44xx/sle44xx_reader.cham) | 153 | host: 23, 28, 54 | send 747, send, two ahead 3,899, read 20,699 | 2 broken, 2 unknown |  | 8 of 11 |
| [spdif_rx](../../programs/spdif/spdif_rx.cham) | 11 | nobody | send 39, send, two ahead 79, read 79 | 2 allowed |  | 3 of 3 |
| [spi_controller](../../programs/spi_controller/spi_controller.cham) | 34 | host: 8, 13 | send 447, send, two ahead 895, read 895 | 1 allowed, 1 unknown |  | 3 of 3 |
| [spi_stream](../../programs/spi_controller/spi_stream.cham) | 39 | host: 8, 12, 16 | send 47, send, two ahead 479, read 863 | 1 allowed, 2 unknown |  | 8 of 8 |
| [spi_target](../../programs/spi_target/spi_target.cham) | 170 | other device: 9, 18, 21, 30; host: 13 | send 43, send, two ahead 87, read 415 | 2 broken | 9 to 32 | 3 of 3 |
| [spiflash](../../programs/spiflash/spiflash.cham) | 4,324 | other device: 9, 83, 86, 95, 97 | none |  | 9 to 64 |  |
| [spi_stream_mode1](../../programs/st25r39xx_spi/spi_stream_mode1.cham) | 39 | host: 12, 16, 20 | send 39, send, two ahead 387, read 699 | 1 allowed, 2 unknown |  | 8 of 8 |
| [st7735_write](../../programs/st7735/st7735_write.cham) | 25 | host: 13 | send 83, send, two ahead 167 | 1 unknown |  | 2 of 2 |
| [stepper_count](../../programs/stepper_motor/stepper_count.cham) | 10 | nobody | none |  |  |  |
| [stepper_drive](../../programs/stepper_motor/stepper_drive.cham) | 40 | host: 15; time or value from the data: 20, 24 | send 779, send, two ahead 1,559 | 1 allowed |  | 2 of 2 |
| [swd](../../programs/swd/swd.cham) | 332 | host: 21, 64, 70, 91, 100 | send 7, send, two ahead 23, read 267 | 4 broken, 4 unknown |  | 38 of 38 |
| [swim_host](../../programs/swim/swim_host.cham) | 13,607 | host: 30, 55, 72, 133, 232; other device: 126, 209, 216; time or value from the data: 244, 249, 255, 258 | send 59, send, two ahead 655, read 799 | 3 allowed, 4 unknown | 101 to 1884 | 24 of 29 |
| [t55xx_reader](../../programs/t55xx/t55xx_reader.cham) | 3,662 | host: 18, 28 | send 19, send, two ahead 371 | 3 allowed, 1 broken |  | 8 of 8 |
| [t55xx_tag](../../programs/t55xx/t55xx_tag.cham) | 1,746 | nobody | read 99 | 1 allowed, 5 broken |  | 2 of 36 |
| [tdm_controller](../../programs/tdm_audio/tdm_controller.cham) | 395 | host: 18, 35, 37, 46, 48 | send 1,875, send, two ahead 3,751, read 3,751 | 1 allowed, 4 broken |  | 11 of 11 |
| [tdm_target](../../programs/tdm_audio/tdm_target.cham) | 680 | host: 17, 36, 40, 45, 48, 51; other device: 24, 29, 34, 43 | send 39, send, two ahead 679, read 1,303 | 6 broken | 9 to 12 | 15 of 15 |
| [tlc5620_controller](../../programs/tlc5620/tlc5620_controller.cham) | 82 | host: 17 | send 823, send, two ahead 1,647 | 1 allowed |  | 2 of 2 |
| [tlc5620_dac](../../programs/tlc5620/tlc5620_dac.cham) | 99 | host: 49, 74, 80, 90, 93, 132, 139 | read 43 | 7 broken |  | 45 of 45 |
| [uart_break](../../programs/uart_break/uart_break.cham) | 1,538 | nobody | none |  |  |  |
| [uart_rx](../../programs/uart_rx/uart_rx.cham) | 23 | nobody | read 1,167 | 2 broken |  | 4 of 4 |
| [uart_tx](../../programs/uart_tx/uart_tx.cham) | 20 | host: 9 | send 599, send, two ahead 1,199 | 1 allowed |  | 2 of 2 |
| [usb_break_down](../../programs/usb_break/usb_break.cham) | 37,393 | another engine: 444; time or value from the data: 685 | none |  |  |  |
| [usb_break_reset](../../programs/usb_break/usb_break.cham) | 19 | nobody | none |  |  |  |
| [usb_break_up](../../programs/usb_break/usb_break.cham) | 1,957 | nobody | none |  |  |  |
| [usb_ls_packets](../../programs/usb_ls/usb_ls_packets.cham) | 34 | host: 21, 36; lane: 36 | send 27, send, two ahead 59 | 2 broken |  | 8 of 8 |
| [usb_ls_rx](../../programs/usb_ls/usb_ls_rx.cham) | 81 | nobody | read 47 | 2 allowed, 3 broken |  | 9 of 25 |
| [usb_ls_tx](../../programs/usb_ls/usb_ls_tx.cham) | 26 | host: 15, 21; lane: 21 | send 19, send, two ahead 51 | 2 broken |  | 7 of 7 |
| [usb_pd](../../programs/usb_power_delivery/usb_pd.cham) | 5,444 | host: 31, 279 | send 335, send, two ahead 1,039, read 1,063 | 2 allowed, 2 broken |  | 2 of 4 |
| [usb_ack](../../programs/usb_request/usb_ack.cham) | 13 | another engine: 12 | send 207, send, two ahead 415 | 1 broken |  | 2 of 2 |
| [usb_host_rx](../../programs/usb_request/usb_host_rx.cham) | 160 | nobody | read 59 | 2 allowed, 3 broken |  | 9 of 25 |
| [wiegand_controller](../../programs/wiegand/wiegand_controller.cham) | 55 | nobody | read 27 | 3 broken |  | 2 of 3 |
| [wiegand_reader](../../programs/wiegand/wiegand_reader.cham) | 5,592 | host: 21; time or value from the data: 29 | send 71, send, two ahead 18,707 | 2 allowed |  | 4 of 4 |
| [ws2812](../../programs/ws2812/ws2812.cham) | 161 | host: 14 | send 2,399, send, two ahead 4,799 | 1 broken |  | 2 of 2 |
| [ws2812_framebuffer](../../programs/ws2812/ws2812_framebuffer.cham) | 397 | nobody | none |  |  |  |
| [xy2_100_rx](../../programs/xy2_100/xy2_100_rx.cham) | 91 | host: 27 | read 703 | 1 broken |  | 1 of 1 |
| [xy2_100_tx](../../programs/xy2_100/xy2_100_tx.cham) | 90 | host: 26 | send 595, send, two ahead 1,195 | 1 allowed |  | 0 of 2 |
| [z80_control](../../programs/z80/z80_control.cham) | 10 | host: 10 | send 107, send, two ahead 215 | 1 allowed |  | 2 of 2 |
| [z80_data](../../programs/z80/z80_data.cham) | 24 | another engine: 12, 16 | send 31, send, two ahead 63, read 63 | 2 broken |  | 3 of 3 |
<!-- end -->
