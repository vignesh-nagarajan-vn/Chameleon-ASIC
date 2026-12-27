/* 64 KiB of RAM at 0x0. The bench loads the program and looks for `result`. */
MEMORY { RAM (rwx) : ORIGIN = 0x00000000, LENGTH = 64K }
ENTRY(_start)
SECTIONS {
  .text : { *(.text.start) *(.text*) *(.rodata*) *(.srodata*) } > RAM
  .data : ALIGN(4) { __data_start = .; *(.data*) *(.sdata*) } > RAM
  .bss  : ALIGN(4) { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM
  __stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
