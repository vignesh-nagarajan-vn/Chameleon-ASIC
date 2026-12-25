# IEEE-488 (GPIB)

Public draw #40, group (a). All words are new.

| Role | Programs |
| --- | --- |
| Controller and talker | `gpib_source.cham` (DAV, EOI, ATN), `gpib_dio.cham` (DIO1 to DIO8) |
| Listener | `gpib_acceptor.cham` (NRFD, NDAC), `gpib_take.cham` (DIO1 to DIO8) |

Each role has two engines, because 8 data lines fill the 8 pins of one engine. Both sides
of the three-wire handshake wait without a limit: a slow listener holds the talker, and a
slow host holds the bus. DAV comes at least 2 us after the data.

The host words are the inverted bytes, with EOI and ATN beside them. The host builds the
address bytes and looks at them in the listener role.

Source: [GPIB notes of the University of
Toronto](https://faraday.physics.utoronto.ca/PVB/Drummond/Micro/ln_par.pdf), three-wire
handshake. Opened and compared on 2026-12-25. Could not be opened: IEEE 488.1 (not
free). The order of the handshake agrees with it. The times are not checked against the
standard.

Limits: IFC, REN and SRQ are not driven, a free pin and host software can do that. No
parallel poll. The listener takes every byte, also when it is not addressed. The
listener role gives the host no EOI and ATN levels: it has to read them as pins. GPIB
needs external open-collector drivers.
