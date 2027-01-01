/* 64 KiB of RAM at 0x0. The bench loads the program and looks for `result`. */
MEMORY { RAM (rwx) : ORIGIN = 0x00000000, LENGTH = 64K }
ENTRY(_start)
SECTIONS {
  /* GDB takes code near address 0 for code that the linker has thrown away */
  .start : { *(.text.start) } > RAM
  .text 0x800 : { *(.text*) *(.rodata*) *(.srodata*) } > RAM
  .data : ALIGN(4) { __data_start = .; *(.data*) *(.sdata*) } > RAM
  .bss  : ALIGN(4) { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > RAM

  /* The threads' stacks, and above them the one of main(). The debugger keeps what lies
     between the stack pointer and __stack_top at each stop, so this is at the end. */
  __stack_top = ORIGIN(RAM) + LENGTH(RAM);
  .stacks __stack_top - 1024 - SIZEOF(.stacks) (NOLOAD) : { *(.stacks*) } > RAM
}
