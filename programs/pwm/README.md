# Pulse-width modulation

Public draw #59, group (a). New words: `pwm_out.cham` and `pwm_in.cham`.

| Program | Does |
| --- | --- |
| `pwm_out` | Repeats a period of any high and low time in steps of 1/15 us, without its host. A new setting starts with a new period |
| `pwm_in` | Measures the high time and the period of a signal, in clocks of 1/60 us |

Source: there is no standard. A PWM signal is a period and a duty cycle.

Limits: with DIV 1.0 the high time is 6 to 65541 ticks (0.4 us to 4.4 ms) and the low time
7 to 65542 ticks. A larger DIV makes slower signals. Duty cycles of 0 % and 100 % need a
different program. `pwm_in` measures in steps of 4 clocks.
