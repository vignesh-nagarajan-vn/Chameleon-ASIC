// One line per SPI frame or USB packet. No internal RTL access.
#include "Vchip.h"
#include <iostream>
#include <string>

constexpr int bit_clocks = 40, J = 1, released = -1;

struct Bench {
    Vchip dut;
    uint64_t clocks = 0;

    Bench() {
        dut.ena = 1;
        dut.ui_in = 128;  // SPI CS high
        dut.rst_n = 0;
        run(16);
        dut.rst_n = 1;
        run(16);
    }

    int tick(int drive = released) {
        const int oe = dut.uio_oe & 3;
        if (drive != released && oe) {
            std::cerr << "USB contention at clock " << clocks << std::endl;
            std::exit(1);
        }
        int pins = drive == released ? (J & ~oe) | (dut.uio_out & oe) : drive;
        dut.uio_in = pins;
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        ++clocks;
        return pins;
    }

    void run(int n, int drive = released) {
        while (n-- > 0) tick(drive);
    }

    std::string spi(const std::string &hex) {
        std::string result;
        for (char c : hex) {
            int nibble = c <= '9' ? c - '0' : c - 'a' + 10;
            int value = 0;
            for (int mask = 8; mask; mask >>= 1) {
                dut.ui_in = (nibble & mask) ? 32 : 0;
                run(6);
                value = (value << 1) | (dut.uo_out >> 7);
                dut.ui_in |= 64;
                run(6);
            }
            result += "0123456789abcdef"[value];
        }
        dut.ui_in = 0;
        run(6);
        dut.ui_in = 128;
        run(6);
        return result;
    }

    void send(const std::string &symbols) {
        int quiet = 0;
        for (int i = 0; quiet < 2 * bit_clocks; ++i) {
            if (i == 200 * bit_clocks) {
                std::cerr << "USB stuck busy" << std::endl;
                std::exit(1);
            }
            quiet = (dut.uio_oe & 3) ? 0 : quiet + 1;
            tick();
        }
        for (char c : symbols) run(bit_clocks, c - '0');
    }

    std::string receive(int timeout) {
        // Re-centre on transitions as in PinBus.receive.
        std::string symbols;
        int prev = J, phase = 0;
        while (timeout-- > 0) {
            prev = tick();
            if (prev != J) break;
        }
        if (prev == J) return symbols;
        for (int i = 0; i < 200 * bit_clocks; ++i) {
            int cur = tick();
            phase = cur == prev ? (phase + 1) % bit_clocks : 1;
            prev = cur;
            if (phase == bit_clocks / 2) {
                symbols += '0' + cur;
                if (cur == 0) break;
            }
        }
        return symbols;
    }
};

int main() {
    Bench b;
    char op;
    std::string arg;
    while (std::cin >> op >> arg) {
        std::string result;
        switch (op) {
            case 's': result = b.spi(arg); break;
            case 't': b.send(arg); break;
            case 'r': result = b.receive(std::stoi(arg)); break;
            case 'i': b.run(std::stoi(arg)); break;
            case 'z': b.run(600000, 0); break; // 10 ms bus reset
            default: return 2;
        }
        std::cout << b.clocks << " " << result << std::endl;
    }
    b.dut.final();
}
