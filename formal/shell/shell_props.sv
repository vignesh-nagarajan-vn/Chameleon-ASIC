// The chip around the engine core is the chip the specification describes,
// at every pin and in every command to the core, for all time. Written from
// host-interface.md, with the core's port timing from architecture.md 3.1.
//
// The design is chip_shell: the generated chip with the engine core taken
// out and its connections turned into ports (scripts/formal_shell.py). The
// proof chooses every core output, every pin and the reset freely, in
// every clock. No assumption is made about the host.
//
// The reference is built from three parts:
//   - chameleon_host_spi, proved from the spec on its own (formal/host_spi);
//   - chameleon_crossbar, proved from the spec on its own (formal/crossbar);
//   - the register map of host-interface.md section 3, written here.
// So this proof covers what those two leave open: address decoding, that a
// write reaches its register and no other, the global registers, the FIFO
// and program memory rules, and the wiring of the pins.
//
// Tasks (shell.sby), one define each:
//   COMMANDS  every command to the core, with its engine, address and data:
//             configuration, CONTROL pulses, TX_FIFO, flags, lanes.
//   MEMORY    program memory requests: held until granted, at most 4 clocks.
//   PINS      uo_out[5:0], uio_out, uio_oe and the inputs of engines and lanes.
//   HOST      HOST_MISO, so every bit of every read of every address, and
//             HOST_IRQ through IRQ_MASK.
//   POPS      an RX FIFO word is popped once, when the host samples its
//             first bit, and only if there was one (B-01).
//
// There are no assumptions about inputs and the checks are equalities that
// hold in every clock, so no check can pass because it is never reached.
// scripts/mutate_chip.py prove runs the same checks on broken shells.
//
// Assumptions about the spec (docs/ai-log.md):
//   S1 A command reaches the core in the clock the host SPI reports the
//      word. The spec gives no latency (V-47).
//   S2 A read takes its value one clock before the answer. Engine registers
//      are read in the engine's own slot (architecture.md 3.1, "The host
//      interface reads engine state here"), from the clock after the
//      request on.
//   S3 Lane offsets 7 and 13 to 15 are reserved. The shell passes such a
//      write on, and the lane must ignore it, so it is not checked here.

