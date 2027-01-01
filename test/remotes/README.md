# Recordings of Real Remote Controls

People recorded the remote controls of their own devices with a Flipper Zero and put the files into a public collection, [Flipper-IRDB](https://github.com/Lucaslhm/Flipper-IRDB) (CC0). I played the recordings from 100 of its files into the simulated chip, and asked IRMP what they say. IRMP is a library that knows many infrared protocols. The [rule](RULE.md) was pushed before the run.

**This is a simulation.** A recorded signal goes to an input pin of the Verilog of the chip. No remote control and no infrared receiver was connected to anything.

<!-- results -->
<!-- end -->

## How to Run It

```bash
python3 test/remotes/run.py            # fetches the collection at one commit, plays everything, writes this table
python3 test/remotes/run.py --try 50   # recordings of files that were not drawn
```

Nothing of the collection is in this repository, only the names, the SHA-256 of each drawn file and the results ([results.json](results.json)).
