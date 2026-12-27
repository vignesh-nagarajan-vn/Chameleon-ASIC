# A control. The same halt, but the chip lets the byte go and holds the next one.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
watch *(unsigned char *) 0xc0500018 if *(unsigned char *) 0xc0500018 != 80
continue
backtrace
