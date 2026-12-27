# A control. The same halt, but the chip lets the byte go and holds the next one.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
rwatch *(unsigned char *) 0xc0500020
continue
backtrace
