# Programs and Standards

Which document each of the 37 sealed programs was compared with, when that document was open, and what is known to differ. Every test behind these programs is a simulation. The scores are in [prereg.md](prereg.md), section 6.

| When the document was open | Programs |
|---|---|
| While the program was written | 6 |
| Afterwards, the standard or the maker's own document | 15 |
| Afterwards, only another document that describes the protocol | 10 |
| Never | 6 |

"Afterwards" means that the first version came from general knowledge or search extracts. The later comparison was made by the author (`tlc5620`, `swim`, `dcf77`, `avr_pdi`), during the second test or the fixes after it ([firmware-verification.md](firmware-verification.md)), or by a second reader on 2026-12-23. That reader compared the READMEs of 19 programs, not the programs. So most differences below are worked out, not simulated.

## Two Wrong Dividers

Two READMEs give a `DIV` that is four times too large for the nominal rate. The programs and tests are not affected, because the tests set their own divider. The READMEs stay as they are, because a change in the folder voids the scored pass.

| README | Says | Right | Why |
|---|---|---|---|
| [modbus](../programs/modbus/README.md), 19200 bit/s | 195.3125 (`0xC350`) | 48.828 (`0x30D4`) | 60e6 / (64 x 19200). The wrong value runs at 4800 bit/s |
| [ir_nec](../programs/ir_nec/README.md), T = 562.5 us | 2109.375 (`0x083D60`) | 527.34 (`0x020F58`) | T / 16 is 2109.375 clocks, and a slot is 4 clocks ([isa.md](isa.md), Tick) |

## The Table

"None known" means that nobody found a difference, not that there is none. Faults that were fixed are in [firmware-verification.md](firmware-verification.md).

