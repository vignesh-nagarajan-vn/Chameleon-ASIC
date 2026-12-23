# The guest's part of run.sh, SCENE=sensor: $a is the adapter.
echo lm75 0x48 > $a/new_device
echo 24c02 0x50 > $a/new_device
t=$(ls $a/*-0048/hwmon/hwmon*/temp1_input) || fail 'no sensor'
e=$(ls $a/*-0050/eeprom) || fail 'no EEPROM'
echo "linux: temp1_input = $(cat $t)"
echo "linux: ready"
for i in $(seq TRIES); do
  v=$(cat $t)
  [ "$v" != 21000 ] && break
  sleep 0.1
done
echo "linux: temp1_input = $v"
echo "linux: temp1_input = $(cat $t)"
printf 'temp=21' > $e
echo "linux: wrote 'temp=21' to the EEPROM"
echo "linux: the EEPROM says '$(head -c 7 $e)'"
