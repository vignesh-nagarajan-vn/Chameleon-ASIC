# Gray code and rotary encoder

Public draw #71, group (a). New words: `gray_out.cham` and `gray_in.cham`.

| Program | Does |
| --- | --- |
| `gray_out` | Moves a position up or down by a number of steps at a given speed and shows it in Gray code. With 2 bits it is a rotary encoder |
| `gray_in` | Turns a code of up to 8 bits into a binary number at each change |

Source: Gray's code, US patent 2632058. The code is common knowledge.

Limits: `gray_in` gives the position inside one turn of the code. For a 2-bit encoder the
host adds up the steps. It needs about 1 us per change, less the time of the host.
