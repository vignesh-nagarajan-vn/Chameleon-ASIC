# The guest's part of linux.sh: $a is the adapter. Linux's own lm75 driver reads a sensor that
# lies: bit 6 of every whole degree is stuck at 1. Linux says what it read, nothing else.
echo lm75 0x48 > $a/new_device
t=$(ls $a/*-0048/hwmon/hwmon*/temp1_input) || fail 'no sensor'
echo "linux: ready"
i=0
while [ $i -lt READS ]; do
  read v < $t
  echo "r $v"
  i=$((i + 1))
done
