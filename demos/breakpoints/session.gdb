# A stock GDB. The "program" it debugs is an I2C bus.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(unsigned char *) 0x480000\n
rwatch *(unsigned char *) 0x480000
echo (gdb) continue\n
continue
echo (gdb) print the byte on the wire: \n
print *(unsigned char *) 0x480000
echo (gdb) set var *(unsigned char *) 0x480000 = 91\n
set var *(unsigned char *) 0x480000 = 91
echo (gdb) stepi, one byte further\n
stepi
info registers eip
delete
echo \n(gdb) watch *(unsigned char *) 0x500005\n
watch *(unsigned char *) 0x500005
echo (gdb) continue\n
continue
echo (gdb) set var *(unsigned char *) 0x500005 = '9'\n
set var *(unsigned char *) 0x500005 = '9'
echo (gdb) monitor trace\n
monitor trace
detach
quit
