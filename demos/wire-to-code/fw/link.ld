/* 16 KiB of RAM at 0x0 (demos/jtag-gdb/rtl/ahb_ram.v). The debugger loads it. */
MEMORY { RAM (rwx) : ORIGIN = 0x00000000, LENGTH = 16K }
ENTRY(_start)
SECTIONS {
  .text : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > RAM
  .data : ALIGN(4) { __data_start = .; *(.data*) *(.sdata*) } > RAM
  .bss  : ALIGN(4) { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM
  __stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
