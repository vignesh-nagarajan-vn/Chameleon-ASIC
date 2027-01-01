# Measured on the RTL

One deadline of each program, through the pins of the chip top in simulation, written by [page.py](page.py). The programs that the front page of the repository names come first, then the others in the order of a hash. The rules are in [rules.md](rules.md#6-measured-on-the-rtl).

- **take1, take2, give2:** the next word, the second next word, or a word to read.
- **Last clock that is on time:** counted from the moment at which the program took or gave the word before. One clock later the thing in the last column happens.
- **Later:** the deadline held, and there was room to spare.

<!-- rtl_table -->
| Program | Result | Deadline | Last clock that is on time | One clock later |
|---|---|---|---|---|
| [uart_tx](../../programs/uart_tx/uart_tx.cham) | right | line 9 to 9, take1 | 679 | one tick later, seen at the pads |
| [uart_rx](../../programs/uart_rx/uart_rx.cham) | right | line 15 to 15, give2 | 25,191 | one tick later, seen at the FIFO level |
| [lane_uart_tx](../../programs/lane_uart/lane_uart_tx.cham) | right | line 10 to 10, take1 | 639 | one tick later, seen at the FIFO level |
| [lane_uart_rx](../../programs/lane_uart/lane_uart_rx.cham) | not measured: needs a lane |  |  |  |
| [usb_ls_tx](../../programs/usb_ls/usb_ls_tx.cham) | right | line 21 to 15, take1 | 6,399 | one tick later, seen at the FIFO level |
| [usb_ls_rx](../../programs/usb_ls/usb_ls_rx.cham) | not measured: needs a lane |  |  |  |
| [usb_ls_packets](../../programs/usb_ls/usb_ls_packets.cham) | right | line 21 to 21, take1 | 7,359 | one tick later, seen at the FIFO level |
| [usb_pd](../../programs/usb_power_delivery/usb_pd.cham) | not measured: needs a lane |  |  |  |
| [i2c_controller](../../programs/i2c_controller/i2c_controller.cham) | right | line 8 to 8, take1 | 43,839 | one tick later, seen at the FIFO level |
| [i2c_transfer](../../programs/i2c_controller/i2c_transfer.cham) | right | line 12 to 12, take1 | 947 | one tick later, seen at the pads |
| [i2c_target](../../programs/i2c_target/i2c_target.cham) | right | line 66 to 63, give2 | 367 | branches, seen at the pads |
| [i2c_break](../../programs/i2c_break/i2c_break.cham) | not measured: no run from the start of the program found |  |  |  |
| [uart_break](../../programs/uart_break/uart_break.cham) | not measured: no deadline |  |  |  |
| [usb_break_up](../../programs/usb_break/usb_break.cham) | not measured: no deadline |  |  |  |
| [usb_break_down](../../programs/usb_break/usb_break.cham) | not measured: no deadline |  |  |  |
| [usb_break_reset](../../programs/usb_break/usb_break.cham) | not measured: no deadline |  |  |  |
| [jtag](../../programs/jtag/jtag.cham) | right | line 14 to 14, take1 | 1,023 | one tick later, seen at the pads |
| [eth10_tx](../../programs/10base_t/eth10_tx.cham) | later | line 35 to 20, take1 | 4,187 | branches, seen at the FIFO level |
| [eth10_rx](../../programs/10base_t/eth10_rx.cham) | not measured: needs a lane |  |  |  |
| [ping_answer](../../programs/ping/ping_answer.cham) | not measured: no deadline |  |  |  |
| [ping_send](../../programs/ping/ping_send.cham) | not measured: no deadline |  |  |  |
| [mdio_sta](../../programs/mdio/mdio_sta.cham) | right | line 43 to 43, give2 | 3,207 | one tick later, seen at the pads |
| [spi_controller](../../programs/spi_controller/spi_controller.cham) | right | line 13 to 13, give2 | 895 | one tick later, seen at the pads |
| [ac97_codec](../../programs/ac97/ac97_codec.cham) | right | line 34 to 34, give2 | 43,031 | loses, seen at the RX_OVERFLOW |
| [st7735_write](../../programs/st7735/st7735_write.cham) | right | line 13 to 13, take1 | 671 | one tick later, seen at the pads |
| [qi_tx](../../programs/qi/qi_tx.cham) | right | line 11 to 11, take1 | 25,791 | one tick later, seen at the pads |
| [modbus_tx](../../programs/modbus/modbus_tx.cham) | right | line 14 to 14, take1 | 4,895 | one tick later, seen at the pads |
| [pdi_target](../../programs/avr_pdi/pdi_target.cham) | right | line 33 to 31, take1 | 6,319 | branches, seen at the FIFO level |
| [caliper](../../programs/caliper/caliper.cham) | right | line 18 to 34, take1 | 2,599 | misses, seen at the pads and FIFO level |
| [samsung_rx](../../programs/ir_irmp/samsung_rx.cham) | later | line 112 to 112, give2 | 9,771 | loses, seen at the RX_OVERFLOW |
| [can_node_tx](../../programs/can/can_node_tx.cham) | not measured: no run from the start of the program found |  |  |  |
| [em4305_tag](../../programs/em4305/em4305_tag.cham) | not measured: the run is too long with a DIV at which the wait can be seen |  |  |  |
| [dali_gear](../../programs/dali/dali_gear.cham) | right | line 59 to 59, give2 | 33,923 | loses, seen at the RX_OVERFLOW |
| [mcs48_cpu_data](../../programs/mcs48/mcs48_cpu_data.cham) | right | line 8 to 8, take1 | 767 | one tick later, seen at the pads |
| [dsi_controller](../../programs/dsi/dsi_controller.cham) | right | line 14 to 14, take1 | 13,559 | one tick later, seen at the pads |
| [cjtag_target](../../programs/cjtag/cjtag_target.cham) | not measured: no deadline |  |  |  |
| [spiflash](../../programs/spiflash/spiflash.cham) | not measured: no deadline |  |  |  |
| [onewire_controller](../../programs/onewire_link/onewire_controller.cham) | right | line 18 to 18, take1 | 5,519 | one tick later, seen at the pads |
| [pocsag_tx](../../programs/pocsag/pocsag_tx.cham) | not measured: needs a lane |  |  |  |
| [i2s_controller](../../programs/i2s/i2s_controller.cham) | right | line 16 to 19, take1 | 771 | one tick later, seen at the pads |
| [sae_j1850_vpw_rx](../../programs/sae_j1850_vpw/sae_j1850_vpw_rx.cham) | not measured: the run is too long with a DIV at which the wait can be seen |  |  |  |
| [mdio_phy](../../programs/mdio/mdio_phy.cham) | right | line 62 to 62, give2 | 1,495 | loses, seen at the RX_OVERFLOW |
| [rc5_tx](../../programs/ir_rc5/rc5_tx.cham) | right | line 16 to 16, take1 | 8,715 | one tick later, seen at the pads |
| [ps2_device](../../programs/ps2/ps2_device.cham) | right | line 16 to 16, take1 | 69,975 | one tick later, seen at the FIFO level |
| [lpc_host](../../programs/lpc/lpc_host.cham) | right | line 14 to 14, give2 | 1,023 | one tick later, seen at the pads |
| [pjdl_send](../../programs/pjdl/pjdl_send.cham) | right | line 26 to 50, take1 | 94,475 | one tick later, seen at the pads |
| [cec_rx](../../programs/cec/cec_rx.cham) | right | line 63 to 54, give2 | 5,255 | branches, seen at the pads and FIFO level |
| [ac97_controller](../../programs/ac97/ac97_controller.cham) | right | line 26 to 26, give2 | 11,279 | loses, seen at the RX_OVERFLOW |
| [qi_rx](../../programs/qi/qi_rx.cham) | right | line 58 to 58, give2 | 22,359 | loses, seen at the RX_OVERFLOW |
| [mcs48_rom_control](../../programs/mcs48/mcs48_rom_control.cham) | not measured: no deadline |  |  |  |
| [lfast_tx](../../programs/lfast/lfast_tx.cham) | right | line 11 to 11, take1 | 2,879 | one tick later, seen at the FIFO level |
| [ax25_tx](../../programs/ax25/ax25_tx.cham) | right | line 20 to 38, take1 | 5,119 | one tick later, seen at the FIFO level |
| [cec_tx](../../programs/cec/cec_tx.cham) | right | line 12 to 48, take1 | 10,799 | one tick later, seen at the pads |
| [sle44xx_reader](../../programs/sle44xx/sle44xx_reader.cham) | right | line 54 to 54, give2 | 20,699 | one tick later, seen at the pads |
| [tdm_controller](../../programs/tdm_audio/tdm_controller.cham) | right | line 48 to 37, give2 | 3,751 | loses, seen at the RX_OVERFLOW |
| [spdif_rx](../../programs/spdif/spdif_rx.cham) | not measured: needs a lane |  |  |  |
| [nec_tx](../../programs/ir_nec/nec_tx.cham) | right | line 14 to 14, take1 | 12,959 | one tick later, seen at the pads |
| [dali_controller](../../programs/dali/dali_controller.cham) | right | line 28 to 28, take1 | 26,699 | one tick later, seen at the pads |
| [ad79x0_adc](../../programs/ad79x0/ad79x0_adc.cham) | right | line 11 to 11, take1 | 671 | one tick later, seen at the pads |
| [morse_tx](../../programs/morse/morse_tx.cham) | right | line 19 to 19, take1 | 707 | one tick later, seen at the pads |
| [am230x_host](../../programs/am230x/am230x_host.cham) | right | line 44 to 25, give2 | 1,679 | branches, seen at the pads |
| [sdq_host](../../programs/sdq/sdq_host.cham) | right | line 15 to 15, take1 | 36,599 | one tick later, seen at the pads |
| [i2s_target](../../programs/i2s/i2s_target.cham) | right | line 36 to 27, give2 | 239 | loses, seen at the RX_OVERFLOW |
| [dmx512_rx](../../programs/dmx512/dmx512_rx.cham) | right | line 34 to 34, give2 | 5,039 | loses, seen at the RX_OVERFLOW |
| [z80_data](../../programs/z80/z80_data.cham) | right | line 23 to 23, give2 | 5,119 | one tick later, seen at the FIFO level |
| [spi_3wire](../../programs/adns5020/spi_3wire.cham) | right | line 31 to 31, give2 | 1,799 | one tick later, seen at the pads |
| [t55xx_tag](../../programs/t55xx/t55xx_tag.cham) | not measured: no run from the start of the program found |  |  |  |
| [parallel_rx](../../programs/parallel/parallel_rx.cham) | right | line 8 to 8, give2 | 10,239 | one tick later, seen at the FIFO level |
| [ad5626_dac](../../programs/ad5626/ad5626_dac.cham) | right | line 10 to 10, take1 | 959 | one tick later, seen at the pads |
| [dcf77_receiver](../../programs/dcf77/dcf77_receiver.cham) | not measured: the run is too long with a DIV at which the wait can be seen |  |  |  |
| [pjdl_receive](../../programs/pjdl/pjdl_receive.cham) | right | line 67 to 67, give2 | 34,903 | loses, seen at the RX_OVERFLOW |
| [dcf77_source](../../programs/dcf77/dcf77_source.cham) | right | line 19 to 23, take1 | 31,011 | one tick later, seen at the pads |
| [ir_rc6_rx](../../programs/ir_rc6/ir_rc6_rx.cham) | not measured: the run is too long with a DIV at which the wait can be seen |  |  |  |
| [spi_stream](../../programs/spi_controller/spi_stream.cham) | right | line 16 to 16, give2 | 1,295 | one tick later, seen at the pads |
| [onewire_device](../../programs/onewire_network/onewire_device.cham) | right | line 90 to 90, give2 | 1,911 | loses, seen at the RX_OVERFLOW |
| [microwire_eeprom](../../programs/microwire/microwire_eeprom.cham) | not measured: no deadline |  |  |  |
| [miller_tx](../../programs/miller/miller_tx.cham) | right | line 22 to 18, take1 | 2,371 | one tick later, seen at the pads |
| [caliper_reader](../../programs/caliper/caliper_reader.cham) | right | line 35 to 35, give2 | 2,627 | loses, seen at the RX_OVERFLOW |
| [ook_tx](../../programs/ook/ook_tx.cham) | right | line 10 to 14, take1 | 359 | one tick later, seen at the pads |
| [lfast_rx](../../programs/lfast/lfast_rx.cham) | not measured: needs a lane |  |  |  |
| [capture](../../programs/capture_replay/capture.cham) | not measured: no deadline |  |  |  |
| [rc_encode_tx](../../programs/rc_encode/rc_encode_tx.cham) | right | line 13 to 13, take1 | 16,479 | one tick later, seen at the pads |
| [em4305_carrier](../../programs/em4305/em4305_carrier.cham) | not measured: no deadline |  |  |  |
| [usb_host_rx](../../programs/usb_request/usb_host_rx.cham) | not measured: needs a lane |  |  |  |
| [seven_segment](../../programs/seven_segment/seven_segment.cham) | not measured: no deadline |  |  |  |
| [tlc5620_dac](../../programs/tlc5620/tlc5620_dac.cham) | right | line 49 to 49, give2 | 335 | loses, seen at the RX_OVERFLOW |
| [gpib_take](../../programs/ieee488/gpib_take.cham) | right | line 10 to 10, give2 | 3,199 | one tick later, seen at the FIFO level |
| [sae_j1850_vpw_tx](../../programs/sae_j1850_vpw/sae_j1850_vpw_tx.cham) | right | line 16 to 16, take1 | 94,079 | one tick later, seen at the FIFO level |
| [rc_encode_rx](../../programs/rc_encode/rc_encode_rx.cham) | right | line 36 to 36, give2 | 4,343 | loses, seen at the RX_OVERFLOW |
| [sbus_tx](../../programs/sbus_futaba/sbus_tx.cham) | right | line 11 to 11, take1 | 3,899 | one tick later, seen at the pads |
| [gpib_acceptor](../../programs/ieee488/gpib_acceptor.cham) | not measured: no deadline |  |  |  |
| [mcs48_rom_data](../../programs/mcs48/mcs48_rom_data.cham) | not measured: no deadline |  |  |  |
| [morse_rx](../../programs/morse/morse_rx.cham) | later | line 44 to 44, give2 | 1,847 | loses, seen at the RX_OVERFLOW |
| [sdq_device](../../programs/sdq/sdq_device.cham) | right | line 56 to 56, give2 | 32,039 | loses, seen at the RX_OVERFLOW |
| [sbus_rx](../../programs/sbus_futaba/sbus_rx.cham) | right | line 14 to 14, give2 | 59,795 | one tick later, seen at the FIFO level |
| [microwire_controller](../../programs/microwire/microwire_controller.cham) | right | line 44 to 44, give2 | 319 | one tick later, seen at the pads |
<!-- end -->
