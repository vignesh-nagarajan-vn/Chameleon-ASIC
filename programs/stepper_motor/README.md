# Stepper motor, STEP and DIR

Public draw #3, group (a). All words are new.

| Role | Program |
| --- | --- |
| Controller: runs of steps with an exact period, for ramps | `stepper_drive.cham` |
| Driver side or monitor: position and time of the last step | `stepper_count.cham` |

The pulse timing is from the driver data sheets: Allegro A4988 (STEP at least 1 us
high and 1 us low, DIR 200 ns before STEP) and TI DRV8825 (1.9 us and 650 ns).
The TI data sheet (SLVSA73) is open. The A4988 numbers are from memory.

Measured in the test: every step period inside a queued ramp is within 20 ns of the
plan, also between two runs. Limits: a period is 13 us to 65 ms, so at most 76,000
steps per second. The counter follows 250,000 steps per second with 1.9 us pulses.
It counts in 16 bits.
