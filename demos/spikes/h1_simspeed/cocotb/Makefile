# G5 spike: cocotb + Verilator speed on the chip top. make SIM=verilator
SIM ?= verilator
TOPLEVEL_LANG = verilog
ROOT = $(PWD)/../../../..
VERILOG_SOURCES = $(ROOT)/src/chameleon.v \
  $(ROOT)/test/sram_model/RM_IHPSG13_1P_1024x32_c2_bm_bist.v \
  $(ROOT)/test/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v
COMPILE_ARGS += -DFUNCTIONAL -DSIM
EXTRA_ARGS += --no-timing -O3 --x-assign fast --x-initial fast -Wno-fatal -Wno-lint -Wno-style
TOPLEVEL = tt_um_vignesh_nagarajan_vn_chameleon
COCOTB_TEST_MODULES = speed_test
SIM_BUILD = $(HOME)/g5work/cocotb_build_$(SIM)
include $(shell cocotb-config --makefiles)/Makefile.sim
