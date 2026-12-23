# The session of the video: session.gdb with time to read. The bus really
# stands still during each `shell sleep`. Used by scripts/video/split.py.
set pagination off
set confirm off
shell sleep 2
echo (gdb) rwatch *(unsigned char *) 0x480000\n
rwatch *(unsigned char *) 0x480000
shell sleep 1.5
echo (gdb) continue\n
continue
shell sleep 4
echo (gdb) print *(unsigned char *) 0x480000\n
print *(unsigned char *) 0x480000
shell sleep 2
echo (gdb) set var *(unsigned char *) 0x480000 = 91\n
set var *(unsigned char *) 0x480000 = 91
shell sleep 2.5
echo (gdb) continue\n
continue
# Linux has its 91 now, and its next read stands on the wire.
shell sleep 5
delete
echo \n(gdb) watch *(unsigned char *) 0x500005\n
watch *(unsigned char *) 0x500005
echo (gdb) continue\n
continue
shell sleep 2.5
echo (gdb) set var *(unsigned char *) 0x500005 = '9'\n
set var *(unsigned char *) 0x500005 = '9'
shell sleep 1.5
echo (gdb) detach\n
detach
quit
