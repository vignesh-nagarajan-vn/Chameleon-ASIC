# 7-segment display

Public draw #5, group (a). All words are new.

| Role | Program |
| --- | --- |
| Segments of a multiplexed 4-digit display, with the font on the chip | `seven_segment.cham` |
| Digit selects, in step through event flag 0 | `digit_select.cham` |
| Reader of the segment lines of another display | `segment_read.cham` |

The host writes the four digits into memory and does nothing else. Each digit is on for
1 ms. Between two digits all segments are off for about 15 us. There is no standard for
this. The segment names are those of every display data sheet. The font of the test is
written from the drawing of the digits, apart from the program.

Limits: 1 is on for both segments and selects (common cathode with drivers). For a
common anode, the crossbar inverts the segment pins. The current of a real display
needs transistors. The test runs 12 times faster than life.
