# A stock GDB. The "program" it debugs is what one Linux types to another.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(char *) 0x0a72 if ((char *) $pc)[1] == 'm'\n
rwatch *(char *) 0x0a72 if ((char *) $pc)[1] == 'm'
echo (gdb) continue\n
continue
echo (gdb) x/s $pc\n
x/s $pc
echo (gdb) set var ((char *) $pc)[0] = 'l'\n
set var ((char *) $pc)[0] = 'l'
echo (gdb) set var ((char *) $pc)[1] = 's'\n
set var ((char *) $pc)[1] = 's'
echo (gdb) set var ((char *) $pc)[5] = 'l'\n
set var ((char *) $pc)[5] = 'l'
echo (gdb) stepi 2\n
stepi 2
echo (gdb) x/s $pc - 2\n
x/s $pc - 2
detach
quit
