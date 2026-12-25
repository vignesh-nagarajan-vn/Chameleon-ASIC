# From a wrong value on a wire to the line of C that wrote it.
# run.sh has connected GDB.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
monitor record writes
# The limit in the EEPROM is 80. Stop when the program is about to get another.
rwatch *(unsigned char *) 0xc0500020 if *(unsigned char *) 0xc0500020 != 80
continue
backtrace
# Who wrote that? Back to the byte that did.
delete
watch *(unsigned char *) 0xc0500020
reverse-continue
monitor here
backtrace
frame function log_reading
print entries
frame function i2c_write_register
print value
