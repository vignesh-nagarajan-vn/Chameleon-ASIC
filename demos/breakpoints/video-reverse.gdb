# The second session of the video: reverse.gdb with time to read. Used by
# scripts/video/split.py with SCENE=reverse.
set pagination off
set confirm off
shell sleep 1
echo (gdb) rwatch *(char *) 0x500020 if *(char *) 0x500020 != '8'\n
rwatch *(char *) 0x500020 if *(char *) 0x500020 != '8'
echo (gdb) continue\n
continue
shell sleep 1.5
echo (gdb) monitor here\n
monitor here
shell sleep 1
delete
echo \n(gdb) watch *(char *) 0x500020\n
watch *(char *) 0x500020
shell sleep 1
echo (gdb) reverse-continue\n
reverse-continue
shell sleep 2.5
echo (gdb) monitor here\n
monitor here
shell sleep 2
echo \n(gdb) monitor trace\n
monitor trace
shell sleep 4.5
delete
echo \n(gdb) continue\n
continue
echo (gdb) set var *(char *) 0x500020 = '8'\n
set var *(char *) 0x500020 = '8'
echo (gdb) stepi\n
stepi
echo (gdb) set var *(char *) 0x500021 = '0'\n
set var *(char *) 0x500021 = '0'
echo (gdb) detach\n
detach
quit
