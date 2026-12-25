# 1-Wire network layer

Public draw #4, group (b).

| Role | Program | New words |
| --- | --- | --- |
| Controller: Search, Match, Skip and Read ROM | `programs/onewire_link/onewire_controller.cham` | none |
| Device with a 64-bit ROM code and a 9-byte scratchpad | `onewire_device.cham` | all, one engine |

Source: Maxim application notes 126 (slots) and 187 (search), known from general
use. Not opened in this session. The ROM code has the CRC of application note 27.

The test puts the chip's controller, the chip's device and a device model of the bench
on one wire. The host finds both by the search and reads each of them.

Limits: standard speed only in the device. No Resume and no overdrive commands in
the device. The test runs 15 times faster than life.
