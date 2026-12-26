"""For public-draw protocols of text lines on a UART: one exchange where the
chip is the host, and one where it is the device."""

from draw_bench import UartLink, UART_TX, UART_RX, uart_sender


async def as_host(b, link, baud, lines):
    """[(command, reply)] in bytes: the chip sends, a bench device answers.
    Returns what the chip received."""
    got = []
    for command, reply in lines:
        await link.send(command)
        task = link.receive(len(reply))
        await uart_sender(b, UART_RX, baud, reply)
        got.append(bytes(await task))
        await b.wait(20)
    return got


async def as_device(b, link, baud, lines):
    """The other way round: a bench host sends, the chip answers."""
    got = []
    for command, reply in lines:
        task = link.receive(len(command))
        await uart_sender(b, UART_RX, baud, command)
        got.append(bytes(await task))
        await link.send(reply)
        await b.wait(20)
    return got


async def both_ways(b, baud, lines, chip_is_host):
    link = await UartLink(b).open(baud)
    got = await (as_host if chip_is_host else as_device)(b, link, baud, lines)
    want = [bytes(line[1 if chip_is_host else 0]) for line in lines]
    assert got == want, (got, want)
    await b.wait(30)
    return b


PINS = (UART_TX, UART_RX)
