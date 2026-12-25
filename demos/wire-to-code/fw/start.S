# Reset entry: start the cycle counter, set the stack, clear .bss, run main.
    .section .text.start
    .globl _start
_start:
    csrw mcountinhibit, zero    # let the cycle counter run, i2c_delay needs it
    la   sp, __stack_top
    la   t0, __bss_start
    la   t1, __bss_end
1:  bgeu t0, t1, 2f
    sw   zero, 0(t0)
    addi t0, t0, 4
    j    1b
2:  call main
3:  j    3b
