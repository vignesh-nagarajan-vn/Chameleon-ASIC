// The chip between two USB low-speed cables. Pads uio[1:0] are the computer's
// cable and uio[3:2] the device's, D- first. No access to anything inside.
//
// Commands, one a line: s HEX (SPI frame), t SYMBOLS (packet from the
// computer), r CLOCKS (receive for the computer), i CLOCKS (wait), z MS (bus
// reset), q (is the interrupt pin set), k (longest quiet time on the device's
// cable since the last k), n WIDTH,GAP,SEED (from now on spikes of WIDTH clocks
// reach the chip, on average GAP clocks apart on each line). Each is answered with "= clocks result". A packet
// that reaches the device is printed as "d SYMBOLS" and a reset as "z"; the
// caller answers a packet with one line: symbols, or "-". With a file name as
// argument, every change of the two cables goes there: clock, lines (uio[3:0]).
#include "Vtt_um_vignesh_nagarajan_vn_chameleon.h"
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <random>
#include <string>

constexpr int bit_clocks = 40, J = 1, released = -1;

struct Device {
    std::string symbols, reply;
    int prev = J, phase = 0, se0 = 0, wait = 0;
    int turn = 0;  // the device has its own clock: its answers begin at any phase
    size_t at = 0;
    bool reset_seen = false;
    uint64_t quiet = 0, longest = 0;

    int drive() {
        if (reply.empty() || wait > 0) return released;
        return reply[at / bit_clocks] - '0';
    }

    // One clock of the cable as the device sees it.
    void see(int pins, bool chip) {
        if (chip) quiet = 0;
        else longest = std::max(longest, ++quiet);
        if (!reply.empty()) {
            if (wait > 0) { --wait; return; }
            if (++at == reply.size() * bit_clocks) reply.clear(), at = 0;
            return;
        }
        if (pins == 0) {
            if (++se0 == 150 && !reset_seen) {
                std::cout << "z" << std::endl;
                reset_seen = true;
                symbols.clear();
            }
            return;
        }
        if (se0) {
            bool packet = !symbols.empty() && !reset_seen;
            if (!reset_seen && (se0 < 60 || se0 > 100)) {  // also a keep-alive
                std::cerr << "end of packet of " << se0 << " clocks" << std::endl;
                std::exit(1);
            }
            se0 = 0, reset_seen = false, prev = pins, phase = 0;
            if (packet) {
                std::cout << "d " << symbols << std::endl;
                symbols.clear();
                std::string line;
                if (!(std::cin >> line)) std::exit(1);
                if (line != "-") reply = line, at = 0, wait = 4 * bit_clocks + (turn = (turn + 7) % bit_clocks);
            }
            return;
        }
        if (symbols.empty() && pins == J) { prev = J; return; }
        phase = pins == prev ? (phase + 1) % bit_clocks : 1;
        prev = pins;
        if (phase == bit_clocks / 2) symbols += '0' + pins;
    }
};

struct Bench {
    Vtt_um_vignesh_nagarajan_vn_chameleon dut;
    Device device;
    uint64_t clocks = 0;
    std::ofstream wave;
    int last = -1;
    int width = 0, spike[4] = {0, 0, 0, 0};
    double gap = 1;
    std::mt19937_64 rng;

    explicit Bench(const char *file) {
        if (file) wave.open(file);
        dut.ena = 1;
        dut.ui_in = 128;  // SPI CS high
        dut.uio_in = J | J << 2;
        dut.rst_n = 0;
        run(16);
        dut.rst_n = 1;
        run(16);
    }

    int cable(int shift, int drive) {
        const int oe = dut.uio_oe >> shift & 3, out = dut.uio_out >> shift & 3;
        if (drive != released && oe) {
            std::cerr << "both ends drive cable " << shift / 2 << " at clock " << clocks << ", chip " << out << " oe " << oe << ", other end " << drive << ", reply at " << device.at << std::endl;
            std::exit(1);
        }
        return drive != released ? drive : (J & ~oe) | (out & oe);
    }

    int tick(int drive = released) {
        const int up = cable(0, drive), down = cable(2, device.drive());
        const bool chip = dut.uio_oe >> 2 & 3;
        int chip_sees = up | down << 2;
        for (int k = 0; width && k < 4; ++k) {
            if (spike[k]) --spike[k];
            else if (std::uniform_real_distribution<>()(rng) * gap < 1) spike[k] = width;
            if (spike[k]) chip_sees ^= 1 << k;
        }
        dut.uio_in = chip_sees;
        dut.clk = 0;
        dut.eval();
        dut.clk = 1;
        dut.eval();
        ++clocks;
        const int lines = up | down << 2;
        if (lines != last && wave.is_open()) wave << clocks << ' ' << lines << '\n';
        last = lines;
        if (dut.rst_n) device.see(down, chip);
        return up;
    }

    void run(int64_t n, int drive = released) {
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
                std::cerr << "the computer's cable is stuck" << std::endl;
                std::exit(1);
            }
            quiet = (dut.uio_oe & 3) ? 0 : quiet + 1;
            tick();
        }
        for (char c : symbols) run(bit_clocks, c - '0');
    }

    std::string receive(int timeout) {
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

int main(int argc, char **argv) {
    Bench b(argc > 1 ? argv[1] : nullptr);
    std::string op, arg;
    while (std::cin >> op >> arg) {
        std::string result;
        switch (op[0]) {
            case 's': result = b.spi(arg); break;
            case 't': b.send(arg); break;
            case 'r': result = b.receive(std::stoi(arg)); break;
            case 'i': b.run(std::stoll(arg)); break;
            case 'z': b.run(std::stoll(arg) * 60000, 0); break;
            case 'q': result = b.dut.uo_out >> 6 & 1 ? "1" : "0"; break;
            case 'k': result = std::to_string(b.device.longest); b.device.longest = b.device.quiet = 0; break;
            case 'n': {
                unsigned long long seed;
                if (std::sscanf(arg.c_str(), "%d,%lf,%llu", &b.width, &b.gap, &seed) != 3) return 2;
                b.rng.seed(seed);
                break;
            }
            default: return 2;
        }
        std::cout << "= " << b.clocks << " " << result << std::endl;
    }
    b.dut.final();
}
