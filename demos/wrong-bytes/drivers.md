# The Drivers, Picked Before the First Run

This file was committed before any of these drivers was compiled here. What the runs found is in the [README](README.md).

**From where:** Zephyr v4.5.1, commit `4e66dbffab0d56bca34990519c5d1cdcc98dcf36`, the one that [wire-to-code](../wire-to-code/README.md) uses. Apache-2.0.

**How:** a search over `drivers/sensor`, `drivers/fuel_gauge`, `drivers/eeprom` and `drivers/rtc` for I2C drivers of at most 700 lines, sorted by three things: a loop that waits for the device, a checksum, and a length or a table that the device sends. Drivers that need interrupts or Zephyr's RTIO were left out, because the bench has neither. Of the rest, these eight have at least one of the three, come from seven makers, and need little beyond I2C calls. One driver with a CRC and nothing else (`sht4x`) was read and left out.

**I had read the source of these eight before picking them.** So the list leans to drivers where a wrong byte can matter. It says nothing about how common such places are in Zephyr.

| Driver | Device | Picked because |
|---|---|---|
| `drivers/sensor/ti/ina219` | Current and voltage monitor | Waits for a status bit. Reads its settings back from the device |
| `drivers/sensor/th02` | Humidity and temperature | Waits for a status bit |
| `drivers/sensor/ams/ens210` | Humidity and temperature | Waits for a status bit, has a CRC, reads again on an error |
| `drivers/sensor/bosch/bmp180` | Pressure | Reads a table of calibration values, waits for a status bit |
| `drivers/sensor/aosong/dht20` | Humidity and temperature | CRC (an option), a status byte that decides about a reset |
| `drivers/sensor/maxim/max17262` | Battery gauge | Waits twice at the start. Many registers, no checksum |
| `drivers/sensor/plantower/pmsa003i` | Dust | A frame with a length and a checksum |
| `drivers/fuel_gauge/bq27z746` | Battery gauge | A block with a length and a checksum |

If one of these does not build or gives no right value without changes, it stays in the table and says so.
