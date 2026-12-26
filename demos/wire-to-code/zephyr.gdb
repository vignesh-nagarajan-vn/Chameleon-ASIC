# The same question for a program on Zephyr's I2C driver. run.sh has connected GDB.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
monitor record writes
# The limit in the EEPROM is 80. Stop when the program is about to get another.
rwatch *(unsigned char *) 0xc0500018 if *(unsigned char *) 0xc0500018 != 80
continue
backtrace
# Who wrote that? Back to the byte that did.
delete
watch *(unsigned char *) 0xc0500018
reverse-continue
monitor here
backtrace
frame function save_reading
print/d reading
frame function i2c_write_byte
print/d byte
monitor trace
