// From Byte to Code in one FPGA: a SQRL Acorn CLE-215+ (Artix-7 200T), as in fpga/acorn.
//
//   src/chameleon.v     the frozen chip, as it is, at 60 MHz. It sits in the middle of the I2C bus
//                       and on the JTAG port of the processor
//   hazard3_soc.v       the microcontroller of demos/jtag-gdb, as it is, at 30 MHz
//   device (below)      two devices on the bus, a model. The host fills them for each bug
//
// The wiring is that of demos/wire-to-code/rtl/w2c_top.v. There is no pin of the board in it:
//
//   uo[2:0], ui[3]      TCK, TMS, TDI, TDO of the microcontroller
//   uio[1:0]            SCL and SDA of the microcontroller
//   uio[3:2]            SCL and SDA of the devices
//   ui[7:5], uo[7:6]    the chip's SPI port and its interrupt, driven from the JTAG port of the FPGA
//
// The four wires to the Raspberry Pi are outputs only: {SDA, SCL} of the devices, {SDA, SCL} of the
// microcontroller. The Pi records them, and sigrok reads that. Nothing in here judges anything.
`default_nettype none

module chameleon_debugger #(
    parameter DIV  = 20,  // 1200 MHz / DIV is the clock of the chip
    parameter SDIV = 40   // and of the microcontroller. Its own PLL output and its own clock net
) (
    input  wire       clk200_p,
    input  wire       clk200_n,
    output wire       w0, w1, w2, w3,  // J2 K2 J5 H5, which are GPIO 14, 15, 3 and 4 of the Pi
    output wire [3:0] led
);
  wire clk200, pll_fb, pll_c, pll_s, locked, clk, sclk;
  IBUFDS ibuf (.I(clk200_p), .IB(clk200_n), .O(clk200));
  PLLE2_ADV #(
      .CLKFBOUT_MULT(6), .DIVCLK_DIVIDE(1), .CLKIN1_PERIOD(5.0), .CLKOUT0_DIVIDE(DIV), .CLKOUT1_DIVIDE(SDIV),
      .STARTUP_WAIT("FALSE")
  ) pll (
      .CLKIN1(clk200), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(pll_fb), .CLKFBOUT(pll_fb), .CLKOUT0(pll_c),
      .CLKOUT1(pll_s), .RST(1'b0), .PWRDWN(1'b0), .LOCKED(locked),
      .DADDR(7'd0), .DCLK(1'b0), .DEN(1'b0), .DI(16'd0), .DWE(1'b0));
  BUFG buf_clk (.I(pll_c), .O(clk));
  BUFG buf_sclk (.I(pll_s), .O(sclk));

  // ------------------------------------------------------------------------------------------
  // The link to the host: scans of USER1, 64 bits each, first bit first.
  //
  //   to here     4 op, 4 number, 16 address, 32 data, 8 CRC
  //   back        4 number of the last command taken, 1 it is done, 3 zero, 32 its answer,
  //               1 interrupt, 7 zero, 8 scans refused, 8 CRC
  //
  // A command is taken once, if its CRC is right and the last one is done. So the host can repeat
  // a scan that went wrong, and no wrong word gets in or out unseen. op 0 asks and does nothing.
  wire tck_pin, tck, tdi, capture, shift, update, sel, tdo_scan;
  BSCANE2 #(.JTAG_CHAIN(1)) bscan (
      .TCK(tck_pin), .TDI(tdi), .CAPTURE(capture), .SHIFT(shift), .UPDATE(update), .SEL(sel), .TDO(tdo_scan),
      .RESET(), .RUNTEST(), .DRCK(), .TMS());
  BUFG buf_tck (.I(tck_pin), .O(tck));

  function [7:0] crc(input [7:0] c, input b);
    crc = {c[6:0], 1'b0} ^ {5'd0, {3{b ^ c[7]}}};  // x^8 + x^2 + x + 1
  endfunction

  reg [63:0] sr = 0;
  reg [ 7:0] crc_in = 0, crc_out = 0, refused = 0;
  reg [ 6:0] bits = 0;
  reg [ 3:0] op = 0, number = 0;
  reg [15:0] addr = 0;
  reg [31:0] data = 0;
  reg        ask = 0, ack = 0;        // equal: nothing to do
  reg        ack1 = 0, ack2 = 0, irq1 = 0, irq2 = 0;
  reg [31:0] answer = 0;
  wire       irq;
  assign tdo_scan = bits < 7'd56 ? sr[0] : crc_out[7];
  always @(posedge tck) begin
    ack1 <= ack;
    ack2 <= ack1;
    irq1 <= irq;
    irq2 <= irq1;
    if (sel && capture) begin
      sr      <= {8'd0, refused, irq2, 7'd0, answer, 3'd0, ask == ack2, number};
      crc_in  <= 8'hff;
      crc_out <= 8'hff;
      bits    <= 0;
    end else if (sel && shift) begin
      sr      <= {tdi, sr[63:1]};
      crc_in  <= crc(crc_in, tdi);
      crc_out <= bits < 7'd56 ? crc(crc_out, sr[0]) : {crc_out[6:0], 1'b0};
      if (!bits[6]) bits <= bits + 1'b1;
      else bits <= 7'd127;  // too long
    end else if (sel && update && bits != 0) begin
      bits <= 0;
      if (bits != 7'd64 || crc_in != 0 || (sr[3:0] != 0 && ask != ack2)) refused <= refused + 1'b1;
      else if (sr[3:0] != 0) begin
        {data, addr, number, op} <= sr[55:0];
        ask <= ~ask;
      end
    end
  end

  // ------------------------------------------------------------------------------------------
  // Commands, on the clock of the chip. `answer` stands before `ack` says so.
  //   1 write a word of the chip      3 write a register of this file
  //   2 read a word of the chip       4 read one
  reg  [2:0] seen = 0;
  wire       go = seen[2] != seen[1];
  reg        spi_go = 0, spi_read = 0, spi_wait = 0, local1 = 0, local2 = 0;
  reg [31:0] answer_next = 0;
  reg [31:0] spi_in = 0;
  wire       spi_done;
  reg        hold_chip = 1, hold_soc = 1, hold_device = 1, drive = 0;
  reg [17:0] conf0 = 0, conf1 = 0;           // see `device`
  reg [63:0] turns0 = 0, turns1 = 0;         // two of {register, value, register, value}: written this, it becomes that
  reg        fill0 = 0, fill1 = 0, test_go = 0;
  reg [31:0] value;
  always @(posedge clk) begin
    seen <= {seen[1:0], ask};
    spi_go <= 0;
    fill0 <= 0;
    fill1 <= 0;
    test_go <= 0;
    local1 <= go && (op == 3 || op == 4);
    local2 <= local1;
    if (go) begin
      spi_read <= op == 2;
      spi_go   <= op == 1 || op == 2;
      if (op == 3)
        case (addr[3:0])
          4'h1: {drive, hold_device, hold_soc, hold_chip} <= data[3:0];
          4'h2: conf0 <= data[17:0];
          4'h3: conf1 <= data[17:0];
          4'h4: turns0[31:0] <= data;
          4'h5: turns0[63:32] <= data;
          4'h6: turns1[31:0] <= data;
          4'h7: turns1[63:32] <= data;
          4'h8: fill0 <= 1;                  // {fixed, register, value}
          4'h9: fill1 <= 1;
          4'ha: test_go <= 1;
          default: ;
        endcase
    end
    if (local1) answer_next <= value;
    if (local2) begin
      answer <= answer_next;
      spi_wait <= 1;
    end else if (spi_done) begin
      answer <= spi_in;
      spi_wait <= 1;
    end else if (spi_wait) begin
      spi_wait <= 0;
      ack <= seen[2];
    end
  end

  // One frame of the chip's SPI port, from fpga/acorn/top.v: SCK at a twelfth of the clock.
  reg  [2:0] third = 0;
  reg  [6:0] nbit = 0;
  reg        busy = 0, sck = 0, csn = 1, rest = 0;
  reg [63:0] sout = 0;
  reg [1:0]  phase = 0;  // 0 before, 1 bits, 2 after, 3 pause
  wire       miso;
  assign spi_done = busy && third == 5 && phase == 3 && rest;
  always @(posedge clk) begin
    if (spi_go) begin
      busy  <= 1;
      csn   <= 0;
      phase <= 0;
      third <= 0;
      sck   <= 0;
      rest  <= 0;
      nbit  <= spi_read ? 7'd64 : 7'd56;
      sout  <= spi_read ? {8'h02, addr, 40'd0} : {8'h01, addr, data, 8'd0};
    end else if (busy) begin
      third <= third == 5 ? 3'd0 : third + 1'b1;
      if (third == 5)
        case (phase)
          0: phase <= 1;
          1: begin
            sck <= ~sck;
            if (!sck) spi_in <= {spi_in[30:0], miso};
            else begin
              sout <= sout << 1;
              nbit <= nbit - 1'b1;
              if (nbit == 1) phase <= 2;
            end
          end
          2: begin
            csn   <= 1;
            phase <= 3;
          end
          3: begin
            rest <= 1;
            if (rest) busy <= 0;
          end
        endcase
    end
  end

  // ------------------------------------------------------------------------------------------
  // The chip, the microcontroller and the devices, as in w2c_top.v
  wire [7:0] uo, uio_out, uio_oe;
  wire       tdo;
  wire [1:0] pull;
  wire       sda0, sda1;
  wire [3:0] lines = ~{(uio_oe[3] & ~uio_out[3]) | sda0 | sda1,
                       (uio_oe[2] & ~uio_out[2]),
                       (uio_oe[1] & ~uio_out[1]) | pull[1],
                       (uio_oe[0] & ~uio_out[0]) | pull[0]};
  (* keep *) reg rst_n = 0;
  always @(posedge clk) rst_n <= !hold_chip;
  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in({csn, sck, sout[63], 1'b0, tdo, 3'b000}), .uo_out(uo),
      .uio_in({4'b0000, lines}), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));
  assign miso = uo[7];
  assign irq  = uo[6];

  // The JTAG wires leave the chip through flip-flops, so that TCK has no spikes. It is a clock in the
  // debug module: 3.75 MHz, and TMS and TDI move 8 clocks away from its rising edge. The debug module
  // has its own crossing to the clock of the processor (hazard3_apb_async_bridge).
  reg  j_tck = 0, j_tms = 0, j_tdi = 0;
  wire jtck;
  always @(posedge clk) {j_tdi, j_tms, j_tck} <= uo[2:0];
  BUFG buf_jtck (.I(j_tck), .O(jtck));

  // Its reset is released on its own clock. Its RAM fills itself meanwhile (ram.v): 16,384 of these clocks.
  // `pull` and `lines` cross one bit at a time, each into two flip-flops: those of the chip's inputs, and
  // sync0 and sync1 of hazard3_soc.v. It starts high, so that the flip-flops on TCK, which has no edges yet,
  // see it fall.
  reg s0 = 0;
  (* keep *) reg srst_n = 1;
  always @(posedge sclk) {srst_n, s0} <= {s0, !hold_soc};
  hazard3_soc soc (
      .clk(sclk), .rst_n(srst_n), .tck(jtck), .tms(j_tms), .tdi(j_tdi), .tdo(tdo), .pull(pull), .level(lines[1:0]));

  reg [1:0] bus = 3;
  reg       drst = 1;
  always @(posedge clk) begin
    bus  <= lines[3:2];
    drst <= hold_device;
  end
  device device0 (.clk(clk), .rst(drst), .scl(bus[0]), .sda(bus[1]), .pull(sda0), .conf(conf0), .turns(turns0),
                  .fill(fill0), .fill_at(data[16:8]), .fill_to(data[7:0]));
  device device1 (.clk(clk), .rst(drst), .scl(bus[0]), .sda(bus[1]), .pull(sda1), .conf(conf1), .turns(turns1),
                  .fill(fill1), .fill_at(data[16:8]), .fill_to(data[7:0]));

  // ------------------------------------------------------------------------------------------
  // The wires for the witness, two flip-flops behind the bus. A test pattern can take their place: the
  // steps of a counter, 2 us each, so that the recorder on the Pi can be checked before it is believed.
  reg  [3:0] wa = 15, wb = 15, wc = 15;
  reg [15:0] steps = 0, step = 0;
  reg  [6:0] slow = 0;
  reg        test = 0;
  always @(posedge clk) begin
    if (test_go) begin
      steps <= data[15:0];
      test  <= data[15:0] != 0;
      step  <= 0;
      slow  <= 0;
    end else if (test && step != steps) begin
      slow <= slow == 7'd119 ? 7'd0 : slow + 1'b1;
      if (slow == 7'd119) step <= step + 1'b1;
    end
    wa <= test ? ~step[3:0] : lines;
    wb <= wa;
    wc <= wb;
  end
  OBUFT o0 (.O(w0), .I(wb[0]), .T(!drive));
  OBUFT o1 (.O(w1), .I(wb[1]), .T(!drive));
  OBUFT o2 (.O(w2), .I(wb[2]), .T(!drive));
  OBUFT o3 (.O(w3), .I(wb[3]), .T(!drive));

  // Edges of the wires. If the Pi has another number for a clock line, its recording is broken. Nothing
  // else here looks at the bus.
  reg [31:0] edges0 = 0, edges1 = 0, edges2 = 0, edges3 = 0, ticks = 0, tcks = 0;
  reg [ 3:0] moved = 0;
  reg        clash = 0, tck_was = 0, tck_rise = 0;
  always @(posedge clk) begin
    ticks <= ticks + 1'b1;
    moved <= wb ^ wc;
    tck_was <= j_tck;
    tck_rise <= j_tck && !tck_was;
    if (hold_chip || test_go) begin
      edges0 <= 0;
      edges1 <= 0;
      edges2 <= 0;
      edges3 <= 0;
      tcks   <= 0;
      clash  <= 0;
    end else begin
      edges0 <= edges0 + moved[0];
      edges1 <= edges1 + moved[1];
      edges2 <= edges2 + moved[2];
      edges3 <= edges3 + moved[3];
      tcks   <= tcks + tck_rise;
      if (|(uio_oe[3:0] & uio_out[3:0])) clash <= 1;
    end
  end

  always @*
    case (addr[3:0])
      4'h0: value = 32'h43484433;  // "CHD3"
      4'h1: value = {DIV[7:0], SDIV[7:0], 8'd0, clash, test && step != steps, irq, locked, drive, hold_device, hold_soc, hold_chip};
      4'h2: value = ticks;
      4'h3: value = tcks;
      4'h4: value = edges0;
      4'h5: value = edges1;
      4'h6: value = edges2;
      4'h7: value = edges3;
      4'h8: value = {4'd0, lines, uio_oe, uio_out, uo};
      default: value = 32'hffffffff;
    endcase

  assign led = ~{irq, clash, !hold_soc, ticks[24]};
endmodule

// A device of demos/real-bugs/devices.h, or the EEPROM of demos/breakpoints/devices.h: 256 registers and a
// pointer that counts up. It sees the two lines and nothing else, and pulls SDA low. It does what
// Device::clock and Table do there. What the registers hold comes from the host.
module device (
    input  wire        clk, rst,
    input  wire        scl, sda,
    output reg         pull,
    input  wire [17:0] conf,   // {which of the two turns are used, 7 spare bits, page: a write stays in its
                               // 8 bytes, there, address}
    input  wire [63:0] turns,  // two of {register, value, register, value}
    input  wire        fill,
    input  wire [ 8:0] fill_at,  // {1: whether the register is fixed, 0: its value; register}
    input  wire [ 7:0] fill_to
);
  wire [6:0] address = conf[6:0];
  wire       there = conf[7], page = conf[8];
  wire [1:0] used = conf[17:16];

  // One block memory of 4096 x 8, the shape that nextpnr-xilinx 0.8.2 gets right (fpga/acorn/top.v)
  (* ram_style = "block" *) reg [7:0] mem[0:4095];
  reg  [7:0] q;
  reg  [8:0] look = 0, at = 0;
  reg  [7:0] to = 0;
  reg        we = 0;
  always @(posedge clk) begin
    if (we) mem[{3'd0, at}] <= to;
    q <= mem[{3'd0, look}];
  end

  localparam IDLE = 0, ADDRESS = 1, WRITE = 2, READ = 3;
  reg [1:0] state = IDLE;
  reg       was_scl = 1, was_sda = 1, nack = 0, fresh = 0, first = 0;
  reg [3:0] count = 0;
  reg [7:0] shift = 0, out = 0, ptr = 0;
  reg [2:0] job = 0;  // of a byte written: 1 to 5. Of a byte to be read: 6, 7
  reg [1:0] late = 0;
  wire      fall = was_scl && !scl;
  wire [7:0] after = ptr + 1'b1;
  always @(posedge clk) begin
    was_scl <= scl;
    was_sda <= sda;
    we <= 0;
    if (fill) {we, at, to} <= {1'b1, fill_at, fill_to};
    // A byte from the controller goes in unless the register is fixed. Then the two answers.
    case (job)
      1: job <= 2;          // `look` goes to the memory
      2: job <= 3;          // `q` comes
      3: begin
        if (!q[0]) {we, at, to} <= {1'b1, 1'b0, ptr, shift};
        job <= 4;
      end
      4: begin
        if (used[0] && turns[31:16] == {ptr, shift}) {we, at, to} <= {1'b1, 1'b0, turns[15:0]};
        job <= 5;
      end
      5: begin
        if (used[1] && turns[63:48] == {ptr, shift}) {we, at, to} <= {1'b1, 1'b0, turns[47:32]};
        ptr <= page ? {ptr[7:3], after[2:0]} : after;
        job <= 0;
      end
      6: if (late == 2) begin
        out  <= q;
        pull <= !q[7];
        ptr  <= after;
        job  <= 0;
      end else late <= late + 1'b1;
      default: job <= 0;
    endcase
    if (was_scl && scl && was_sda != sda) begin  // START or STOP
      pull  <= 0;
      state <= sda ? IDLE : ADDRESS;
      count <= 0;
      shift <= 0;
    end else if (state != IDLE) begin
      if (!was_scl && scl) begin
        if (count < 8) shift <= {shift[6:0], sda};
        else nack <= sda;
        count <= count + 1'b1;
      end else if (fall && count == 8) begin
        if (state == ADDRESS) begin
          if (!there || shift[7:1] != address) state <= IDLE;
          else begin
            state <= shift[0] ? READ : WRITE;
            first <= 1;
            fresh <= 1;
            pull  <= 1;
          end
        end else if (state == WRITE) begin
          first <= 0;
          pull  <= 1;
          if (first) ptr <= shift;
          else begin
            look <= {1'b1, ptr};
            job  <= 1;
          end
        end else pull <= 0;  // the controller's ACK
      end else if (fall && count == 9) begin
        count <= 0;
        if (state != READ) begin
          shift <= 0;
          pull  <= 0;
        end else if (!fresh && nack) begin
          state <= IDLE;
          pull  <= 0;
        end else begin  // SDA stays as it is for the few clocks that the memory needs
          fresh <= 0;
          look  <= {1'b0, ptr};
          late  <= 0;
          job   <= 6;
        end
      end else if (fall && state == READ && count != 0) pull <= !out[3'd7-count[2:0]];
    end
    if (rst) begin
      state <= IDLE;
      pull  <= 0;
      job   <= 0;
      ptr   <= 0;
      count <= 0;
    end
  end
endmodule

`default_nettype wire
