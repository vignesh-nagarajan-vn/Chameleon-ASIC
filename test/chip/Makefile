# Chip core end to end: SPI host, register map, engine block and the IHP SRAM
# macro's own behavioral model from the PDK. Run through scripts/chip.sh,
# which generates gen/chip.v first.

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SIM_BUILD = sim_build
SRAM_DIR = $(PDK_ROOT)/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog
COMPILE_ARGS += -g2012 -DFUNCTIONAL -DSIM
VERILOG_SOURCES = $(PWD)/gen/chip.v $(PWD)/chip_tb.v \
  $(SRAM_DIR)/RM_IHPSG13_1P_1024x32_c2_bm_bist.v \
  $(SRAM_DIR)/RM_IHPSG13_1P_core_behavioral_bm_bist.v
TOPLEVEL = chip_tb
COCOTB_TEST_MODULES = test_chip
export PYTHONPATH := $(PWD)/../../tools:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim
