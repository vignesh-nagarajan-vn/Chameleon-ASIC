"""The verdict on one recording: RULE.md, as code. Run test_score.py after a change."""

RECEIVER = {'NEC': 'ir_nec', 'RC5': 'ir_rc5', 'RC6': 'ir_rc6', 'RC6A': 'ir_rc6', 'SIRCS': 'ir_sirc', 'SAMSUNG': 'ir_irmp'}


def merged(messages):
    """Equal neighbours are one key that is held down."""
    out = []
    for m in messages:
        if not out or out[-1] != m:
            out.append(m)
    return out


def receiver(message):
    return RECEIVER.get(message[0].split(' ')[0])


def score(irmp, chip):
    """(verdict, what IRMP reads, what the chip reads). `irmp` is [(protocol, address, command, repeat)], `chip` has the
    list of each receiver: messages, and words for repeat codes and errors, which do not count."""
    want = merged(tuple(x[:3]) for x in irmp if x[0] in RECEIVER)
    got = [m for one in chip for m in merged(tuple(x) for x in one if isinstance(x, (tuple, list)))]
    if not want:
        return ('chip alone' if got else 'neither'), want, got
    asked = {receiver(m) for m in want}
    if any(receiver(m) in asked and m not in want for m in got):
        return 'wrong', want, got
    for one in asked:           # each receiver for itself, because two of them have no common order
        if merged(m for m in want if receiver(m) == one) != merged(m for m in got if receiver(m) == one):
            return 'silent', want, got
    return ('ghost' if any(receiver(m) not in asked for m in got) else 'right'), want, got
