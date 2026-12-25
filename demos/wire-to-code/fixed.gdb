# A control. The repaired program, loaded through the chip: nothing may stop
# at the watchpoint in the first three rounds of the loop.
set pagination off
set confirm off
set remotetimeout 120
set trace-commands on
load
rwatch *(unsigned char *) 0xc0500020 if *(unsigned char *) 0xc0500020 != 80
tbreak update_alarm if rounds == 3
continue
print alarm_at
