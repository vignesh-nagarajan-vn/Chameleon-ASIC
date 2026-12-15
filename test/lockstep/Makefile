# Lockstep harness: RTL engine block against the Python golden model.
# Run through scripts/lockstep.sh, which generates gen/engine_block.v first.
# Knobs (environment): LOCKSTEP_SEED, LOCKSTEP_PROGRAMS, LOCKSTEP_CLOCKS.

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SIM_BUILD = sim_build
COMPILE_ARGS += -g2012
VERILOG_SOURCES = $(PWD)/gen/engine_block.v $(PWD)/lockstep_tb.v
TOPLEVEL = lockstep_tb
COCOTB_TEST_MODULES = test_lockstep
export PYTHONPATH := $(PWD)/../../tools:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim
