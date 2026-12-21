# Builds counter.elf for Hazard3 (RV32IMC) at 0x0. CROSS can be any RISC-V
# GCC prefix that targets rv32 (riscv64-unknown-elf- does with -march/-mabi).
CROSS ?= riscv64-unknown-elf-
OUT ?= .
CFLAGS = -march=rv32imc_zicsr -mabi=ilp32 -O1 -g -ffreestanding -nostdlib

$(OUT)/counter.elf: start.S counter.c link.ld
	$(CROSS)gcc $(CFLAGS) -T link.ld -Wl,--no-warn-rwx-segments start.S counter.c -o $@
