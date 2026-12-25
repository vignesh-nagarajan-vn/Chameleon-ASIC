"""ARM trace over UART for the public-draw tests: the 16-byte frames of the
trace port formatter, and a run of bytes through uart_tx and uart_rx."""

from draw_bench import UartLink, UART_TX, UART_RX, uart_sender

BAUD = 250_000
RATE = 4e6


def formatter(items):
    """TPIU frames (CoreSight, trace formatter) for [(stream, byte)]. Even
    places hold a stream id (bit 0 set) or a byte without its lowest bit. The
    last byte has these lowest bits; next to an id a 1 means that the change
    comes after the next byte. Stream 0 fills the end."""
    todo, stream, frames = list(items), None, []
    while todo:
        body, low = [], 0
        for place in range(15):
            now = todo[0] if todo else (0, 0)
            after = todo[1] if len(todo) > 1 else (0, 0)
            if place % 2 == 0:
                if now[0] != stream:
                    stream = now[0]
                    body.append(stream << 1 | 1)
                    continue
                if after[0] != stream and place < 14:
                    # One byte of this stream is left: change after it.
                    low |= 1 << place // 2
                    stream = after[0]
                    body.append(stream << 1 | 1)
                    continue
                low |= (now[1] & 1) << place // 2
                body.append(now[1] & 0xFE)
            else:
                body.append(now[1])
            if todo:
                todo.pop(0)
        frames.append(body + [low])
    return frames


async def sent(b, data):
    """The samples of `data` sent by the chip."""
    link = await UartLink(b).open(BAUD)
    await link.send(data)
    return b.samples((UART_TX,), RATE)


async def received(b, data):
    """The samples of `data` received by the chip, which must be right."""
    link = await UartLink(b).open(BAUD)
    reader = link.receive(len(data))
    await b.wait(10 * link.bit)
    await uart_sender(b, UART_RX, BAUD, data, stop=2)
    assert await reader == data
    await b.wait(20 * link.bit)
    return b.samples((UART_RX,), RATE)