module shell_props (
    input clk,
    input f_rst_n,
    input [7:0] ui_in, uio_in,
    // the engine core, free
    input [7:0] po0, po1, po2, po3, oe0, oe1, oe2, oe3,
    input [1:0] lane_p, lane_n, lane_oe,
    input [31:0] slot_cfg, slot_dbg, slot_rx, pm_rdata, cycles,
    input [1:0] trace_engine,
    input [7:0] flags,
    input [3:0] irq, rx_overflow, tx_full, rx_empty,
    input [1:0] txl0, txl1, txl2, txl3, rxl0, rxl1, rxl2, rxl3,
    input pm_ack
);
  // The start state is the reset state, and the reset is free from then on.
  // It holds after 3 clocks of reset from any power-up state, because every
  // register but the 2 flops of the reset synchronizer has an asynchronous
  // reset. shell.sby checks that on both sides (select -assert-count).
  wire rst_n = f_rst_n;
  reg r1, r2;
  always @(posedge clk) begin r1 <= rst_n; r2 <= r1; end
  wire clear = !r2;

  // ------------------------------------------------------------ the chip
  wire [7:0] uo_out, uio_out, uio_oe;
  wire cfg_we, pm_we, pm_re, lcfg_we;
  wire [1:0] cfg_engine, cfg_addr, dbg_engine, lane_rx_p, lane_rx_n;
  wire [31:0] cfg_data, tx_data, pm_data, lcfg_data;
  wire [3:0] start, stop, resume, sticky_clear, fifo_clear, tx_push, rx_pop, lcfg_addr;
  wire lcfg_lane;
  wire [9:0] pm_addr;
  wire [7:0] flag_set, flag_clr, in0, in1, in2, in3;
  wire [2:0] dbg_reg;

  chip_shell dut (
      .clk(clk), .rst_n(rst_n), .ena(1'b1), .ui_in(ui_in), .uio_in(uio_in),
      .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe),
      .c_cfg_we(cfg_we), .c_cfg_engine(cfg_engine), .c_cfg_addr(cfg_addr),
      .c_cfg_data(cfg_data), .c_start(start), .c_stop(stop), .c_resume(resume),
      .c_sticky_clear(sticky_clear), .c_fifo_clear(fifo_clear),
      .c_tx_push(tx_push), .c_tx_data(tx_data), .c_rx_pop(rx_pop),
      .c_pm_we(pm_we), .c_pm_re(pm_re), .c_pm_addr(pm_addr), .c_pm_data(pm_data),
      .c_host_flag_set(flag_set), .c_host_flag_clr(flag_clr),
      .c_pins_in0(in0), .c_pins_in1(in1), .c_pins_in2(in2), .c_pins_in3(in3),
      .c_dbg_engine(dbg_engine), .c_dbg_reg(dbg_reg),
      .c_lcfg_we(lcfg_we), .c_lcfg_lane(lcfg_lane), .c_lcfg_addr(lcfg_addr),
      .c_lcfg_data(lcfg_data), .c_lane_rx_p(lane_rx_p), .c_lane_rx_n(lane_rx_n),
      .c_lane_tx_oe(lane_oe), .c_lane_tx_n(lane_n), .c_lane_tx_p(lane_p),
      .c_slot_rx(slot_rx), .c_slot_dbg(slot_dbg), .c_slot_cfg(slot_cfg),
      .c_trace_engine(trace_engine), .c_pm_rdata(pm_rdata), .c_pm_ack(pm_ack),
      .c_cycles(cycles), .c_flags(flags),
      .c_rx_level3(rxl3), .c_rx_level2(rxl2), .c_rx_level1(rxl1), .c_rx_level0(rxl0),
      .c_tx_level3(txl3), .c_tx_level2(txl2), .c_tx_level1(txl1), .c_tx_level0(txl0),
      .c_rx_empty(rx_empty), .c_tx_full(tx_full), .c_rx_overflow(rx_overflow),
      .c_irq(irq),
      .c_pins_oe3(oe3), .c_pins_oe2(oe2), .c_pins_oe1(oe1), .c_pins_oe0(oe0),
      .c_pins_out3(po3), .c_pins_out2(po2), .c_pins_out1(po1), .c_pins_out0(po0));

  // --------------------------------------- reference: the host SPI (1, 2)
  wire wr, rd, miso, active, consume;
  wire [15:0] addr;
  wire [31:0] wdata;
  reg rvalid;
  reg [31:0] rdata;
  chameleon_host_spi spi (
      .clock(clk), .clear(clear), .cs_n(ui_in[7]), .sck(ui_in[6]), .mosi(ui_in[5]),
      .rvalid(rvalid), .rdata(rdata), .wr(wr), .rd(rd), .addr(addr),
      .wdata(wdata), .miso(miso), .active(active), .consume(consume));

  // ----------------------------------- reference: the memory map (section 3)
  wire in_mem = addr <= 16'h03FF;
  wire in_eng = addr >= 16'h1000 && addr <= 16'h10FF;
  wire in_xbar = addr >= 16'h1100 && addr <= 16'h111F;   // the used part
  wire in_lane = addr >= 16'h1200 && addr <= 16'h12FF;
  wire [1:0] e = addr[7:6];
  wire [5:0] off = addr[5:0];
  wire [3:0] one_e = 4'b0001 << e;
  wire control = wr && in_eng && off == 6'h08;
  wire push = wr && in_eng && off == 6'h20;

  // 3.3 global registers
  reg [3:0] irq_mask;
  reg pm_busy, tx_drop, irq_pin;
  wire drop_write;
  always @(posedge clk or posedge clear)
    if (clear) begin
      irq_mask <= 0; pm_busy <= 0; tx_drop <= 0; irq_pin <= 0;
    end else begin
      if (wr && addr == 16'h1404) irq_mask <= wdata[3:0];
      if (wr && addr == 16'h1407) begin
        pm_busy <= 0; tx_drop <= 0;
      end else begin
        if (drop_write) pm_busy <= 1;
        if (push && tx_full[e]) tx_drop <= 1;
      end
      irq_pin <= (irq & irq_mask) != 0;
    end

  // 3.1 program memory: a request is held until it is granted, and dropped
  // if that takes more than 4 clocks.
  reg m_req, m_write, m_done;
  reg [9:0] m_addr;
  reg [31:0] m_data;
  reg [2:0] m_age;
  wire m_late = m_req && !pm_ack && m_age == 3;
  assign drop_write = m_late && m_write && !((wr || rd) && in_mem);
  always @(posedge clk or posedge clear)
    if (clear) begin
      m_req <= 0; m_write <= 0; m_done <= 0; m_addr <= 0; m_data <= 0; m_age <= 0;
    end else begin
      m_done <= 0;
      if ((wr || rd) && in_mem) begin
        m_req <= 1; m_write <= wr; m_addr <= addr[9:0]; m_data <= wdata; m_age <= 0;
      end else if (m_req) begin
        m_age <= m_age + 1'b1;
        if (pm_ack) begin m_req <= 0; m_done <= !m_write; end
        else if (m_late) m_req <= 0;
      end
    end

  // Reads. Engine registers wait for the engine's slot (S2).
  wire [31:0] xbar_rdata;
  reg e_wait;
  wire e_go = e_wait && trace_engine == e;
  wire [1:0] tx_level = e == 0 ? txl0 : e == 1 ? txl1 : e == 2 ? txl2 : txl3;
  wire [1:0] rx_level = e == 0 ? rxl0 : e == 1 ? rxl1 : e == 2 ? rxl2 : rxl3;
  reg [31:0] value;
  always @(*) begin
    value = 0;
    if (in_eng) begin
      if (off <= 6'h03) value = slot_cfg;
      if (off >= 6'h10 && off <= 6'h17) value = slot_dbg;
      if (off == 6'h21 && !rx_empty[e]) value = slot_rx;
      if (off == 6'h22) value = {rx_empty[e], tx_full[e], rx_level, tx_level};
    end
    if (in_xbar) value = xbar_rdata;
    case (addr)
      16'h1400: value = 32'h4348_0002;
      16'h1401: value = flags;
      16'h1404: value = irq_mask;
      16'h1405: value = {rx_overflow, 4'b0000, irq};
      16'h1406: value = cycles;
      // Offsets 8 to 15 should read 0. The frozen chip answers HOST_STATUS
      // there (bug B-03, found by this proof, kept: host-interface.md 3.3).
      16'h1407, 16'h1408, 16'h1409, 16'h140A, 16'h140B, 16'h140C, 16'h140D, 16'h140E,
      16'h140F: value = {tx_drop, pm_busy};
      default: ;
    endcase
  end
  wire m_lost = m_late && !m_write && !((wr || rd) && in_mem);
  always @(posedge clk or posedge clear)
    if (clear) begin
      e_wait <= 0; rvalid <= 0; rdata <= 0;
    end else begin
      e_wait <= (rd && in_eng) || (e_wait && !e_go);
      rvalid <= (rd && !in_mem && !in_eng) || e_go || m_done || m_lost;
      if ((rd && !in_mem && !in_eng) || e_go) rdata <= value;
      else if (m_done) rdata <= pm_rdata;
      else if (m_lost) rdata <= 0;
    end

  // 3.2 RX_FIFO: the word goes when the host samples its first bit (B-01).
  reg have;
  reg [1:0] have_e;
  wire peek = e_go && off == 6'h21 && !rx_empty[e];
  always @(posedge clk or posedge clear)
    if (clear) begin
      have <= 0; have_e <= 0;
    end else begin
      if (!active) have <= 0;
      else if (peek) have <= 1;
      else if (consume) have <= 0;
      if (peek) have_e <= e;
    end
  wire [3:0] pop = (consume && have) ? 4'b0001 << have_e : 4'b0000;

  // ------------------------------------- reference: the crossbar (3.4)
  wire [5:0] x_uo;
  wire [7:0] x_out, x_oe, x_in0, x_in1, x_in2, x_in3;
  wire [3:0] x_rx;
  chameleon_crossbar xbar (
      .clock(clk), .clear(clear), .we(wr && in_xbar), .addr(addr[4:0]),
      .wdata(wdata), .rdata(xbar_rdata), .pads({uio_in, ui_in[4:0]}),
      .lane_value({lane_n[1], lane_p[1], lane_n[0], lane_p[0]}),
      .lane_oe({{2{lane_oe[1]}}, {2{lane_oe[0]}}}),
      .pins_out0(po0), .pins_out1(po1), .pins_out2(po2), .pins_out3(po3),
      .pins_oe0(oe0), .pins_oe1(oe1), .pins_oe2(oe2), .pins_oe3(oe3),
      .uo(x_uo), .uio_out(x_out), .uio_oe(x_oe),
      .pins_in0(x_in0), .pins_in1(x_in1), .pins_in2(x_in2), .pins_in3(x_in3),
      .lane_rx(x_rx));

  // ------------------------------------------------------------- the checks
`ifdef COMMANDS
  wire cfg_w = wr && in_eng && off <= 6'h03;
  wire lane_w = wr && in_lane && addr[6:0] <= 7'h0C && addr[6:0] != 7'h07;
  wire lane_reserved = wr && in_lane && (addr[6:0] == 7'h07 ||
                                         (addr[6:0] >= 7'h0D && addr[6:0] <= 7'h0F));
  always @(*) begin
    assert (cfg_we == cfg_w);
    if (cfg_w) assert (cfg_engine == e && cfg_addr == off[1:0] && cfg_data == wdata);
    assert (start        == (control && wdata[0] ? one_e : 4'b0));
    assert (stop         == (control && wdata[1] ? one_e : 4'b0));
    assert (resume       == (control && wdata[2] ? one_e : 4'b0));
    assert (fifo_clear   == (control && wdata[3] ? one_e : 4'b0));
    assert (sticky_clear == (control && wdata[4] ? one_e : 4'b0));
    assert (tx_push == (push ? one_e : 4'b0));
    if (push) assert (tx_data == wdata);
    assert (flag_set == (wr && addr == 16'h1402 ? wdata[7:0] : 8'b0));
    assert (flag_clr == (wr && addr == 16'h1403 ? wdata[7:0] : 8'b0));
    if (!lane_reserved) assert (lcfg_we == lane_w);
    if (lane_w) assert (lcfg_lane == addr[7] && lcfg_addr == addr[3:0] && lcfg_data == wdata);
    // An engine register read asks for the right register until it is read.
    if (e_wait) assert (cfg_engine == e && cfg_addr == off[1:0]
                        && dbg_engine == e && dbg_reg == off[2:0]);
  end
`endif

`ifdef MEMORY
  always @(*) begin
    assert (pm_we == (m_req && m_write));
    assert (pm_re == (m_req && !m_write));
    if (m_req) assert (pm_addr == m_addr);
    if (m_req && m_write) assert (pm_data == m_data);
  end
`endif

`ifdef POPS
  always @(*) assert (rx_pop == pop);
`endif

`ifdef PINS
  always @(*) begin
    assert (uo_out[5:0] == x_uo);
    assert (uio_out == x_out && uio_oe == x_oe);
    assert (in0 == x_in0 && in1 == x_in1 && in2 == x_in2 && in3 == x_in3);
    assert (lane_rx_p == {x_rx[2], x_rx[0]} && lane_rx_n == {x_rx[3], x_rx[1]});
  end
`endif

`ifdef HOST
  always @(*) assert (uo_out[7:6] == {miso, irq_pin});
`endif
endmodule
