# Oregon Scientific weather sensors

Public draw #27, group (b): messages on Manchester-coded on-off keying. No new program
words, the programs are `programs/ook/ook_tx.cham` (sensor) and
`programs/ook/ook_rx.cham` (weather station).

The host builds the nibbles: sensor id, channel, rolling code, battery flag, temperature,
humidity and checksum. The test has a version 3 message (THGR810) and a version 2.1
message (THGR228N), where every bit is sent twice, first inverted.

Source: no public document by Oregon Scientific. The format is common knowledge from
amateur notes.

Limits: version 1 is not tested. The test runs at 123 kbit/s, 120 times the real 1024
bit/s, to save simulation time.
