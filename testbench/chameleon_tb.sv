// Chameleon speaks UART, SPI and I2C at the same time, with random traffic.
//
//   bash testbench/run.sh             // build, random rounds, planted faults
//
// Everything goes through the pins. The host loads four programs over SPI, then feeds
// four engines at once. Three models of ours sit at the other ends: a UART, an SPI
// target that answers random bytes, and an I2C memory that stretches the clock. The
// scoreboard compares every byte in both directions. uart_rules.sv, spi_rules.sv and
// i2c_rules.sv watch the wires on every clock.
//
// +rounds=N +verilator+seed+N    other traffic
// +wires=FILE          writes every change of the eight wires, for scripts/figures/buses.py
// +fault=NAME          breaks one thing on purpose: a rule or the scoreboard must notice
`timescale 1ns / 1ps
`include "rules.svh"

module chameleon_tb;
  `include "programs.svh"
  typedef logic [31:0] word;

  // ---------------------------------------------------------------- the chip
  logic clk = 0, rst_n = 0, on = 0;
  always #8.333 clk = ~clk;                         // 60 MHz
  logic [7:0] ui = 8'h83, uo, uio_out, uio_oe;
  wire scl, sda;
  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in(ui), .uo_out(uo), .uio_in({6'b111111, sda, scl}), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));

  string fault = "none";
  int errors = 0, compared = 0, all_busy = 0;
  task automatic check(input string what, input word got, input word want);
    compared++;
    if (got !== want) begin
      errors++;
      if (errors < 5) $display("  %0t ns  %s: %h, expected %h", longint'($time), what, got, want);
    end
  endtask

  // ---------------------------------------------------------------- the wires
  // Faults act between the chip and everything that watches it
  int since_edge = 0;
  logic f_mosi = 0, f_sck = 0, f_cs = 0, f_sda = 0, f_scl = 0, f_tx = 0, late = 0;
  wire tx   = uo[0] ^ f_tx;
  wire sck  = uo[1] ^ f_sck;
  wire mosi = uo[2] ^ f_mosi;
  wire cs_n = uo[3] ^ f_cs;
  wire chip_scl = uio_oe[0] ^ f_scl, chip_sda = uio_oe[1] ^ f_sda;
  logic target_scl = 0, target_sda = 0;             // 1 pulls the line low
  assign scl = !(chip_scl || target_scl);
  assign sda = !(chip_sda || target_sda);

  // ---------------------------------------------------------------- the rules
  real uart_bit = 520.0;
  int i2c_tick = 80;
  uart_rules uart_wire (.clk, .on, .line(tx), .bit_clocks(uart_bit));
  spi_rules  spi_wire  (.clk, .on, .sck, .mosi, .cs_n);
  i2c_rules  i2c_wire  (.clk, .on, .scl, .sda, .oe({chip_sda, chip_scl}),
                        .out(fault == "push_pull" ? 2'b11 : uio_out[1:0]), .standard_mode(i2c_tick >= 80));

  // ---------------------------------------------------------------- the host's SPI
  task automatic spi_byte(input logic [7:0] send, output logic [7:0] got);
    for (int i = 7; i >= 0; i--) begin
      ui[5] = send[i];
      repeat (6) @(negedge clk);
      got[i] = uo[7];
      ui[6] = 1;
      repeat (6) @(negedge clk);
      ui[6] = 0;
    end
  endtask
  task automatic frame(input logic [7:0] command, input logic [15:0] address, input word send[$], output word got[$]);
    logic [7:0] b, back[4];
    ui[7] = 0;
    repeat (6) @(negedge clk);
    foreach (back[i]) if (i < 3) spi_byte(i == 0 ? command : i == 1 ? address[15:8] : address[7:0], b);
    if (command == 2) spi_byte(0, b);
    got = {};
    foreach (send[n]) begin
      foreach (back[i]) spi_byte(send[n][31-8*i-:8], back[i]);
      got.push_back({back[0], back[1], back[2], back[3]});
    end
    repeat (6) @(negedge clk);
    ui[7] = 1;
    repeat (8) @(negedge clk);
  endtask
  task automatic write(input logic [15:0] address, input word send[$]);
    word none[$];
    frame(1, address, send, none);
  endtask
  task automatic read(input logic [15:0] address, input int count, output word got[$]);
    word zeros[$];
    repeat (count) zeros.push_back(0);
    frame(2, address, zeros, got);
  endtask

  // ---------------------------------------------------------------- the traffic of a round
  word to_chip[4][$], from_chip[4][$];              // what the host sends, what it should get
  logic [7:0] uart_out[$], uart_in[$], spi_out[$], spi_back[$];
  logic [7:0] memory[256], mirror[256];             // the I2C memory, and what it should hold

  function automatic word i2c_word(input logic [7:0] data, input bit start, input bit stop, input bit write_it, input bit ack);
    return {16'b0, start, write_it ? {~data, 1'b0} : {8'b0, ack}, stop, 5'b0};
  endfunction

  function automatic void plan();
    logic [7:0] b, address;
    int count;
    repeat ($urandom_range(12, 4)) begin
      b = 8'($urandom);
      uart_out.push_back(b);
      to_chip[0].push_back(32'(b));
      b = 8'($urandom);
      uart_in.push_back(b);
      from_chip[1].push_back(32'(b));
    end
    repeat ($urandom_range(3, 1)) begin             // SPI transfers of 1 to 16 bytes
      count = $urandom_range(3) == 0 ? 1 : $urandom_range(3) == 0 ? 16 : $urandom_range(16, 1);
      to_chip[2].push_back({16'(count - 1), 16'b0});
      repeat (count) begin
        b = 8'($urandom);
        spi_out.push_back(b);
        to_chip[2].push_back({b, 24'b0});
        b = 8'($urandom);
        spi_back.push_back(b);
        from_chip[2].push_back(32'(b));
      end
    end
    repeat ($urandom_range(3, 1)) begin             // I2C: write some bytes, read some back
      address = 8'($urandom);
      count = $urandom_range(4, 1);
      if ($urandom_range(5) == 0) begin             // nobody lives at this address
        to_chip[3].push_back(i2c_word(8'h42, 1, 1, 1, 0));
        from_chip[3].push_back({23'b0, 8'h42, 1'b1});
        continue;
      end
      to_chip[3].push_back(i2c_word(8'hA0, 1, 0, 1, 0));
      from_chip[3].push_back({23'b0, 8'hA0, 1'b0});
      to_chip[3].push_back(i2c_word(address, 0, 0, 1, 0));
      from_chip[3].push_back({23'b0, address, 1'b0});
      if ($urandom_range(1) == 0) begin
        for (int i = 0; i < count; i++) begin
          b = 8'($urandom);
          mirror[address + 8'(i)] = b;
          to_chip[3].push_back(i2c_word(b, 0, i == count - 1, 1, 0));
          from_chip[3].push_back({23'b0, b, 1'b0});
        end
      end else begin
        to_chip[3].push_back(i2c_word(8'hA1, 1, 0, 1, 0));
        from_chip[3].push_back({23'b0, 8'hA1, 1'b0});
        for (int i = 0; i < count; i++) begin
          to_chip[3].push_back(i2c_word(0, 0, i == count - 1, 0, i < count - 1));
          from_chip[3].push_back({23'b0, mirror[address + 8'(i)], i == count - 1});
        end
      end
    end
  endfunction

  // ---------------------------------------------------------------- the UART at the other end
  task automatic uart_listen();                     // reads what the chip sends
    logic [7:0] b;
    while (uart_out.size() > 0) begin
      @(negedge tx);
      #(uart_bit * 1.5 * 16.666);
      foreach (b[i]) begin
        b[7-i] = tx;                                // foreach counts down, the line is lowest bit first
        #(uart_bit * 16.666);
      end
      check("UART, the chip sends", 32'(b), 32'(uart_out.pop_front()));
    end
  endtask
  task automatic uart_talk();                       // its clock is up to 1 % off
    real bit_ns = uart_bit * 16.666 * (0.99 + 0.0001 * $urandom_range(200));
    foreach (uart_in[n]) begin
      ui[0] = 0;
      #(bit_ns);
      for (int i = 0; i < 8; i++) begin
        ui[0] = uart_in[n][i];
        #(bit_ns);
      end
      ui[0] = 1;
      #(bit_ns * $urandom_range(8, 1));
      while (n + 1 + from_chip[1].size() - uart_in.size() > 1) #(bit_ns);     // the chip holds two bytes
    end
  endtask

  // ---------------------------------------------------------------- the SPI target
  logic [7:0] spi_got;
  int spi_bits = 0;
  always @(negedge cs_n or negedge sck) if (on && !cs_n) 
    ui[1] = spi_bits / 8 < spi_back.size() ? spi_back[spi_bits / 8][7 - spi_bits % 8] : 1'b0;
  always @(posedge sck) if (on && !cs_n) begin
    spi_got = {spi_got[6:0], mosi};
    spi_bits++;
    if (spi_bits % 8 == 0) check("SPI, the chip sends", 32'(spi_got), spi_out.size() > 0 ? 32'(spi_out.pop_front()) : 'x);
  end

  // ---------------------------------------------------------------- the I2C memory, address 0x50
  logic [7:0] shift, pointer;
  int place = 0, stretch = 0;
  enum {IGNORE, ADDRESS, POINTER, WRITE, READ} state = IGNORE;
  logic scl_was = 1, sda_was = 1;
  always @(negedge clk) begin
    if (stretch > 0) stretch--;
    if (scl && scl_was && sda_was && !sda) begin state = ADDRESS; place = 0; end          // START
    else if (scl && scl_was && !sda_was && sda) begin state = IGNORE; place = 0; end      // STOP
    else if (scl && !scl_was) begin shift = {shift[6:0], sda}; place++; end
    else if (!scl && scl_was) begin
      target_sda <= 0;
      if (place == 8) begin                         // a byte is complete: acknowledge it
        if (state == ADDRESS && shift[7:1] != 7'h50) state = IGNORE;
        if (state == WRITE) begin memory[pointer] = shift; pointer++; end
        if (state == POINTER) pointer = shift;
        if (state inside {ADDRESS, POINTER, WRITE}) target_sda <= 1;
      end else if (place == 9) begin
        place = 0;
        if (state == READ && shift[0]) state = IGNORE;          // the last byte was not acknowledged
        else if (state == ADDRESS) state = shift[1] ? READ : POINTER;   // {R/W, ACK} are in shift[1:0]
        else if (state == POINTER) state = WRITE;
        if (state != IGNORE && $urandom_range(3) == 0) stretch = $urandom_range(1500, 100);
      end
      if (state == READ && place < 8) target_sda <= !memory[pointer][7-place];
      if (state == READ && place == 7) pointer++;
    end
    target_scl <= stretch > 0;
    scl_was = scl;
    sda_was = sda;
  end

  // ---------------------------------------------------------------- faults, one at a time
  int rises = 0;
  always @(posedge sck) rises++;
  always @(negedge clk) begin
    f_mosi <= fault == "mosi_glitch" && sck && spi_wire.width >= 2 && rises % 40 == 7;
    f_sck  <= fault == "clock_idles_high" && cs_n || fault == "extra_clock" && cs_n && $urandom_range(5000) < 8
              || fault == "clock_spike" && !cs_n && rises % 32 == 5 && $urandom_range(20) == 0;
    f_cs   <= fault == "select_drops" && rises % 24 == 11;
    f_tx   <= fault == "uart_spike" && $urandom_range(2000) == 0 || fault == "stop_bit_low" && uart_wire.busy && uart_wire.place > 8.98;
    f_sda  <= fault == "sda_glitch" && scl && i2c_wire.bits == 4 && !chip_sda && !target_sda
              || fault == "early_start" && scl && !chip_sda && i2c_wire.bits == 1 && i2c_wire.high == 8
              || fault == "sda_late" && !scl && i2c_wire.low > 4 * i2c_tick - 6
              || fault == "early_stop" && scl && uio_oe[1] && i2c_wire.bits == 1 && i2c_wire.high >= 4
              || fault == "no_pause" && scl && !uio_oe[1] && i2c_wire.quiet >= 20 && i2c_wire.quiet < 60;
    f_scl  <= fault == "scl_early" && chip_scl && !target_scl && i2c_wire.low == 40
              || fault == "scl_short" && !chip_scl && i2c_wire.high >= 12 && i2c_wire.high < 20
              || fault == "short_hold" && !uio_oe[0] && uio_oe[1] && i2c_wire.bits == 0 && i2c_wire.hold > 10 && i2c_wire.hold < 200;
  end

  // ---------------------------------------------------------------- a round
  function automatic bit done();
    return from_chip[0].size() + from_chip[1].size() + from_chip[2].size() + from_chip[3].size()
         + to_chip[0].size() + to_chip[2].size() + to_chip[3].size() + uart_out.size() == 0;
  endfunction

  task automatic serve();                           // the host: keeps four engines going
    word got[$], one[$];
    int room, level, idle = 0;
    while (!done() && idle < 4000) begin
      idle++;
      for (int e = 0; e < 4; e++) begin
        read(16'h1022 + 16'(e * 64), 1, got);       // FIFO_STATUS
        room = 2 - int'(got[0][1:0]);
        level = int'(got[0][3:2]);
        if (level > 0) begin
          read(16'h1021 + 16'(e * 64), level, got);
          foreach (got[i]) begin
            idle = 0;
            check($sformatf("host reads engine %0d", e), got[i], from_chip[e].size() > 0 ? from_chip[e].pop_front() : 'x);
          end
        end
        one = {};
        while (one.size() < room && to_chip[e].size() > 0) one.push_back(to_chip[e].pop_front());
        if (one.size() > 0) write(16'h1020 + 16'(e * 64), one);
      end
    end
    if (!done()) begin
      errors++;
      $display("  the round does not finish: %0d %0d %0d %0d words are missing", uart_out.size(),
               from_chip[1].size(), from_chip[2].size(), from_chip[3].size());
    end
  endtask

  task automatic round(input int number);
    word words[$], got[$];
    int divs[4], slots;
    on = 0;
    rst_n = 0;                                      // each round starts from reset, at other speeds
    ui = 8'h83;
    foreach (to_chip[e]) begin to_chip[e] = {}; from_chip[e] = {}; end
    uart_out = {}; uart_in = {}; spi_out = {}; spi_back = {};
    spi_bits = 0;
    repeat (20) @(negedge clk);
    rst_n = 1;
    repeat (20) @(negedge clk);

    // UART 57,600 to 1,000,000 baud, SPI up to 5 MHz, I2C up to 375 kHz; 16.8 fixed point
    uart_bit = 60.0e6 / (57600.0 * (1000000.0 / 57600.0) ** (real'($urandom_range(1000)) / 1000.0));
    divs[0] = int'(uart_bit / 8.0 * 256.0);
    divs[1] = int'(uart_bit / 16.0 * 256.0);
    divs[2] = 256 * $urandom_range(12, 1);
    slots = $urandom_range(2) == 0 ? $urandom_range(30, 20) : $urandom_range(19, 5);
    divs[3] = 256 * slots;
    i2c_tick = 4 * slots;

    read(16'h1400, 1, got);
    check("ID", got[0], 32'h43480002);
    words = {};
    foreach (PROGRAM[i]) words.push_back(PROGRAM[i]);
    if (fault == "wrong_instruction") words[2] = words[2] ^ 32'h1;    // 7 bits instead of 8
    write(0, words);
    read(0, PROGRAM_WORDS, got);
    foreach (got[i]) check("program memory", got[i], words[i]);
    for (int e = 0; e < 4; e++) begin
      words = {CONFIG[e][0], CONFIG[e][1], word'(divs[e]), CONFIG[e][3]};
      if (e == 0 && fault == "baud_off") words[2] = word'(divs[0] * 103 / 100);
      write(16'h1000 + 16'(e * 64), words);
    end
    // uo[0] TX, uo[1] SCK, uo[2] MOSI, uo[3] CS_N. uio[0] SCL, uio[1] SDA
    write(16'h1100, '{32'd0, 32'd16, 32'd17, 32'd19});
    write(16'h1108, '{32'h1_1818, 32'h1_1919});
    // Engine inputs: uart_rx pin 0 is ui[0], spi pin 2 is ui[1], i2c pins 0 and 1 are uio[0] and uio[1]
    write(16'h1111, '{32'hFFFF_FFF0, 32'hFFFF_F1FF, 32'hFFFF_FF65});
    for (int e = 0; e < 4; e++) write(16'h1008 + 16'(e * 64), '{32'd1});
    repeat (4 * 4 * 30) @(negedge clk);
    plan();
    on = 1;
    fork
      serve();
      uart_talk();
      uart_listen();
    join_any
    wait (done() || errors > 0);
    repeat (20 * i2c_tick + 2000) @(negedge clk);   // the last STOP and chip select
    disable fork;                                   // the models of this round end with it
    foreach (memory[i]) if (memory[i] !== mirror[i]) check("I2C memory", 32'(memory[i]), 32'(mirror[i]));
  endtask

  // How many protocols are in the middle of a transfer at the same clock
  always @(posedge clk) if (on && uart_wire.busy && !cs_n && i2c_wire.bits > 0 && !ui[0]) all_busy++;

  int file = 0, now = 0;
  string path;
  wire [7:0] wires = {sda, scl, cs_n, ui[1], mosi, sck, ui[0], tx};
  always @(posedge clk) begin
    now++;
    if (file != 0 && on && $changed(wires)) $fdisplay(file, "%0d %0d", now, $sampled(wires));
  end

  int rounds = 4, broken = 0;
  initial begin
    void'($value$plusargs("rounds=%d", rounds));
    void'($value$plusargs("fault=%s", fault));
    if ($value$plusargs("wires=%s", path)) file = $fopen(path, "w");
    foreach (memory[i]) begin memory[i] = 8'($urandom); mirror[i] = memory[i]; end
    for (int n = 0; n < rounds && (fault != "none" || errors == 0); n++) round(n);
    on = 0;
    foreach (score::broken[rule]) broken += score::broken[rule];
    foreach (score::seen[what]) $display("  seen %6d x %s", score::seen[what], what);
    $display("%s: %0d rounds, %0d bytes and words compared, %0d wrong, %0d broken rules, %0d clocks with all four in a transfer",
             errors + broken == 0 ? "PASS" : "FAIL", rounds, compared, errors, broken, all_busy);
    $finish;
  end
endmodule
