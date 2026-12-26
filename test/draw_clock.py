"""Real-time clocks for the public-draw tests: a random date and its BCD."""


def bcd(value):
    return value // 10 << 4 | value % 10


def moment(r):
    """day, weekday (0 to 6), month, year, hour, minute, second."""
    return (r.randrange(1, 29), r.randrange(7), r.randrange(1, 13), r.randrange(24, 99),
            r.randrange(24), r.randrange(60), r.randrange(60))
