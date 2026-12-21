/* The program GDB debugs on Hazard3, through Chameleon's JTAG. */

volatile unsigned counter;

__attribute__((noinline)) void report(unsigned value)
{
    counter = value;
}

__attribute__((noinline)) unsigned next(unsigned value)
{
    return value + 1;
}

int main(void)
{
    unsigned n = 0;
    for (;;) {
        report(n);
        n = next(n);
    }
}
