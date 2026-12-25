# Panasonic PAN1321 Bluetooth module

Public draw #10, group (b): AT commands on UART. No new program words.

| Role | Programs |
| --- | --- |
| Host | `programs/uart_tx`, `programs/uart_rx` |
| Module | the same two |

The host words are the characters of the lines, each line ends with CR LF. The test
runs `AT+JRES`, `JSEC`, `JSLN`, `JAAC`, `JSDA` and `JPRO` with the replies `ROK`, `OK`
and `ERR=n`, in both roles at 250 kbit/s.

Source: Could not be opened: PAN1321 AT command manual (the only copy found is behind a
bot check). The command names agree with the decoder's list. A search result quotes
`AT+JRES` with the answer `ROK`, and [a project
page](https://ohm.ninja/tiva-c-series-bluetooth-with-pan1321/) names JRES, JSEC, JSLN,
JDIS, JRLS and JAAC with the same meaning. The parameters are not checked.
