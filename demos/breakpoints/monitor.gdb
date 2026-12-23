# A stock GDB renames a monitor while Linux asks for its description, and
# corrects the checksum in the last byte, so that the description stays valid.
set pagination off
set confirm off
# run.sh gives the port: target remote 127.0.0.1:PORT
echo \n(gdb) rwatch *(unsigned char *) 0x500071\n
rwatch *(unsigned char *) 0x500071
echo (gdb) continue\n
continue
echo (gdb) twelve letters, one stop each\n
set $sum = 0
define letter
  set $was = *(unsigned char *) $pc
  set var *(unsigned char *) $pc = $arg0
  set $sum = $sum + $arg0 - $was
  printf "%#x: %c -> %c\n", $pc, $was, $arg0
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
echo \n(gdb) rwatch *(unsigned char *) 0x50007f\n
rwatch *(unsigned char *) 0x50007f
echo (gdb) continue\n
continue
set $was = *(unsigned char *) $pc
set var *(unsigned char *) $pc = ($was - $sum) & 255
printf "(gdb) the checksum: %d -> %d\n", $was, ($was - $sum) & 255
detach
quit
