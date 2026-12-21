# cocotb run of the H1 host side against the chip RTL, through its pins.
# Reuses the chip testbench (test/tb.v) and the SRAM model without changing
# test/Makefile, which other workstreams own.
#   make -C demos/usb/sim
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
REPO = $(abspath $(CURDIR)/../../..)
SRC_DIR = $(REPO)/src
VERILOG_SOURCES = $(REPO)/test/sram_model/RM_IHPSG13_1P_1024x32_c2_bm_bist.v \
  $(REPO)/test/sram_model/RM_IHPSG13_1P_core_behavioral_bm_bist.v \
  $(SRC_DIR)/chameleon.v $(SRC_DIR)/sram_bb.v $(REPO)/test/tb.v
COMPILE_ARGS += -DFUNCTIONAL -DSIM -I$(SRC_DIR)
SIM_BUILD = sim_build
TOPLEVEL = tb
COCOTB_TEST_MODULES ?= test_usb_host_chip,test_usb_device_chip
export PYTHONPATH := $(REPO)/test:$(REPO)/tools:$(REPO)/demos/usb:$(PYTHONPATH)
ifneq ($(MAKECMDGOALS),fast)
include $(shell cocotb-config --makefiles)/Makefile.sim
endif

.PHONY: fast
fast: obj_dir/Vchip

obj_dir/Vchip: fast.cpp $(filter-out %/tb.v,$(VERILOG_SOURCES))
	verilator --cc --exe --build -j 4 --prefix Vchip \
	  --top-module tt_um_vignesh_nagarajan_vn_chameleon \
	  --no-timing -Wno-fatal -DFUNCTIONAL -DSIM -DSYNTHESIS \
	  -CFLAGS "-O3 -march=native" $^
