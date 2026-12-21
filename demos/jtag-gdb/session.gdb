# The H2 GDB session: load a C program into Hazard3 through Chameleon's JTAG,
# break twice, look at the stack, single-step, continue.
set pagination off
set trace-commands on
set confirm off
set remotetimeout 120
set architecture riscv:rv32
target extended-remote 127.0.0.1:3333
load
break report
continue
print value
backtrace
continue
print value
next
print counter
stepi
info registers pc
continue
print value
print counter
detach
