# The session of the video for SCENE=monitor: monitor.gdb with time to read.
# Linux makes the edges here and waits one second for a held clock, so no stop
# may last that long. Used by scripts/video/split.py.
set pagination off
set confirm off
shell sleep 2.5
echo (gdb) rwatch *(unsigned char *) 0x500071\n
rwatch *(unsigned char *) 0x500071
shell sleep 2
echo (gdb) continue\n
continue
echo # the script changes twelve letters, one stop each\n
set $sum = 0
define letter
  set $was = *(unsigned char *) $pc
  shell sleep 0.4
  set var *(unsigned char *) $pc = $arg0
  set $sum = $sum + $arg0 - $was
  printf "%#x: '%c' -> '%c'\n", $pc, $was, $arg0
  stepi
end
letter 'G'
letter 'D'
letter 'B'
letter ' '
letter 'w'
letter 'a'
letter 's'
letter ' '
letter 'h'
letter 'e'
letter 'r'
letter 'e'
delete
rwatch *(unsigned char *) 0x50007f
continue
set $was = *(unsigned char *) $pc
set var *(unsigned char *) $pc = ($was - $sum) & 255
printf "the checksum: %d -> %d\n", $was, ($was - $sum) & 255
echo (gdb) detach\n
detach
quit
