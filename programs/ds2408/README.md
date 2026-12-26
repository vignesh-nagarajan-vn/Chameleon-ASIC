# Maxim DS2408 1-Wire switch

Public draw #41, group (b). No new program words, the controller is
`programs/onewire_link/onewire_controller.cham`.

The host words are Match ROM and then Channel Access Write (0x5A), Reset Activity Latches
(0xC3) and Read PIO Registers (0xF0) with the inverted CRC16.

Source: [Maxim DS2408 data
sheet](http://www.sal.wisc.edu/st5000/datasheets/maxim/DS2408.pdf), register access,
Read PIO Registers, Channel-Access Write, Reset Activity Latches. Opened and compared on
2026-12-25. The program and the test agree with it.

Limits: controller role only. Channel Access Read and the conditional search are not
tested. Runs 15 times faster than life.
