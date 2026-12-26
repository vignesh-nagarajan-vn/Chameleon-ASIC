# 1-Wire network layer

Public draw #4, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Controller: Search, Match, Skip and Read ROM | `programs/onewire_link/onewire_controller.cham` | none |
| Device with a 64-bit ROM code and a 9-byte scratchpad | `onewire_device.cham` | all, one engine |

Source: [Maxim application note
126](https://rose-hulman.edu/class/ee/hoover/ece331/old%20stuff/LCD%20and%201-Wire%20Temp%20Sensor%20Data/1-wire%20Temp%20Sensor/app126.pdf),
table 2 (slots). Opened and compared on 2026-12-25. Could not be opened: application
note 187 (the copies that answered are behind a bot check, analog.com resets automated
requests). The slots agree with it. The search agrees with [TI
SPMA057](https://ti.com/lit/spma057), section 4.1.

The test puts the chip's controller, the chip's device and a device model of the bench
on one wire. The host finds both by the search and reads each of them.

Limits: standard speed only in the device. No Resume and no overdrive commands in
the device. The test runs 15 times faster than life.
