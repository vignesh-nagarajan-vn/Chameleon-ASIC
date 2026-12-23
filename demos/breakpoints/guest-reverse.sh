# The guest's part of run.sh, SCENE=reverse: $a is the adapter. Three programs
# share an EEPROM. One of them writes where it should not, and Linux says
# nothing. A page of the log has 8 entries of 2 bytes, from 0x10. The limit
# stands behind it, at 0x20.
echo lm75 0x48 > $a/new_device
echo 24c02 0x50 > $a/new_device
t=$(ls $a/*-0048/hwmon/hwmon*/temp1_input) || fail 'no sensor'
e=$(ls $a/*-0050/eeprom) || fail 'no EEPROM'
put() { printf '%s' "$2" | dd of=$e bs=2 seek=$1 conv=notrunc 2>/dev/null; }
temperature() { echo $(($(cat $t) / 1000)); }
limit() { dd if=$e bs=2 skip=16 count=1 2>/dev/null; }
alarm() { v=$(limit); echo ${v}000 > ${t%input}max; }

put 16 80
alarm; echo "linux: the limit is $v degrees"
for n in $(seq 0 8); do put $((8 + n)) $(temperature); done     # the bug: 9 entries
alarm; echo "linux: the limit is $v degrees"
echo "linux: ready"
for i in $(seq TRIES); do
  temperature > /dev/null
  alarm
  [ "$v" = 80 ] && break
  sleep 0.1
done
echo "linux: the limit is $v degrees"
alarm; echo "linux: the limit is $v degrees"
