# The Pool

Twelve protocols that the library did not have on 2027-01-01. I looked for their names in `programs/`, `docs/` and `test/`. The descriptions are mine, from memory and not from a data sheet, because this computer cannot open the sites of the makers. So "right" here means: as described.

## apa102

LED strip with two wires, data and clock, both from the chip. The LED takes a bit at the rising edge of the clock, highest bit first. A frame is 32 bits of 0, then 32 bits for each LED, then 32 bits of 1. An LED's 32 bits are 111, 5 bits of brightness, and 8 bits each of blue, green and red. The clock rests low and has 1 MHz. **Task:** send a frame for three LEDs, with any colors from the host.

## sent

SAE J2716, a sensor in a car with one wire to the chip. A tick is 3 us. The line rests high. Each pulse begins with a falling edge, is low for 5 ticks, then high until the next falling edge. Only the time between two falling edges counts. A frame is a calibration pulse of 56 ticks, then 8 nibbles: status, 6 of data, and a CRC. A nibble of value n takes 12 + n ticks. One more falling edge ends the last nibble. **Task:** receive frames, also if the sensor's tick is 10% too long or too short, and give the 8 nibbles to the host. The CRC may be checked by the host: 4 bits, polynomial x^4+x^3+x^2+1, start value 5, over the 6 data nibbles and then four zero bits.

## dshot600

Speed of a motor, one wire from the chip. A bit takes 1.67 us. A 1 is high for 1.25 us and a 0 for 0.625 us, the rest is low. A frame has 16 bits, highest first: 11 bits of speed, 1 bit that asks for telemetry, and 4 bits that are the XOR of the three nibbles before. Between two frames the line is low for 20 us or more. **Task:** the host gives the 12 bits, and the chip sends the frame with its check.

## dcc

Digital control of model trains, one output. A bit is high and then low for the same time. Both halves of a 1 take 58 us, both halves of a 0 take 100 us. A packet is 14 or more bits of 1, a 0, an address byte, a 0, an instruction byte, a 0, a byte that is the XOR of the two, and a 1. Bytes go highest bit first. When there is nothing to send, the chip sends bits of 1 without a gap. **Task:** send packets that the host gives.

## ev1527

Remote control for a door, one wire from a radio receiver. A unit T is about 300 us, from 200 to 450 in practice. A frame begins with the line high for 1 T and low for 31 T. Then come 24 bits: a 1 is high for 3 T and low for 1 T, a 0 is high for 1 T and low for 3 T. The first 20 bits are the address, the last 4 the keys. The remote repeats the frame while a key is down. **Task:** receive the 24 bits at any T from 200 to 450 us, and give them to the host.

## sht1x

Humidity sensor with a clock SCK from the chip and an open-drain wire DATA. It is not I2C. Start: with SCK high DATA falls, then SCK goes low and high again, then DATA rises. Then 8 bits, highest first: 000 and a command of 5 bits (00011 is temperature, 00101 is humidity). DATA may change while SCK is low. With the ninth clock the sensor pulls DATA low for its ACK, and then lets it go. It measures for 20 to 320 ms, and pulls DATA low when it has finished. Then the chip clocks out 3 bytes, highest bit first: two of the result and a CRC. After the first and the second byte the chip pulls DATA low for a ninth clock, and after the third it leaves DATA high. SCK has at most 1 MHz. **Task:** one measurement, and the 3 bytes to the host.

## ds1302

Clock chip with three wires: CE, SCLK and I/O. All bits go lowest first. CE is high during a transfer, and SCLK is low when CE rises. The chip sends a command byte: bit 0 is 1 for a read, bits 1 to 5 are the address, bit 6 is 1 for RAM, bit 7 is always 1. The clock chip takes bits at rising edges. In a write, a data byte follows in the same way. In a read, the clock chip puts out its first bit at the falling edge after the last bit of the command, and the next ones at the falling edges after that. SCLK has at most 500 kHz. **Task:** write one register and read one.

## ht1621

Driver for a display of glass, with CS, WR and DATA from the chip. CS is low during a transfer. The display takes a bit at the rising edge of WR, at most 150 kHz. A command is 100, then 8 bits highest first, then one bit that does not matter. Data is 101, then an address of 6 bits highest first, then 4 bits lowest first. More groups of 4 bits may follow, and the address counts up. **Task:** send a command, and write several groups in one transfer.

## joybus

Gamepad of the Nintendo 64, one open-drain wire. A bit takes 4 us: a 0 is low for 3 us and then high for 1, a 1 is low for 1 us and then high for 3. Highest bit first. The console sends the byte 0x01 and a stop bit, which is low for 1 us and then high. A few us later the gamepad answers with 32 bits in the same form, and its stop bit is low for 2 us. **Task:** ask and give the 32 bits to the host, and do not hang if no gamepad is there.

## biss_c

Position of a motor. The clock MA comes from the chip, the data SLO from the encoder. Both rest high. The encoder changes SLO at rising edges of MA. After the second rising edge SLO goes low and stays low for one or more clocks. Then it is high for one clock (the start bit) and low for one clock. Then come 18 bits of position, highest first, a bit that is 0 for an error, a bit that is 0 for a warning, and 6 bits of CRC. After that MA rests high for 20 us. The clock has 1 MHz. **Task:** read one position, with any number of low clocks before the start bit up to 50, and give the 26 bits to the host.

## max6675

Converter for a thermocouple with CS and SCK from the chip and SO to it. When CS falls, the first bit is on SO. The others follow at falling edges of SCK, and the chip takes them at rising edges. 16 bits, highest first: a 0, 12 bits of temperature, a bit that is 1 if the thermocouple is open, a 0, and a last bit that means nothing. SCK rests low and has at most 4 MHz. CS has to be high for 220 ms between two readings. **Task:** read the temperature again and again at the highest rate that is allowed.

## pcd8544

Display of an old phone, with CE, D/C, DIN and CLK from the chip. CE is low during a transfer. The display takes a bit at the rising edge of CLK, highest first, at most 4 MHz, and looks at D/C with the last bit of each byte: 0 is a command, 1 is data. **Task:** send a mix of commands and data in one transfer, as the host gives them.
