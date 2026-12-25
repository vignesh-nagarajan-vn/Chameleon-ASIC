# Panasonic PAN1321 Bluetooth module

Public draw #10, group (b): AT commands on UART. No new program words.

| Role | Programs |
| --- | --- |
| Host | `programs/uart_tx`, `programs/uart_rx` |
| Module | the same two |

The host words are the characters of the lines, each line ends with CR LF. The test
runs `AT+JRES`, `JSEC`, `JSLN`, `JAAC`, `JSDA` and `JPRO` with the replies `ROK`, `OK`
and `ERR=n`, in both roles at 250 kbit/s.

Source: the eUniStone / PAN1321 AT command manual, known from general use. Not opened
in this session. The command names agree with the decoder's list.
