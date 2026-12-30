# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = chameleon.v sram_bb.v

# Behavioural model of the IHP SRAM macro (RTL and gate level simulation).
# SIM also skips the macro's blackbox declaration in src/sram_bb.v.
SRAM_MODEL = $(PWD)/sram_model/RM_IHPSG13_1P_1024x32_c2_bm_bist.v $(PWD)/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
VERILOG_SOURCES += $(SRAM_MODEL)
COMPILE_ARGS += -DFUNCTIONAL -DSIM

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
# Cell models for the PDK in $(PDK) (ihp-sg13cmos5l or ihp-sg13g2), e.g. sg13cmos5l_stdcell.v
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
# Newer PDK versions ship the UDP (user-defined primitive) models in a separate file
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test,test_uart_rx_chip,test_spi_controller_chip,test_spi_target_chip,test_i2c_controller_chip,test_i2c_target_chip,test_crossbar_chip,test_crossbar_sweep_chip,test_lane_chip,test_lane_matrix_chip,test_usb_chip,test_can_chip,test_can_rx_chip,test_can_node_chip,test_ws2812_chip,test_concurrent_chip,test_jtag_chip,test_ps2_chip,test_swd_chip,test_sniff_chip,test_i2c_break_chip,test_uart_break_chip,test_usb_break_chip,test_capture_replay_chip,test_mem_chip,test_calls_chip,test_eth10_chip,test_eth10_rx_chip,test_ping_chip,test_host_chip,test_tables_chip,test_bringup,test_demoboard_chip,test_indep_can_chip,test_indep_ping_chip,test_indep_eth10_chip,test_indep_i2c_target_chip,test_indep_i2c_controller_chip,test_indep_swd_chip,test_indep_ps2_chip,test_indep_spi_target_chip,test_indep_jtag_chip,test_indep_uart_chip,test_indep_spi_controller_chip,test_indep_can_tx_chip,test_indep_capture_replay_chip,test_indep_ws2812_chip,test_indep_usb_chip

# Sealed-list protocols (docs/prereg.md), in list order, same format. They run
# at RTL with the others. At gate level they run in blind.yaml, one job per
# module, because the gds workflow runs its tests in series and has 6 hours.
BLIND_TEST_MODULES = test_sda2506_chip,test_cec_chip,test_qi_chip,test_rc_encode_chip,test_morse_chip,test_em4305_chip,test_microwire_chip,test_onewire_link_chip,test_tlc5620_chip,test_ir_nec_chip,test_i2s_chip,test_mdio_chip,test_dmx512_chip,test_cjtag_chip,test_tdm_audio_chip,test_sdcard_sd_chip,test_caliper_chip,test_modbus_chip,test_lin_chip,test_sdq_chip,test_ir_rc5_chip,test_wiegand_chip,test_am230x_chip,test_swim_chip,test_dcf77_chip,test_t55xx_chip,test_ir_sirc_chip,test_pjdl_chip,test_sle44xx_chip,test_sae_j1850_vpw_chip,test_dsi_chip,test_dali_chip,test_avr_pdi_chip,test_usb_power_delivery_chip,test_ir_rc6_chip,test_aud_chip,test_em4100_chip

# Protocols of the public draw (docs/draw), in drawn order, same format. They
# run at RTL with the others and at gate level in draw.yaml.
DRAW_TEST_MODULES = test_draw_links_chip,test_amulet_ascii_chip,test_eeprom24xx_chip,test_stepper_motor_chip,test_onewire_network_chip,test_seven_segment_chip,test_maple_bus_chip,test_mcs48_chip,test_parallel_chip,test_jtag_stm32_chip,test_pan1321_chip,test_ds28ea00_chip,test_rgb_led_spi_chip,test_spiflash_chip,test_enc28j60_chip,test_avr_isp_chip,test_miller_chip,test_lfast_chip,test_x2444m_chip,test_hdcp_chip,test_sipi_chip,test_nes_gamepad_chip,test_adns5020_chip,test_cc1101_chip,test_sbus_futaba_chip,test_ook_chip,test_mlx90614_chip,test_ook_oregon_chip,test_mxc6225xu_chip,test_rfm12_chip,test_signature_chip,test_st25r39xx_spi_chip,test_spdif_chip,test_cfp_chip,test_arm_tpiu_chip,test_usb_request_chip,test_flexray_chip,test_ds243x_chip,test_nrf24l01_chip,test_ieee488_chip,test_ds2408_chip,test_ac97_chip,test_ltc26x7_chip,test_arm_etmv3_chip,test_xy2_100_chip,test_ade77xx_chip,test_ssi32_chip,test_eeprom93xx_chip,test_ad79x0_chip,test_arm_itm_chip,test_ad5626_chip,test_edid_chip,test_ds1307_chip,test_rtc8564_chip,test_atsha204a_chip,test_z80_chip,test_nunchuk_chip,test_jtag_ejtag_chip,test_pwm_chip,test_nrf905_chip,test_pca9571_chip,test_pjon_chip,test_st7735_chip,test_max7219_chip,test_adf435x_chip,test_xfp_chip,test_ltc242x_chip,test_midi_chip,test_adxl345_chip,test_sdcard_spi_chip,test_graycode_chip,test_lm75_chip,test_mrf24j40_chip,test_tca6408a_chip,test_lpc_chip,test_ir_irmp_chip
comma := ,
ifneq ($(GATES),yes)
ifneq ($(strip $(BLIND_TEST_MODULES)),)
COCOTB_TEST_MODULES := $(COCOTB_TEST_MODULES)$(comma)$(strip $(BLIND_TEST_MODULES))
endif
ifneq ($(strip $(DRAW_TEST_MODULES)),)
COCOTB_TEST_MODULES := $(COCOTB_TEST_MODULES)$(comma)$(strip $(DRAW_TEST_MODULES))
endif
else
# The gds workflow runs its gate-level tests in series, records their waves and
# is stopped after 6 hours. It gets the modules of the frozen commit (2 hours).
# gates.yaml names one test for each job and so runs every test, later ones too.
COCOTB_TEST_MODULES := test,test_uart_rx_chip,test_spi_controller_chip,test_spi_target_chip,test_i2c_controller_chip,test_i2c_target_chip,test_crossbar_chip,test_crossbar_sweep_chip,test_lane_chip,test_lane_matrix_chip,test_usb_chip,test_can_chip,test_ws2812_chip,test_concurrent_chip,test_jtag_chip,test_ps2_chip,test_swd_chip,test_sniff_chip,test_capture_replay_chip,test_mem_chip,test_eth10_chip,test_eth10_rx_chip,test_host_chip,test_tables_chip,test_bringup,test_demoboard_chip
endif

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim
