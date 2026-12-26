# CFP optical module

Public draw #33, group (b): the register tables of a CFP module on MDIO clause 45. No new
program words, the station is `programs/mdio/mdio_sta.cham`.

The host words are address, read, read with increment and write frames to device 1. The
test reads the first register of seven tables and the module identifier.

Source: [CFP MSA Management Interface Specification
2.6](https://approvednetworks.com/content/msa/CFP_MSA_MIS.pdf), section 2.4 and table 2.
Opened and compared on 2026-12-25. The program and the test agree with it.

Limits: station role only. `mdio_phy.cham` has clause 22 registers and cannot play the
module. sigrok shows the value of the identifier only, for the other tables the name.
