# Rules for the Stand-In

Pushed before the run that counts. Before it, I ran `talk.py try` with a controller of my own, 720 transfers with the last version. Linux has not run with this yet.

**The run.** A Linux guest uses a temperature sensor with its own driver, `lm75`. 1,000 times it reads the temperature and writes a limit. The true temperature changes before each reading. The sensor loses its power and gets it back again and again, each time for the length of 1 to 20 transfers, at a random clock. Then it starts anew, with the limit it has from the factory. The chip has the stand-in, and the host is cut off before Linux starts.

**The score for a reading:**

| Word | Meaning |
|---|---|
| right | The sensor has power, and Linux gets its value |
| kept | It has none, and Linux gets one of the last two values that passed whole |
| cut | The sensor died in this transfer. Linux may get any value or an error, and both are counted |
| wrong, an error | Anything else |
| nothing to keep | The sensor died before two values had passed |

A write is right, kept, cut or an error in the same way. Linux does not see if a write reached the sensor.

**The control.** The same run without the stand-in.

**Prediction.** No wrong value and no error with the stand-in, outside of the transfers in which the sensor dies. Of those, about 100, a third gives an error. Without the stand-in about half of all transfers give an error.

```bash
bash demos/live-standin/linux.sh 1000 --save
```

## The First Run Was Spoiled

The judge said "246 wrong" with the stand-in. It also said "302 wrong" without it, where the chip only passes the bytes on. So the judge was wrong. It took the last 1,000 readings of the sensor for the 1,000 lines of the guest, and there were more readings than lines: `cat` of BusyBox tries again after an error and does not show it. The log has the trace of this. In 29 of 37 writes in which the sensor died Linux reported an error, and in none of the 46 such reads.

Now the shell reads the file itself, once. The judge goes by the order on the bus: a read, then a write. It also counts readings that no line of the guest explains. The chip's part, the seed and the score are the same. The writes were judged well in the first run: no error outside of the transfers in which the sensor died.