| # | Program | Document | Open | Known differences |
|---|---|---|---|---|
| 1 | [sda2506](../programs/sda2506/README.md) | Siemens SDA 2506-5 data sheet, 06.94 (no link) | while written | None known. A whole erase or write was not simulated at the real rate |
| 2 | [cec](../programs/cec/README.md) | HDMI 1.4 Supplement 1 needs a license. Written from an encyclopedia article | never | Not compared |
| 3 | [qi](../programs/qi/README.md) | WPC specification not opened. Two limits only, as quoted in [NXP AN4701](https://www.nxp.com/docs/en/application-note/AN4701.pdf), section 2 | afterwards | None known in the bit clock (2 kHz, 4 %) and the preamble (11 to 25 bits). The rest was not compared |
| 4 | [rc_encode](../programs/rc_encode/README.md) | [Princeton PT2262, V4.0](https://mantech.co.za/Datasheets/Products/pt2262_s.pdf). Its waveforms could not be read, so the pulse widths are from a search extract and sigrok | while written, in part | None known. The pulse widths were not compared |
| 5 | [morse](../programs/morse/README.md) | [ITU-R M.1677-1](https://www.itu.int/rec/R-REC-M.1677-1-200910-I/en) | afterwards | None known |
| 6 | [em4305](../programs/em4305/README.md) | [EM 4205/4305 data sheet](https://www.emmicroelectronic.com/sites/default/files/products/datasheets/4205-4305-DS-01.pdf) | afterwards | A write takes about 1,610 field periods. The program pauses 320, so the host must wait. "1 = field on" is the inverse of the MOD pin of EM's own front end |
| 7 | [microwire](../programs/microwire/README.md) | [Fairchild NM93C46](https://www.rcscomponents.kiev.ua/datasheets/nm93c46.pdf), [ST M93C46](https://www.st.com/resource/en/datasheet/m93c46-w.pdf) | afterwards | The write example gives up after 4 ms. The NM93C46 may take 10 ms (`0xC0930080`). 1 MHz holds at 4.5 to 5.5 V. The low-voltage part allows 250 kHz (`DIV` 0x400) |
| 8 | [onewire_link](../programs/onewire_link/README.md) | Maxim data sheets and notes not opened | never | Not compared |
| 9 | [tlc5620](../programs/tlc5620/README.md) | [TI TLC5620](https://www.ti.com/lit/ds/symlink/tlc5620.pdf) | afterwards | The DAC side needs DATA for 67 ns after CLK falls. The document asks for 50 ns |
| 10 | [ir_nec](../programs/ir_nec/README.md) | NEC original not opened. [Renesas R01AN7636](https://www.renesas.com/en/document/apn/rl78g23-remote-control-signal-transmission-using-elcl-function-nec-format?r=1496646), [Vishay 80071](https://www.vishay.com/docs/80071/dataform.pdf) | afterwards | The README's divider is wrong, see above. Tested with marks 0.2 T off. A [receiver module](https://www.vishay.com/docs/82491/tsop382.pdf) may do 0.23 T |
| 11 | [i2s](../programs/i2s/README.md) | [NXP UM11732](https://www.nxp.com/docs/en/user-manual/UM11732.pdf) | afterwards | In slots over 32 bits the target keeps the last 32 bits. The document keeps the first. The 1.38 MHz output limit needs a 50 % clock. At the worst legal duty it is about 0.69 MHz |
| 12 | [mdio](../programs/mdio/README.md) | IEEE 802.3 not opened. [IEEE 802.3 ad hoc slides](https://www.ieee802.org/3/cg/public/adhoc/perezaranda_NGAUTOah_190417.pdf) that quote it, [TI DP83848](https://www.ti.com/lit/ds/symlink/dp83848c.pdf) | afterwards | The PHY needs 70 ns of set-up. The standard asks for 10 ns |
| 13 | [dmx512](../programs/dmx512/README.md) | [ANSI E1.11-2008 (R2018)](https://tsp.esta.org/tsp/documents/docs/ANSI-ESTA_E1-11_2008R2018.pdf). The 2024 edition was not opened | afterwards | The README gives 1 s for a lost signal. That is the sender's limit. A receiver has 1.25 s. The rule for other start codes (8.5.3.2) is not in the README |
| 14 | [cjtag](../programs/cjtag/README.md) | IEEE 1149.7 not opened. [SEGGER](https://kb.segger.com/J-Link_cJTAG_specifics), [US 9,523,738](https://patentimages.storage.googleapis.com/e2/cb/d3/a2216837d563e5/US9523738.pdf) | afterwards | Short activation only. A J-Link needs `SetcJTAGInitMode = 1` for it. An online target sees an escape only in the first cycle of a scan. The patent has it in any bit |
| 15 | [tdm_audio](../programs/tdm_audio/README.md) | No single standard exists. No codec data sheet opened | never | Not compared |
| 16 | [sdcard_sd](../programs/sdcard_sd/README.md) | SD Physical Layer specification not opened | never | Not compared. The README gives 7.5 MHz as the limit, against 25 MHz in the standard |
| 17 | [caliper](../programs/caliper/README.md) | No standard or maker's document known. Written from published measurements | never | Not compared |
| 18 | [modbus](../programs/modbus/README.md) | "MODBUS over serial line" guide of modbus.org (no link). Later [Siemens G120](https://cache.industry.siemens.com/dl/files/275/109981275/att_1314024/v1/A6V10556730.pdf), [WEG CFW300](https://www.automationdirect.com/static/manuals/wegdrives/modbus_rtu_manual.pdf) | afterwards | The README's divider is wrong, see above. It says the standard "fixes" 750 us and 1.75 ms. Search extracts say "recommended". 8E1 only |
| 19 | [lin](../programs/lin/README.md) | ISO 17987 not opened. [LIN 2.2A](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/16-bit/18786/3/LIN_Specification_Package_2.2A.pdf) | afterwards | A response is given up after 36 bits without a byte. 2.3.2 says that nodes shall not check this time. One status covers "no response" and "incomplete response" |
| 20 | [sdq](../programs/sdq/README.md) | [TI bq26100, SLUS696C](https://www.ti.com/lit/ds/symlink/bq26100.pdf) | while written | The device needs 3 us between slots. The document allows 1 us. Match ID and Search ID are ignored |
| 21 | [ir_rc5](../programs/ir_rc5/README.md) | Philips original not opened. [ST AN4834](https://www.st.com/resource/en/application_note/an4834-implementation-of-transmitters-and-receivers-for-infrared-remote-control-protocols-with-stm32cube-stmicroelectronics.pdf), [Vishay 80071](https://www.vishay.com/docs/80071/dataform.pdf) | afterwards | None known |
| 22 | [wiegand](../programs/wiegand/README.md) | SIA AC-01 not opened. [HID 5375-901](https://www.dmp.com/assets/MaxiproxInstallGuide.pdf), [US 8,923,513](https://patents.google.com/patent/US8923513B2/en) | afterwards | Push-pull by default. The HID reader gives at least 3.5 V, others are open collector to 5 V. Use `od` and a level shifter |
| 23 | [am230x](../programs/am230x/README.md) | [Aosong AM2302](https://cdn-shop.adafruit.com/datasheets/Digital+humidity+and+temperature+sensor+AM2302.pdf), and the sister part [AM2322](https://cdn.sparkfun.com/assets/3/b/0/8/a/AM2322_datasheet.pdf) | afterwards | A start pulse of 800 us is allowed. The AM2302 sheet asks for 1 ms. A missing sensor is reported after 200 us, and the AM2322 may take that long |
| 24 | [swim](../programs/swim/README.md) | [ST UM0470](https://www.st.com/resource/en/user_manual/um0470-stm8-swim-communication-protocol-and-debug-module-stmicroelectronics.pdf), Rev 4 | afterwards | None known |
| 25 | [dcf77](../programs/dcf77/README.md) | [PTB, DCF77 time code](https://www.ptb.de/cms/en/ptb/fachabteilungen/abt4/fb-44/ag-442/dissemination-of-legal-time/dcf77/dcf77-time-code.html), and a receiver chip, [MAS6180B1](https://embedded.fel.cvut.cz/sites/default/files/kurzy/lpe/radioclock_dcf77/docs/MAS6180B1.pdf) | afterwards | None against PTB. The receiver decides at 148 ms. The MAS6180B1 may give a 1 of 140 ms, which is then read as 0 |
| 26 | [t55xx](../programs/t55xx/README.md) | [Microchip ATA5577C, DS70005357B](https://ww1.microchip.com/downloads/en/DeviceDoc/ATA5577C-Read-Write-LF-RFID-IDIC-100-to-150-kHz-Data-Sheet-DS70005357B.pdf). The T5557 sheet was not opened | afterwards | None known |
| 27 | [ir_sirc](../programs/ir_sirc/README.md) | No Sony document opened. [ST AN4834](https://www.st.com/resource/en/application_note/an4834-implementation-of-transmitters-and-receivers-for-infrared-remote-control-protocols-with-stm32cube-stmicroelectronics.pdf), [TI SWRA323](https://www.ti.com/lit/pdf/swra323) | afterwards | None known |
| 28 | [pjdl](../programs/pjdl/README.md) | PJDL specification v5.0, in the PJON repository (no link) | while written | Mode 2 is not built. The sender does not detect collisions |
| 29 | [sle44xx](../programs/sle44xx/README.md) | Siemens SLE 4432/4442 data sheet, 07.95 (no link). Its timing figures could not be read | while written | CLK stops low, below the 7 kHz minimum, if the host does not read. The place of the first data bit after a stop follows the text, not the figure |
| 30 | [sae_j1850_vpw](../programs/sae_j1850_vpw/README.md) | SAE J1850 not opened. [NXP AN1731](https://www.nxp.com/docs/en/application-note/AN1731.pdf), [Motorola S12BDLC](https://www.cse.chalmers.se/~svenk/mikrodatorsystem/HC12/reference_manuals/S12BDLCV1.pdf) | afterwards | The README gives 768 us for each byte. That is the mean. 0x55 takes 512 us. Pulses of 91 to 96 us may read as long. The document has them short |
| 31 | [dsi](../programs/dsi/README.md) | Tridonic V2.0 and Zilog RD0038 seen in search extracts only | never | Not compared. The extracts disagree on the stop bits, 4 and 2. The program sends 4 |
| 32 | [dali](../programs/dali/README.md) | IEC 62386 not opened. [Microchip AN1465](https://ww1.microchip.com/downloads/en/AppNotes/01465A.pdf), [Beckhoff EL6821](https://infosys.beckhoff.com/content/1033/el6821/12346803211.html) | afterwards | First edition timing: an answer after 7 to 22 Te (2.9 to 9.2 ms). DALI-2 has 5.5 to 10.5 ms |
| 33 | [avr_pdi](../programs/avr_pdi/README.md) | [Atmel XMEGA AU manual, 8331F](https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-8331-8-and-16-bit-AVR-Microcontroller-XMEGA-AU_Manual.pdf), chapter 32 | afterwards | The target drives DATA for the whole answer. A real one drives it only when the bit changes. At most 3.75 MHz, against 10 MHz |
| 34 | [usb_power_delivery](../programs/usb_power_delivery/README.md) | [USB PD R3.0 V1.1](https://community.infineon.com/gfawx74859/attachments/gfawx74859/USBHostsHubsTransceivers/1387/1/USB_PD_R3_0%20V1.1%2020170112.pdf). Later revisions were not opened | afterwards | A hard reset waits behind queued messages. 5.6.4 has it interrupt them. The README says each good SOP message gets a GoodCRC. A GoodCRC itself must not |
| 35 | [ir_rc6](../programs/ir_rc6/README.md) | Philips original not opened. [Linux rc-protos](https://docs.kernel.org/userspace-api/media/rc/rc-protos.html) and the Linux decoder source | afterwards | Word bit 27 is the toggle in every mode. The Linux decoder drops mode 6A frames with it set (one source). For Media Center the toggle is data bit 15 |
| 36 | [aud](../programs/aud/README.md) | [Renesas SH7058 manual, Rev. 3.0](https://renesas.com/en/document/mah/sh-2e-sh7058-f-ztat-tm-hardware-manual?r=1054746), sections 20 and 27.3.12 | while written | AUDATA moves 67 ns after AUDCK rises at 3.75 MHz. The manual allows 40 ns. A command follows a branch after 4 to 6 cycles, not 2. The receiver keeps up with 2 MHz, not 20 |
| 37 | [em4100](../programs/em4100/README.md) | [EM4100 data sheet](https://static.chipdip.ru/lib/500/DOC032500449.pdf) | afterwards | The README offers 16 clocks per bit. The sheet has 16 for PSK only, and 64 or 32 for Manchester. The README does not say which level means modulator on |

IEC 62386, ISO 17987, IEEE 802.3, IEEE 1149.7, SAE J1850 and SIA AC-01 are sold and were never opened. Some links are copies on a distributor's or another maker's site. "No link" means that no copy could be opened again when this page was written.
