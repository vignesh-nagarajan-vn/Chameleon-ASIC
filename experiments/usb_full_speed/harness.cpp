// The chip on a USB pair, one text line for each command. Only the pins are used.
// uio[0] and uio[2] are D+, uio[1] and uio[3] are D-. A digit is D+ * 2 + D-, for one clock of 60 MHz.
#include "Vchip.h"
#include <iostream>
#include <string>

constexpr int J = 2, released = -1;

struct Bench {
    Vchip dut;
    uint64_t clocks = 0;

    Bench() {
        dut.ena = 1;
        dut.ui_in = 128;  // SPI CS high
        dut.uio_in = 5;
        dut.rst_n = 0;
        run(16);
        dut.rst_n = 1;
        run(16);
    }

    int tick(int drive = released) {
        const int oe = dut.uio_oe & 3, level = dut.uio_out & 3;
        if (drive != released && oe) {
            std::cerr << "both sides drive at clock " << clocks << std::endl;
            std::exit(1);
        }
        int line = drive != released ? drive : oe ? (level & 1) << 1 | level >> 1 : J;
        dut.uio_in = (line >> 1 | (line & 1) << 1) * 5;
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        ++clocks;
        return line;
    }

    void run(int n, int drive = released) {
        while (n-- > 0) tick(drive);
    }

    std::string spi(const std::string &hex) {
        std::string result;
        for (char c : hex) {
            int nibble = c <= '9' ? c - '0' : c - 'a' + 10, value = 0;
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

    // Waits up to `limit` clocks for the chip to drive, then records until it lets go.
    std::string receive(int limit) {
        std::string line;
        int waited = 0;
        while (!(dut.uio_oe & 3)) {
            if (waited++ == limit) return "-1";
            tick();
        }
        while (dut.uio_oe & 3) {
            if (line.size() > 100000) {
                std::cerr << "the chip does not let go of the bus" << std::endl;
                std::exit(1);
            }
            line += '0' + tick();
        }
        return std::to_string(waited) + " " + line;
    }
};

int main() {
    std::ios::sync_with_stdio(false);
    Bench b;
    char op;
    std::string arg;
    while (std::cin >> op >> arg) {
        std::string result;
        switch (op) {
            case 's': result = b.spi(arg); break;
            case 't': for (char c : arg) b.tick(c - '0'); break;
            case 'r': result = b.receive(std::stoi(arg)); break;
            case 'i': b.run(std::stoi(arg)); break;
            case 'z': b.run(std::stoi(arg), 0); break;
            default: return 2;
        }
        std::cout << b.clocks << " " << result << std::endl;
    }
    b.dut.final();
}
