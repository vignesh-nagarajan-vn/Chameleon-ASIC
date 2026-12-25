#include "i2c.h"

#define PINS (*(volatile unsigned *) 0x40000000)    /* write: pull low. read: level */
#define SCL  1u
#define SDA  2u
#define HALF 300                                    /* half a bit, 100 kHz at 60 MHz */

static unsigned pulled;

static void pull(unsigned pin, int low)
{
    pulled = low ? pulled | pin : pulled & ~pin;
    PINS = pulled;
}

void i2c_delay(unsigned clocks)
{
    unsigned start, now;
    __asm__ volatile("csrr %0, mcycle" : "=r"(start));
    do
        __asm__ volatile("csrr %0, mcycle" : "=r"(now));
    while (now - start < clocks);
}

static void wait_for_clock(void)
{
    pull(SCL, 0);
    while (!(PINS & SCL))                           /* a device may hold it low */
        ;
}

static int clock_bit(int bit)
{
    int level;
    pull(SDA, !bit);
    i2c_delay(HALF);
    wait_for_clock();
    i2c_delay(HALF);
    level = (PINS & SDA) != 0;
    pull(SCL, 1);
    return level;
}

static void start(void)
{
    pull(SDA, 0);
    i2c_delay(HALF);
    wait_for_clock();
    i2c_delay(HALF);
    pull(SDA, 1);
    i2c_delay(HALF);
    pull(SCL, 1);
}

static void stop(void)
{
    pull(SDA, 1);
    i2c_delay(HALF);
    wait_for_clock();
    i2c_delay(HALF);
    pull(SDA, 0);
    i2c_delay(HALF);
}

static void send(byte value)
{
    for (int bit = 7; bit >= 0; bit--)
        clock_bit(value >> bit & 1);
    clock_bit(1);                                   /* the device's ACK */
}

static byte receive(void)
{
    byte value = 0;
    for (int bit = 0; bit < 8; bit++)
        value = (byte) (value << 1 | clock_bit(1));
    clock_bit(1);                                   /* no more bytes, please */
    return value;
}

/* A device that was cut off in the middle of a byte lets go after nine clocks. */
void i2c_init(void)
{
    pull(SCL, 1);
    for (int n = 0; n < 9; n++)
        clock_bit(1);
    stop();
}

void i2c_write_register(byte device, byte reg, byte value)
{
    start();
    send((byte) (device << 1));
    send(reg);
    send(value);
    stop();
}

byte i2c_read_register(byte device, byte reg)
{
    byte value;
    start();
    send((byte) (device << 1));
    send(reg);
    start();
    send((byte) (device << 1 | 1));
    value = receive();
    stop();
    return value;
}
