# Recordings of Real Remote Controls

People recorded the remote controls of their own devices with a Flipper Zero and put the files into a public collection, [Flipper-IRDB](https://github.com/Lucaslhm/Flipper-IRDB) (CC0). I played the recordings from 100 of its files into the simulated chip, and asked IRMP what they say. IRMP is a library that knows many infrared protocols. The [rule](RULE.md) was pushed before the one scored run, on 2027-01-01.

**This is a simulation.** A recorded signal goes to an input pin of the Verilog of the chip. No remote control and no infrared receiver was connected to anything.

<!-- results -->
| What | Number |
|---|---|
| Files drawn, of the 761 with a raw recording outside `_Converted_` | 100 |
| Recordings in them, one for each button | 1041 |
| IRMP reads a message of a protocol that I have a receiver for | 244, in 27 files |
| of these **right**: the chip reads the same messages, and no receiver reads another | **198 of 244** |
| of these **ghost**: the receiver of that protocol is right, and another one reads a message that is not there | 0 |
| of these **wrong**: the receiver of that protocol reads a message that IRMP does not | 0 |
| of these **silent**: the chip misses a message and reads none that is wrong | 46 |
| IRMP reads no such message, and neither does the chip | 750 |
| IRMP reads no such message, but the chip does | 47 |
| Left out | 0 |
| Files with a right recording in which every other one is right too, or nothing for both | 21 |
| Right ones of different files, played again at their real speed with the same result | 10 of 10 |

| Protocol, as IRMP names it | Receiver | Recordings | Right | Ghost | Wrong | Silent |
|---|---|---|---|---|---|---|
| NEC | [ir_nec](../../programs/ir_nec/README.md) | 155 | 153 | 0 | 0 | 2 |
| RC5 | [ir_rc5](../../programs/ir_rc5/README.md) | 64 | 22 | 0 | 0 | 42 |
| RC6 | [ir_rc6](../../programs/ir_rc6/README.md) | 6 | 4 | 0 | 0 | 2 |
| RC6A | [ir_rc6](../../programs/ir_rc6/README.md) | 0 | 0 | 0 | 0 | 0 |
| SIRCS | [ir_sirc](../../programs/ir_sirc/README.md) | 0 | 0 | 0 | 0 | 0 |
| SAMSUNG | [ir_irmp](../../programs/ir_irmp/README.md) | 19 | 19 | 0 | 0 | 0 |

**Next to the prediction**

| What | Predicted | Came |
|---|---|---|
| Recordings that count | 250 to 400 | 244 |
| right | 85 to 97 % | 81.1 % |
| wrong | at most 2 % | 0.0 % |
| ghost | at most 3 % | 0.0 % |
| NEC right | more than 97 % | 98.7 % |
| RC5 among the silent ones | most | 42 of 46 |
| The chip alone, of the recordings that do not count | 1 to 6 % | 5.9 % |
| SIRCS, by IRMP | none | 0 |
| The same at real speed | 10 of 10 | 10 of 10 |

**Every file with another verdict.** Each recording is in [results.json](results.json).

| File | Verdict | Recordings | IRMP | The chip |
|---|---|---|---|---|
| Miscellaneous/CAME/Programming_Remote/CAME_security_barrier_i100_programming.ir | chip alone | 29 | nothing | RC5 |
| Audio_and_Video_Receivers/JVC/JVC_CA-D851TR.ir | chip alone | 3 | JVC, TELEFUNKEN | RC5 |
| Cable_Boxes/SkyQ/SkyQ.ir | chip alone | 3 | nothing | RC6 with mode 6 and 28 bits |
| Fans/Dyson/Dyson_Air_Multiplier.ir | chip alone | 3 | nothing | RC5, RC6 with mode 2 and 4 bits |
| ACs/Fujitsu/Fujitsu_AC.ir | chip alone | 2 | nothing | RC6 with mode 6 and 4 bits |
| Speakers/Sangean/Sangean_RC30.ir | chip alone | 2 | NEC42, ONKYO | RC5 |
| TVs/Sony/Sony_RMT_TX200U.ir | chip alone | 2 | SIEMENS | SIRCS |
| ACs/OK/Ok_AC_OAC_7020.ir | chip alone | 1 | SAMSG48 | RC5 |
| CD_Players/Sony/Sony CMT EX100_SCEX100.ir | chip alone | 1 | SIEMENS | SIRCS |
| Humidifiers/Dyson/Dyson_Purifier_Humidify_Cool_Formaldehyde.ir | chip alone | 1 | nothing | RC5 |
| Blu-Ray/Marantz/Marantz_UD7007_(RC006UD).ir | silent | 28 | RC5 | nothing |
| Audio_and_Video_Receivers/Marantz/Marantz_SR_7009_(RC026SR).ir | silent | 13 | RC5 | nothing |
| Fans/Dyson/Dyson_AM05_Hot_Cool.ir | silent | 3 | RC5, RC6 | nothing |
| LED_Lighting/Gako/RGB_CONTROLLER_5050SMD.ir | silent | 1 | NEC | nothing |
| LED_Lighting/V-TAC/V-TAC_VT5050_LED_Strip.ir | silent | 1 | NEC | nothing |

Of the 42 silent recordings that IRMP calls RC5, 41 have a space of 2.3 to 15 ms inside the frame. Of the 22 right ones, 0 have one.

What IRMP takes the others for, with the number of recordings. It can take one recording for several, and many of these are guesses: SIEMENS 161, NEC42 121, ONKYO 66, THOMSON 49, BOSE 38, NUBERT 38, SAMSG48 34, MATSUSH 29, GRUNDIG 23, JVC 18, NOKIA 14, TELEFUNKEN 14, RUWIDO 10, A1TVBOX 7, DENON 2, KASEIKYO 1. In 369 recordings it reads nothing at all.
<!-- end -->

## Why They Differ

I read the signals after the run. The counts above did not change.

- **Silent, two Marantz remotes.** Some of their keys send a longer frame, and a pause of several milliseconds stands in the middle of the frame. That is not plain RC-5. My receiver expects an edge there, reports a timing error and gives no address. IRMP skips the pause and names it RC5. Other keys of the same two remotes have no pause, and there both agree. This is a limit of my receiver: it cannot be used for these keys.
- **Silent, two LED remotes.** One recording of each has a broken start: the long first mark has a gap in it. IRMP reads the frame. My receiver misses it and reads only the repeat code behind it.
- **Silent, a Dyson fan.** I think that IRMP is mistaken here. The frame has the same form as on the other Dyson remotes, and it is neither RC-5 nor RC-6. It counts as silent, as the rule says.
- **The chip alone, and probably right.** The CAME remote for a barrier sends RC-5 with short spaces. The chip reads the same address for every key, and IRMP reads only a few of them and nothing in the others. In the recordings of two Sony remotes IRMP sees SIEMENS and the chip sees SIRC, which is Sony's protocol. No judge confirms these.
- **The chip alone, and not a message I trust.** On the air conditioners, the JVC and Sangean remotes and the other Dyson remotes, the RC-5 or the RC-6 receiver takes a piece of a foreign signal for a frame. RC-5 has no checksum. A user who loads the RC-5 receiver gets such words from other remotes in the room. Sky Q is an RC-6 frame with 28 bits, in which IRMP reads nothing.

## What This Does Not Show

- It is one collection, and a Flipper stores a raw signal mostly when it does not know the protocol. So this is no share of all remotes that people own.
- RC6A and SIRCS have no recording that counts.
- The recordings are of a demodulated signal. There is no carrier, no light and no receiver module in the test.
- For Samsung, my program and the judge come from the same table.
- Recordings from one file are alike. The ones that count come from few files, and two remotes make most of the misses.

## How to Run It

```bash
python3 test/remotes/run.py            # fetches the collection at one commit, plays everything, writes this table
python3 test/remotes/run.py --try 50   # recordings of files that were not drawn
```

Nothing of the collection is in this repository, only the names, the SHA-256 of each drawn file and the results ([results.json](results.json)).
