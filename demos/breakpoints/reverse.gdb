# A stock GDB. A limit in the EEPROM is wrong, and nobody saw it happen. GDB
# stops Linux's next read of it, and goes back on the wire to the write that
# did it. It stops the bus twice more to give Linux the right value.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(char *) 0x500020 if *(char *) 0x500020 != '8'\n
rwatch *(char *) 0x500020 if *(char *) 0x500020 != '8'
echo (gdb) continue\n
continue
echo (gdb) monitor here\n
monitor here
echo \n(gdb) delete\n
delete
echo (gdb) watch *(char *) 0x500020\n
watch *(char *) 0x500020
echo (gdb) reverse-continue, who wrote it?\n
reverse-continue
echo (gdb) monitor here\n
monitor here
echo \n(gdb) monitor trace\n
monitor trace
echo \n(gdb) delete\n
delete
echo (gdb) continue\n
continue
echo (gdb) set var *(char *) 0x500020 = '8'\n
set var *(char *) 0x500020 = '8'
echo (gdb) stepi\n
stepi
echo (gdb) set var *(char *) 0x500021 = '0'\n
set var *(char *) 0x500021 = '0'
detach
quit
