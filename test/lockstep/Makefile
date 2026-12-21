# Lockstep harness: RTL engine block against the Python golden model.
# Run through scripts/lockstep.sh, which generates gen/engine_block.v first.
# Knobs (environment): LOCKSTEP_SEED, LOCKSTEP_PROGRAMS, LOCKSTEP_CLOCKS.

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SIM_BUILD = sim_build
COMPILE_ARGS += -g2012
# LOCKSTEP_TOP=core runs the engine core (block plus RTL lanes) instead.
ifeq ($(LOCKSTEP_TOP),core)
SIM_BUILD = sim_build_core
VERILOG_SOURCES = $(PWD)/gen/engine_core.v $(PWD)/lockstep_core_tb.v
TOPLEVEL = lockstep_core_tb
else
VERILOG_SOURCES = $(PWD)/gen/engine_block.v $(PWD)/lockstep_tb.v
TOPLEVEL = lockstep_tb
endif
COCOTB_TEST_MODULES ?= test_lockstep
export PYTHONPATH := $(PWD)/../../tools:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim
