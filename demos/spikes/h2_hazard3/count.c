// G5 spike (H2): a freestanding program for Hazard3, so GDB has symbols to
// break on and a variable to read. Started by Hazard3's test/sim/common/init.S.
volatile unsigned int counter;

__attribute__((noinline)) void tick(void) {
    counter = counter + 1;
}

int main(void) {
    for (;;)
        tick();
}

// init.S sets up the stack and jumps here (normally libc's crt0).
void _start(void) {
    counter = 0;
    main();
}
