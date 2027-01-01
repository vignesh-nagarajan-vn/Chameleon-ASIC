# The guest's part: $a is the adapter. Linux's own lm75 driver reads the temperature and writes the
# limit at which the sensor should raise an alarm, again and again. Linux says what it read and wrote.
echo lm75 0x48 > $a/new_device
t=$(dirname $(ls $a/*-0048/hwmon/hwmon*/temp1_input)) || fail 'no sensor'
echo "linux: ready"
i=0
while [ $i -lt READS ]; do
  read v < $t/temp1_input
  echo "r $v"
  w=$((i * 37 % 250 * 500))
  echo $w > $t/temp1_max && echo "w $w"
  i=$((i + 1))
done
