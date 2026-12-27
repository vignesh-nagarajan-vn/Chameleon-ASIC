# How fast can a program go, read from its code

Every instruction takes a known time. So the time between two edges of a pin can be computed for every path through a program, and compared with the rules of the bus.

```sh
cd tools && python3 -m chameleon.speed i2c_transfer
```

`predictions.json` and `table.md` were committed, and pushed as the branch `speed-first`, before this session opened the measured rates in `docs/rates.json` or ran any program at another speed. It had read the chip tests and `test/rate_sweep.py`, to know what the tests check.
