# Run the kit: the line of C on the Pi's own I2C controller

For a session with a board. It has run, and the [results](RESULTS.md) stand. [rules.md](rules.md) says what counts. No run after 2027-01-08.

**1. Claim one Acorn**, as for [fpga/acorn](../README.md#run-it-yourself), and see that nobody uses it. Log in to its Raspberry Pi and start:

```bash
git clone --depth 1 https://github.com/vignesh-nagarajan-vn/Chameleon-ASIC && bash Chameleon-ASIC/fpga/acorn/controller/run.sh
```

I expect about an hour, from the times of the earlier exam. If the connection breaks, start the second half again: the exam goes on where it stopped.

| Step | What happens |
| --- | --- |
| look | Nothing changes: overlay, people, programs, pins, UART |
| chip, bus | The chip goes into the FPGA. The login on the serial port stops. An overlay turns on i2c3, and `pinctrl` connects it to GPIO 14 and 15 in the place of the UART |
| wires, rise | Which wire is which, and how long each needs to get high |
| measure | How long the controller waits for a held clock |
| exam, free, thermostat | 200 programs, the control with 40, the story |
| (always) | Wires free, programs ended, overlay off, UART and login back, files in `/tmp` removed |

**2. Copy the result before the board resets**, also if it stopped. On your computer, in a clone, with the PORT of the board's page:

```bash
scp -P PORT -r pi@welland.fpgas.online:controller fpga/acorn/controller/results && git add fpga/acorn/controller/results
```

`result.json` says how far it came and why it ended. `log.txt` has the PIDs of the test programs, no names of people.

| What you see | What to do |
| --- | --- |
| `STOP at step "look"` | The reason stands there. Somebody else is there: take another board. All sessions are yours: `OTHERS=ok bash .../run.sh` |
| `STOP at step "load"` | Start again once, then take another board |
| `STOP at step "bus"` or `"wires"` | Linux did not hand over the pins. Keep the result, take another board |
| `STOP at step "measure"` | This is a result: the controller does not wait long enough. Do not repeat it |
| `NOT given back`, or nothing new for 15 minutes | `bash .../run.sh clean`. If that does not help, reset the board on its page |
