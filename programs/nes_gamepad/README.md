# NES gamepad

Public draw #21, group (b). All words are new.

| Role | Program |
| --- | --- |
| Console | `nes_console.cham` |
| Gamepad (a 4021 shift register) | `nes_pad.cham`, no host words |

The console sends a latch pulse of 12 us and 8 clocks. The gamepad gives the A button
after the latch and the next button at each rising clock edge. A low level is a pressed
button.

Source: common knowledge of the 4021 in the gamepad and of the console's timing. There
is no public document by Nintendo.

Limits: standard gamepad only.
