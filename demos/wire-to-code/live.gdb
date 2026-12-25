# Repair the byte while it is on the wire, then let the program run on.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
rwatch *(unsigned char *) 0xc0500020 if *(unsigned char *) 0xc0500020 != 80
continue
delete
set var *(unsigned char *) 0xc0500020 = 80
tbreak i2c_write_register if device == 0x48
continue
print alarm_at
