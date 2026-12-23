# The guest's part of run.sh, SCENE=patience: $a is the adapter. GDB holds the
# first read for longer than Linux waits.
echo lm75 0x48 > $a/new_device
t=$(ls $a/*-0048/hwmon/hwmon*/temp1_input) || fail 'no sensor'
now() { cut -d' ' -f1 /proc/uptime; }
echo "linux: ready"
for i in $(seq 20); do
  s=$(now); v=$(cat $t 2>&1)
  echo "linux: from $s to $(now) s: temp1_input = $v"
  sleep 0.3
done
