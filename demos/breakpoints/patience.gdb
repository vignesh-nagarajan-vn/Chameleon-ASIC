# A stop that is longer than the second that Linux's bit-banging I2C driver
# waits for a held clock.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(unsigned char *) 0x480000\n
rwatch *(unsigned char *) 0x480000
echo (gdb) continue\n
continue
echo (gdb) set var *(unsigned char *) 0x480000 = 91\n
set var *(unsigned char *) 0x480000 = 91
echo (gdb) nothing for 2.5 seconds, then detach\n
shell sleep 2.5
detach
quit
