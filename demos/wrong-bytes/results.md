# Every Outcome

Written by `judge.py --write` from the full run. The words are explained in the [README](README.md).

| Driver | Bytes sent | Runs on the chip | Error | Right values | Wrong once | Stays wrong | Wrong setting left | Hangs | Hangs if the byte stays wrong |
|---|---|---|---|---|---|---|---|---|---|
| ina219 | 42 | 274 |  | 29% | 60% | 6% | 5% |  | 10% |
| th02 | 24 | 143 |  | 38% | 62% |  |  |  | 25% |
| ens210 | 22 | 155 | 9% | 88% | <1% |  | 2% |  |  |
| ens210-single | 28 | 190 | 8% | 90% | 2% |  |  |  | 16% |
| bmp180 | 50 | 369 | 8% | 23% | 30% | 39% |  |  |  |
| dht20 | 22 | 150 | 7% | 25% | 68% |  |  |  |  |
| dht20-crc | 22 | 151 | 95% | 5% |  |  |  |  |  |
| max17262 | 86 | 579 |  | 18% | 77% | 1% | 5% |  | 2% |
| pmsa003i | 96 | 635 | 100% |  |  |  |  |  |  |
| bq27z746 | 30 | 203 |  | 10% | 90% |  |  |  |  |

Replay, all other values. Each line of driver code that asked for a byte, from the call stack while the chip held the bus:

| Driver | Line | Runs |
|---|---|---|
| ina219 | `ina219_sample_fetch`, `ina219.c:120` | bad setting: 565, stays wrong: 592, wrong: 352 |
| ina219 | `ina219_sample_fetch`, `ina219.c:131` | hangs, byte stays wrong: 381 |
| ina219 | `ina219_sample_fetch`, `ina219.c:138` | hangs, byte stays wrong: 384 |
| ina219 | `ina219_sample_fetch`, `ina219.c:154` | hangs, byte stays wrong: 256, wrong: 1509 |
| ina219 | `ina219_sample_fetch`, `ina219.c:165` | wrong: 1530 |
| ina219 | `ina219_sample_fetch`, `ina219.c:176` | wrong: 1530 |
| ina219 | `ina219_sample_fetch`, `ina219.c:187` | wrong: 1530 |
| th02 | `th02_sample_fetch`, `th02.c:92` | hangs, byte stays wrong: 765, wrong: 1905 |
| th02 | `th02_sample_fetch`, `th02.c:94` | hangs, byte stays wrong: 765, wrong: 1869 |
| ens210 | `ens210_init`, `ens210.c:297` | bad setting: 128 |
| ens210 | `ens210_sample_fetch`, `ens210.c:132` | wrong: 12 |
| ens210-single | `ens210_sample_fetch`, `ens210.c:124` | hangs, byte stays wrong: 1149, wrong: 128 |
| ens210-single | `ens210_sample_fetch`, `ens210.c:132` | wrong: 12 |
| bmp180 | `bmp180_init`, `bmp180.c:442` | stays wrong: 4958, wrong: 17 |
| bmp180 | `bmp180_sample_fetch`, `bmp180.c:247` | wrong: 1911 |
| bmp180 | `bmp180_sample_fetch`, `bmp180.c:252` | wrong: 1914 |
| dht20 | `dht20_sample_fetch`, `dht20.c:233` | wrong: 3825 |
| max17262 | `max17262_gauge_init`, `max17262.c:235` | stays wrong: 128 |
| max17262 | `max17262_gauge_init`, `max17262.c:254` | hangs, byte stays wrong: 127 |
| max17262 | `max17262_gauge_init`, `max17262.c:262` | hangs, byte stays wrong: 128 |
| max17262 | `max17262_gauge_init`, `max17262.c:270` | bad setting: 510 |
| max17262 | `max17262_gauge_init`, `max17262.c:329` | hangs, byte stays wrong: 127 |
| max17262 | `max17262_gauge_init`, `max17262.c:337` | hangs, byte stays wrong: 128 |
| max17262 | `max17262_gauge_init`, `max17262.c:351` | bad setting: 509 |
| max17262 | `max17262_sample_fetch`, `max17262.c:206` | wrong: 16830 |
| bq27z746 | `bq27z746_get_prop`, `bq27z746.c:137` | wrong: 1530 |
| bq27z746 | `bq27z746_get_prop`, `bq27z746.c:145` | wrong: 1530 |
| bq27z746 | `bq27z746_get_prop`, `bq27z746.c:161` | wrong: 765 |
| bq27z746 | `bq27z746_get_prop`, `bq27z746.c:165` | wrong: 1530 |
| bq27z746 | `bq27z746_get_prop`, `bq27z746.c:169` | wrong: 1530 |
