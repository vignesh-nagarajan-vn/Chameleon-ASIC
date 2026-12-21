set arch riscv:rv32
set confirm off
set pagination off
target extended-remote localhost:3333
monitor reset halt
load
# load sets pc to _start, which skips init.S (stack); reset again, memory stays
monitor reset halt
break tick
continue
print counter
continue
print counter
info registers pc sp ra
backtrace
stepi
x/2i $pc
delete
monitor resume
detach
