# The guest's part: $a is the adapter. Linux's own lm75 driver reads the temperature and writes the
# limit at which the sensor should raise an alarm, again and again. Linux says what happened.
echo lm75 0x48 > $a/new_device
t=$(dirname $(ls $a/*-0048/hwmon/hwmon*/temp1_input)) || fail 'no sensor'
echo "linux: ready"
i=0
while [ $i -lt READS ]; do
  v=$(cat $t/temp1_input 2>/dev/null) || v=error
  echo "r $v"
  w=$((i * 37 % 250 * 500))
  if echo $w 2>/dev/null > $t/temp1_max; then echo "w ok"; else echo "w error"; fi
  i=$((i + 1))
done
