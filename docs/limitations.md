# Limitations

What Chameleon does not do, and what its checks do not show. The [write-up](writeup.md) has the ones that matter most. Each row of [evidence.md](evidence.md) also says what its check leaves open.

**No chip has been made.** The evidence is simulation of the RTL, of the netlist, and of the netlist with delays, and runs of the frozen RTL on [real FPGA boards](../fpga/acorn/README.md). There the chip plays the devices and one Raspberry Pi is the other side, over four wires. It has met two real parts: the flash memory of those boards, which it only read, and the Ethernet PHY of [another board](../fpga/arty/README.md). The simulated chip has heard [recordings of real devices](recordings.md), with clean edges and nobody who reacts. A self-test for the demo board is ready for the day the chip arrives.

## The Counts of Protocols

| Count | What it does not say |
|---|---|
| **Sealed list**, 37 | sigrok's decoders are the judge. 6 programs were written with the standard or the maker's document open. 30 were compared with a document afterwards, many of them README against document, and 1 never ([standards.md](standards.md)). 23 slow protocols were tested faster than their real rate, and ran at the real one with only one message each ([real-rate.md](real-rate.md)) |
| **Public draw**, 16 formats and 55 command sets | sigrok is the judge, and the device models have the same author as the programs. Data sheets showed faults in five programs that had passed. Some protocols had only a substitute or a partial document, and the PAN1321 had none. Most command sets run on a program that existed. AC'97 runs at 750 kHz, not at 12.288 MHz. The MCS-48 memory works for a 3.6 MHz processor, not for 6 MHz ([draw/README.md](draw/README.md)) |
| **Random protocols**, 927 of 1,000 | The kinds of protocols are mine, and the number picks among them. One wire, one direction, no answer inside a frame, no collision. Draw, compiler and first judge have one author. The [second judge](../judge/README.md) comes from a session that had seen neither compiler nor judge, but it reads the same data sheets, and it is the same AI model. The compiled receivers do not look at the lane's flag for a wrong stuffed bit, so they accept some frames that both judges refuse. The compiler refuses more than half of those above 2,000,000 chips a second ([random-protocols/README.md](random-protocols/README.md)) |
| **Second number**, 938 of 1,000 | The same kinds of protocols and the same compiler as the first thousand, so it is never added to them ([second-number](../judge/second-number/README.md)) |
| **Learned from the wire**, 875 of 1,000 in simulation and 859 of 1,000 others on FPGA boards | The learner runs on the host, knows the kinds of parts that the draw uses, and has the same author. A quarter of the frames it hears carry only zeros or ones, and the line rests after every second frame. It keeps to lengths that it has heard. In 70 of the 875 no check covers the damage, so the inventor accepts the damaged frames too. Codes with 16 words are not learned, and a wrong data sheet can go unnoticed ([learning/README.md](learning/README.md#12-what-this-does-not-show)) |
| **Translator**, 471 of 500 pairs | One direction. The bits come across, not their meaning. The chip holds two frames, so it loses some if the first protocol stays faster for longer ([translator/README.md](translator/README.md)) |

## Breakpoints

| Where | Limit |
|---|---|
| **From the wire to the code** | The program under test has to make the bus itself and wait for the clock line. With an I2C block, interrupts or DMA the processor has moved on, and the call stack shows something else. The halt takes milliseconds, and the program stands still meanwhile. The past has only what was recorded. Tried on one core, with one driver that is not mine (Zephyr's). In random programs 6 of 3,364 bytes got the wrong line ([demos/wire-to-code](../demos/wire-to-code/README.md)) |
| **Real driver bugs** | It goes from a known wrong byte to the code that sends it, and not from a symptom to the byte. If one function works out the value and another one sends it later, the call stack shows only the second one: `bma4xx` and `bmi270` on [the page](../demos/real-bugs/README.md#the-misses). For the nine bugs that were tried, an AI found the line by reading the source as well as with the tool ([blind readers](../demos/real-bugs/blind.md)) |
| **Zephyr's driver** | The driver file is unchanged, but a small shim stands in for the kernel. It has no scheduler and no other threads ([what is ours](../demos/wire-to-code/README.md)) |
| **I2C** | Up to 400 kHz, one controller, registers with a one-byte pointer, no stops on address bytes. A controller may give up while the clock is held: SMBus allows that after 25 ms. Linux's bit-banging driver waits one second and asks again. Then the change can get lost, and one read can return a wrong value, both without an error (`SCENE=patience` in [demos/breakpoints](../demos/breakpoints/README.md)). By default the program keeps one register pointer, so a read without a pointer does not stop if another device got one in between. `wirebreak.positions` keeps one for each device, in 160 more words |
| **Serial line** | 8N1, one direction, up to 468,750 baud. A stop longer than 63 bytes needs flow control, or bytes are lost, and so does a long stream at the full rate. Bytes can change, but none can be added or removed. A protocol that counts pauses, such as Modbus RTU, does not survive a stop. A condition in GDB sees only letters that have arrived |
| **USB cable** | Low speed only. Reports can be held and changed, control transfers only pass. A report comes one poll later than on a direct cable. While one is held, the device's other report endpoints wait. A report that is repeated after a lost ACK stops twice. The computer's suspend is not passed on. In the demo the keyboard is QEMU's, and the host port is a model of mine |

## Protocols

| Protocol | Limit |
|---|---|
| USB | Functional, not compliant: no analog behavior, suspend or remote wakeup. LED writes are accepted and discarded. Full speed (12 Mbit/s) is an [experiment](../experiments/usb_full_speed/README.md) in simulation, not a supported protocol. In `usb_ls_rx` the status word at the end of a packet can look like data (FV-11) |
| CAN | No CAN FD, no error flags and no error counters: after an error the node stays silent, as an error-passive node does. Clocks up to 0.6% apart work in arbitration, and crystals are far closer. A glitch right before a frame can cost that frame (FV-03) |
| 10BASE-T | The receiver takes 8.3 ns of edge jitter ([proved](../formal/timing/README.md) for the lane, without noise). The standard asks for 13.5 ns. No address filter, and never tried with a real transceiver |
| Ping | Answers only: no fragments, no IP options, no ICMP errors. One answer waits at a time, so short requests right behind a long one can be lost |
| I2C controller | Both halves of the clock are equally long. At the setting called 400 kHz the clock is low for 1.20 µs, and Fast-mode wants 1.30. Nine tests of the public draw use it. The fastest legal settings are 312 kHz (`DIV` 6), and 94 kHz (`DIV` 20) in Standard-mode. No test noticed, because sigrok reads levels and not times |
| WS2812 from memory | `ws2812_framebuffer` holds the line low for 1.13 µs after each word of data. The data sheet allows 1.0 |
| PS/2, SWD, JTAG | PS/2 is device to host only, and checks for an inhibit only before a frame. SWD has no overrun detection and does not retry. For JTAG the host builds every TAP sequence |
| Radio, pagers, weather sensors | Transmit only, and there is no radio: the pin is the signal that would key a transmitter. The formats come from general knowledge, checked by rtl_433 and multimon-ng, not against a document |

## The Chip

| Part | Limit |
|---|---|
| FIFOs | 2 entries deep (D-20), so the host refills often at high rates |
| Host link | No filter and no checksum on the host's SPI. One spike on SCK spoils a frame, and can turn a read into a write of zeros. A host that reads back what it loads notices ([bad wires](bad-wires.md)) |
| Lanes | Their configuration is write-only. The host keeps its own copy. An edge more than a quarter of a period from its place is ignored unless the line was quiet before, so a long first bit can cost a packet. USB Power Delivery needed another setting for that ([recordings](recordings.md)) |
| Virtual board | An emulated RP2040, and a new chip would get a board with an RP2350. No voltages, no contacts ([board/README.md](../board/README.md)) |
| First-day test | The longer one misses 16 % of the stuck gates. The count has no slow gates, no shorts and no bad memory cells ([gates/](../board/gates/README.md#a-longer-first-day-test)) |
| Breakpoint at the Python prompt | It runs on the virtual board only. The thermometer is our model, and the controller is our Python and not a driver somebody else wrote |
| FPGA boards | Six programs were repaired after the first runs. Two of them, the I2C breakpoints and the humidity sensor, have run on one board since ([results](../fpga/acorn/again/RESULTS.md)). The other four have not, and 13 of the 1,505 recordings are still those of the programs before the repair ([which ones](../fpga/acorn/README.md#programs-that-changed-after-these-runs)). A replay shows that the hardware does what the simulation did, clock for clock. It is not a new meeting with a device. In the learning test the other side is a Raspberry Pi over two short wires, and it plays our own protocols. The timing report of the build is the one of a free tool, and one of the five boards has noise on its wires ([fpga/acorn](../fpga/acorn/README.md)). Another build, for a ULX3S board at 30 MHz, was never loaded ([fpga/README.md](../fpga/README.md)) |
| Ethernet over a real cable | One board and one kind of PHY, at 10 Mbit/s, with one computer at the other end of the cable. The PHY makes the line signals, so this says nothing about 10BASE-T from the chip's own pins. A request that arrives while the chip works out the checksum of the answer before is lost ([fpga/arty](../fpga/arty/README.md)) |
| From a wire to a process of Linux | The bus has to be the bit-banged one of Linux (`i2c-gpio`), which waits for the clock line as long as it is told to. A read that relies on an address from an earlier transfer is missed if another device was used in between |
| Speed limits from code | A late host is not followed, and neither is a second engine on the same pin. Most numbers of the rules come from memory of the data sheets ([speed/README.md](../tools/chameleon/speed/README.md)) |
| Known faults | Eight reserved addresses read a status register (B-03). Two corners of the engine differ from the text, both only when a program word is replaced under a waiting or faulted engine (B-04, B-05). All three are harmless and stay |
| Pin delays | I know of no measured figure for the input pins of this process. 5 ns between rising and falling edges would take 2.5 of the 8.3 ns that 10BASE-T has ([pin-delay.md](pin-delay.md)) |
| Layout | Open warnings: 32 slew, 7 capacitance, 5 fanout, and 23 Magic overlaps at the SRAM ([each one explained](layout-margin.md)). Timing uses nominal wires, the only set the flow has. In the slow corner 60 MHz is missed if all wires are 10% worse. No crosstalk analysis and no dynamic IR drop. The static drop is my own estimate, with an assumption about how the shuttle feeds the stripes |

## The Checks

- **Same kind of model.** Most tests share an author with the program they test, and a second session tested every program again. It is still the same kind of model, so both can misread a sentence in the same way.
- **Tests that did not notice.** Of 330 random one-word changes in the programs, 247 were noticed. By one reader's verdict 64 of the rest have no effect and 1 is undecided. The other 18 showed holes, which new tests close. A second sample of 132 changes showed 4 more ([mutation-firmware.md](mutation-firmware.md)).
- **Tests on the netlist.** The first tests and the second reader's tests also ran on the frozen netlist, without delays ([netlist-checks.md](netlist-checks.md)). Only 104 first tests ran with the delays of the slow corner.
- **Bounded proofs.** 24 formal tasks say nothing past their depth. The engine proof has no bound, but it takes the lanes and the memory as free inputs. Outside the engine core the exact MISO bits are proved to 450 clocks, and the input filters do not change while the chip runs.
- **Proofs of the breakpoints.** They assume clean lines and, for I2C, one controller. They run on a copy of one engine that is proved to agree with the RTL, inside a bus that is a model. With a register position for each device, the safety of the bus is proved, and which byte stops is only tested. The one for USB leaves out damaged packets, bus resets and whole control transfers with data.
