# A stock GDB. The "program" it debugs is what a keyboard sends to a computer.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(char *) 0x28\n
rwatch *(char *) 0x28
echo (gdb) continue\n
continue
echo (gdb) x/8xb $pc\n
x/8xb $pc
echo (gdb) set var ((char *) $pc)[0] = 1\n
set var ((char *) $pc)[0] = 1
echo (gdb) set var ((char *) $pc)[2] = 6\n
set var ((char *) $pc)[2] = 6
echo (gdb) x/8xb $pc\n
x/8xb $pc
detach
quit
