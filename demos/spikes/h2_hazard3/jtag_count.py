"""Count JTAG work in a remote_bitbang byte dump (Hazard3 tb --jtagdump).

Writes are '0'..'7' (TCK, TMS, TDI in bits 2, 1, 0); 'R' reads TDO.
Prints TCK rising edges and TDO reads, and what they cost through
Chameleon's JTAG program (16 TCK per host word)."""
import sys

data = open(sys.argv[1], 'rb').read()
tck_prev, edges, reads = 0, 0, 0
for b in data:
    c = chr(b)
    if '0' <= c <= '7':
        tck = (b - 48) >> 2 & 1
        edges += tck and not tck_prev
        tck_prev = tck
    elif c == 'R':
        reads += 1
words = (edges + 15) // 16
print(f'{len(data)} bitbang bytes, {edges} TCK cycles, {reads} TDO reads')
print(f'Through programs/jtag: {words} host words of 16 TCK each')
