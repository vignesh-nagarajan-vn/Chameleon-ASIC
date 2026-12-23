# The guest's part of run.sh, SCENE=monitor: $a is the adapter. A monitor
# describes itself in 128 bytes, in an EEPROM at address 0x50.
echo 24c01 0x50 > $a/new_device
e=$(ls $a/*-0050/eeprom) || fail 'no EEPROM'
look() { dd if=$e bs=128 count=1 2>/dev/null > /edid; }
name() { dd if=/edid bs=1 skip=113 count=12 2>/dev/null; }
tell() { echo "linux: the monitor is '$(name)'"; echo "linux: edid $(od -An -v -tx1 /edid | tr -d ' \n')"; }
look; tell
first=$(name)
echo "linux: ready"
for i in $(seq TRIES); do
  look
  [ "$(name)" != "$first" ] && break
  sleep 0.1
done
tell
look; tell
