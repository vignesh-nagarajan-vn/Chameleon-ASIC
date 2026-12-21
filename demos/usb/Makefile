# H1 in one command each. Run from the repo root as make -C demos/usb <target>.
#   test        link layer, bridge and enumeration in Python (about 1 s)
#   sim         host side and USB device on the chip RTL, cocotb (about 6 min)
#   linux       Linux in QEMU enumerates the reference keyboard (about 1 min)
#   linux-chip  Linux in QEMU enumerates the chip RTL (about 25 min)
#   figure      the IN transaction figure from a fresh device run (about 3 min)
REPO := $(abspath $(CURDIR)/../..)
WIRE ?= $(CURDIR)/sim/wire.json

.PHONY: test sim linux linux-chip figure

test:
	cd $(REPO) && python3 -m pytest -q demos/usb/tests

sim:
	$(MAKE) -C sim

linux:
	qemu/run.sh

linux-chip:
	BUS=chip qemu/run.sh

figure:
	H1_WIRE=$(WIRE) $(MAKE) -C sim COCOTB_TEST_MODULES=test_usb_device_chip \
	  COCOTB_TEST_FILTER=chip_enumerates SIM_BUILD=sim_build_fig
	python3 figures/wire_svg.py $(WIRE) figures/in-transaction.svg
