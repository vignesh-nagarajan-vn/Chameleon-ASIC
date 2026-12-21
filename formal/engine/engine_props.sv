// Formal properties of the engine block (PLAN section 7.2), from the spec
// only: architecture.md 3.1 and isa.md sections 2, 4.6 and 8. The design is
// the generated chameleon_engine_block; only its ports are known (ai-log,
// notes on independence).
//
// Every input is free in every clock, including the program memory's read
// data, so each property holds for any program, any host traffic and any
// lane status. The checks, picked by a define from engine.sby:
//
//   SLOT    the time-slice contract: only engine c mod 4 ticks in clock c;
//           issue and retire only on a tick; an engine's run state and
//           pins change only at the end of its own slot clock (arch 3.1).
//   FLAGS   the event flags: they change only on an engine tick or a host
//           write; a host set wins and shows from the next clock; a host
//           clear shows from the next clock unless an engine sets the flag
//           (R12, R19).
//   LANECMD lane commands come only from a ticking engine.
//   FIFO    FIFO status: full means level 2, empty means level 0 (D-20).
//   CYCLES  the cycle counter reads c in clock c (R8).
//   MEM_*   ISA v1.4 LD and ST (isa.md 4.7, architecture.md 2 and 3.1).
//           COVER: an absolute ST, an ST cycles, an indexed LD, and a host
//           write after an LD or ST completed are all reachable, and so
//           is an ST written over a stalled instruction (V-44).
//           The SRAM read data is free but acts like the macro: it changes
//           only in the clock after a read. FETCH: an issue in clock s
//           fetched its word at address PC in clock s - 2. ACCESS: an LD
//           or ST issued in s accesses memory in s + 2 (ST writes there,
//           with the address of an absolute operand and, for ST cycles,
//           the value s); any other write is the host's word. TICKS:
//           an LD or ST does not retire at its issue tick, and its next
//           tick is a completion, not an issue, unless a start comes
//           first. HOST: pm_ack only when the engine whose slot is two
//           clocks later will not execute, and a host write takes the
//           port in its ack clock.

module engine_props (
    input clock,
    input [3:0] start, stop, resume,
    input [1:0] cfg_engine, cfg_addr,
    input cfg_we,
    input [31:0] cfg_data, tx_data,
    input [3:0] tx_push, rx_pop, fifo_clear, sticky_clear,
    input [31:0] pm_data,
    input [9:0] pm_addr,
    input pm_we, pm_re,
    input [7:0] host_flag_set, host_flag_clr,
    input [1:0] dbg_engine,
    input [2:0] dbg_reg,
    input [7:0] pins_in0, pins_in1, pins_in2, pins_in3,
    input [7:0] lane0_status, lane1_status,
    input [5:0] lane0_tx_room, lane1_tx_room, lane0_rx_count, lane1_rx_count,
    input [31:0] lane0_rx_data, lane1_rx_data, lane0_crc, lane1_crc,
    input lane0_crc_emit_ready, lane1_crc_emit_ready,
    input [31:0] pmem_dout
);
  reg clear;
  wire [7:0] pins_out0, pins_out1, pins_out2, pins_out3;
  wire [7:0] pins_oe0, pins_oe1, pins_oe2, pins_oe3;
  wire [2:0] state0, state1, state2, state3;
  wire [3:0] irq, rx_overflow, tx_full, rx_empty;
  wire [7:0] irq_code0, irq_code1, irq_code2, irq_code3;
  wire [31:0] rx_data0, rx_data1, rx_data2, rx_data3;
  wire [7:0] flags;
  wire pm_ack;
  wire [31:0] pm_rdata, cycles, cfg_rdata;
  wire [1:0] tx_level0, tx_level1, tx_level2, tx_level3;
  wire [1:0] rx_level0, rx_level1, rx_level2, rx_level3;
  wire [31:0] dbg_data;
  wire trace_tick, trace_issue, trace_retire;
  wire [1:0] trace_engine;
  wire [9:0] trace_pc;
  wire [31:0] slot_cfg, slot_dbg, slot_rx;
  wire lc_lane, lc_tx_push, lc_rx_take, lc_mode_we, lc_crc_emit;
  wire lc_line_we, lc_rx_arm;
  wire [5:0] lc_tx_n, lc_rx_n;
  wire [31:0] lc_tx_data;
  wire [14:0] lc_mode;
  wire [2:0] lc_crc_reset;
  wire [1:0] lc_line;
  wire pmem_men, pmem_wen, pmem_ren;
  wire [9:0] pmem_addr;
  wire [31:0] pmem_din;

  chameleon_engine_block dut (.*);

  // Reset in the first clock (flops do not power up at 0); clock 0 is the
  // first clock with clear low (V-22).
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) clear = init;
  reg [31:0] c = 0;
  always @(posedge clock) c <= init ? 32'd0 : c + 1'b1;

  wire [1:0] slot = c[1:0];

`ifdef SLOT
  reg [2:0] st_q [0:3];
  reg [7:0] out_q [0:3], oe_q [0:3];
  reg [1:0] slot_q;
  reg tick_q, init_q = 1'b1;
  always @(posedge clock) begin
    init_q <= init;
    slot_q <= slot;
    tick_q <= trace_tick;
    st_q[0] <= state0; st_q[1] <= state1; st_q[2] <= state2;
    st_q[3] <= state3;
    out_q[0] <= pins_out0; out_q[1] <= pins_out1; out_q[2] <= pins_out2;
    out_q[3] <= pins_out3;
    oe_q[0] <= pins_oe0; oe_q[1] <= pins_oe1; oe_q[2] <= pins_oe2;
    oe_q[3] <= pins_oe3;
  end
  wire [2:0] st_now [0:3];
  assign st_now[0] = state0; assign st_now[1] = state1;
  assign st_now[2] = state2; assign st_now[3] = state3;
  wire [7:0] out_now [0:3], oe_now [0:3];
  assign out_now[0] = pins_out0; assign out_now[1] = pins_out1;
  assign out_now[2] = pins_out2; assign out_now[3] = pins_out3;
  assign oe_now[0] = pins_oe0; assign oe_now[1] = pins_oe1;
  assign oe_now[2] = pins_oe2; assign oe_now[3] = pins_oe3;

  integer e;
  always @(*) begin
    if (!init) begin
      // Only engine c mod 4 executes in clock c (arch 3.1, slot clock).
      if (trace_tick) assert (trace_engine == slot);
      // An issue or a retire is part of a tick.
      if (trace_issue || trace_retire) assert (trace_tick);
      // Run states are 0 to 4 (arch 3.1).
      assert (state0 <= 3'd4 && state1 <= 3'd4 && state2 <= 3'd4
              && state3 <= 3'd4);
    end
    if (!init && !init_q) begin
      for (e = 0; e < 4; e = e + 1) begin
        // Run state and pins change only at the end of the engine's own
        // slot clock: commands act there (arch 3.1), instructions execute
        // there, and start keeps the pins (R17).
        if (st_now[e] != st_q[e]) assert (slot_q == e);
        if (out_now[e] != out_q[e] || oe_now[e] != oe_q[e])
          assert (slot_q == e);
      end
    end
  end
`endif

`ifdef FLAGS
  reg [7:0] flags_q, set_q, clr_q;
  reg tick_q, init_q = 1'b1;
  always @(posedge clock) begin
    init_q <= init;
    flags_q <= flags;
    set_q <= host_flag_set;
    clr_q <= host_flag_clr;
    tick_q <= trace_tick;
  end
  always @(*) begin
    if (!init && !init_q) begin
      // Flags change only by an engine (EVT, wait consume) or the host.
      if (flags != flags_q) assert (tick_q || set_q != 0 || clr_q != 0);
      // R12, R19: a host set wins and is visible from the next clock.
      assert ((flags & set_q) == set_q);
      // A host clear is visible from the next clock, unless an engine
      // executing in that clock set the flag (set wins).
      if (!tick_q) assert ((flags & clr_q & ~set_q) == 8'd0);
    end
  end
`endif

`ifdef LANECMD
  always @(*) begin
    if (!init) begin
      if (lc_tx_push || lc_rx_take || lc_mode_we || lc_crc_emit
          || lc_line_we || lc_rx_arm || lc_crc_reset != 2'd0)
        assert (trace_tick);
    end
  end
`endif

`ifdef FIFO
  always @(*) begin
    if (!init) begin
      assert (tx_full[0] == (tx_level0 == 2'd2));
      assert (tx_full[1] == (tx_level1 == 2'd2));
      assert (tx_full[2] == (tx_level2 == 2'd2));
      assert (tx_full[3] == (tx_level3 == 2'd2));
      assert (rx_empty[0] == (rx_level0 == 2'd0));
      assert (rx_empty[1] == (rx_level1 == 2'd0));
      assert (rx_empty[2] == (rx_level2 == 2'd0));
      assert (rx_empty[3] == (rx_level3 == 2'd0));
      assert (tx_level0 <= 2'd2 && tx_level1 <= 2'd2 && tx_level2 <= 2'd2
              && tx_level3 <= 2'd2);
      assert (rx_level0 <= 2'd2 && rx_level1 <= 2'd2 && rx_level2 <= 2'd2
              && rx_level3 <= 2'd2);
    end
  end
`endif

`ifdef CYCLES
  always @(*) if (!init) assert (cycles == c);
`endif
`ifdef MEM
  // The macro's registered read: data changes only after a read clock.
  reg [31:0] dout_q = 0;
  reg rd_q = 1'b0, init_q = 1'b1;
  always @(posedge clock) begin
    dout_q <= pmem_dout;
    rd_q <= pmem_men && pmem_ren && !init;
    init_q <= init;
  end
  always @(*) if (!init && !init_q && !rd_q) assume (pmem_dout == dout_q);

  // The word of an issue in clock s is the read data of clock s - 1.
  wire [4:0] op = dout_q[31:27];
  wire is_ld = op == 5'd13, is_st = op == 5'd14;
  wire [2:0] mreg = dout_q[17:15];
  wire [1:0] mbase = dout_q[14:13];
  wire [9:0] moff = dout_q[9:0];
  wire mem_ok = (is_ld || is_st) && mbase != 2'd3
                && (is_ld ? mreg <= 3'd5 : mreg <= 3'd6);
  wire mem_issue = !init && trace_issue && mem_ok;
  // V-44: a stalled instruction is re-fetched, so an ST written over it
  // runs at a tick with no issue and no retire.
  wire st_cont = !init && trace_tick && !trace_issue && !trace_retire
                 && mem_ok && is_st;

  // Two-clock histories.
  reg [1:0] iss_h = 0, ld_h = 0, st_h = 0, abs_h = 0, cyc_h = 0;
  reg [9:0] off_h0 = 0, off_h1 = 0;
  reg [31:0] c_h0 = 0, c_h1 = 0;
  reg [9:0] pc_h0 = 0, pc_h1 = 0;
  reg [1:0] tick_h = 0, stc_h = 0;
  always @(posedge clock) begin
    iss_h <= {iss_h[0], !init && trace_issue};
    tick_h <= {tick_h[0], !init && trace_tick};
    ld_h <= {ld_h[0], mem_issue && is_ld};
    st_h <= {st_h[0], mem_issue && is_st};
    stc_h <= {stc_h[0], st_cont};
    abs_h <= {abs_h[0], mbase == 2'd0};
    cyc_h <= {cyc_h[0], mreg == 3'd6};
    off_h1 <= off_h0; off_h0 <= moff;
    c_h1 <= c_h0; c_h0 <= c;
  end
  // Fetch addresses two clocks back.
  reg [9:0] fa_q1 = 0, fa_q2 = 0;
  reg fr_q1 = 0, fr_q2 = 0;
  always @(posedge clock) begin
    fa_q2 <= fa_q1; fa_q1 <= pmem_addr;
    fr_q2 <= fr_q1; fr_q1 <= !init && pmem_men && pmem_ren && !pmem_wen;
  end

`ifdef MEM_FETCH
  always @(*) begin
    if (!init && c >= 2 && trace_issue) begin
      assert (fr_q2);
      assert (fa_q2 == trace_pc);
    end
  end
`endif

`ifdef MEM_ACCESS
  always @(*) begin
    if (!init && c >= 2) begin
      if (st_h[1]) begin
        assert (pmem_men && pmem_wen);
        if (abs_h[1]) assert (pmem_addr == off_h1);
        if (cyc_h[1]) assert (pmem_din == c_h1);
      end
      if (ld_h[1]) begin
        assert (pmem_men && pmem_ren && !pmem_wen);
        if (abs_h[1]) assert (pmem_addr == off_h1);
      end
      // Any other write is the host's word at the host's address. The
      // RTL may write it in a clock before pm_ack (V-43); the host holds
      // the same word until the ack, so that is harmless.
      // A tick with no issue that evaluates a re-fetched ST (V-44) may
      // write as well, with the same address and value rules.
      if (pmem_men && pmem_wen && !st_h[1]) begin
        assert ((pm_we && pmem_addr == pm_addr && pmem_din == pm_data)
                || stc_h[1]);
        if (stc_h[1] && !(pm_we && pmem_addr == pm_addr)) begin
          if (abs_h[1]) assert (pmem_addr == off_h1);
          if (cyc_h[1]) assert (pmem_din == c_h1);
        end
      end
    end
  end
`endif

`ifdef MEM_TICKS
  reg [3:0] inflight = 0, started = 0;
  integer e;
  always @(posedge clock) begin
    for (e = 0; e < 4; e = e + 1) begin
      if (init) begin
        inflight[e] <= 1'b0;
        started[e] <= 1'b0;
      end else begin
        if (trace_tick && trace_engine == e) begin
          inflight[e] <= mem_issue;
          started[e] <= 1'b0;
        end
        if (start[e] && (inflight[e] || (mem_issue && trace_engine == e)))
          started[e] <= 1'b1;
      end
    end
  end
  always @(*) begin
    if (!init) begin
      if (mem_issue) assert (!trace_retire);
      if (trace_tick && inflight[trace_engine] && !started[trace_engine]
          && !start[trace_engine])
        assert (!trace_issue && trace_retire);
    end
  end
`endif

`ifdef MEM_COVER
  // The MEM_* checks are not vacuous: each access they constrain occurs.
  reg ld_done = 0;
  always @(posedge clock)
    if (!init && trace_tick && trace_retire && !trace_issue) ld_done <= 1'b1;
  always @(*) begin
    if (!init && c >= 2) begin
      cover (st_h[1] && abs_h[1] && pmem_wen);
      cover (st_h[1] && cyc_h[1] && pmem_wen);
      cover (ld_h[1] && !abs_h[1] && pmem_ren);
      cover (ld_done && pm_ack && pm_we);
      cover (stc_h[1] && !st_h[1] && pmem_wen && !pm_we);   // V-44
    end
  end
`endif

`ifdef MEM_HOST
  // A start or stop pulse is pending from the clock after it until the
  // engine's next slot clock (arch 3.1, V-38).
  reg [3:0] pend = 0;
  integer e;
  always @(posedge clock) begin
    for (e = 0; e < 4; e = e + 1)
      if (init) pend[e] <= 1'b0;
      else if (start[e] || stop[e]) pend[e] <= 1'b1;
      else if (slot == e) pend[e] <= 1'b0;
  end
  wire [1:0] k = slot + 2'd2;
  wire [2:0] st_k = k == 0 ? state0 : k == 1 ? state1 : k == 2 ? state2
                    : state3;
  always @(*) begin
    if (!init) begin
      if (pm_ack) assert (st_k != 3'd1 || pend[k] || start[k] || stop[k]);
      if (pm_ack && pm_we) begin
        assert (pmem_men && pmem_wen);
        assert (pmem_addr == pm_addr && pmem_din == pm_data);
      end
    end
  end
`endif
`endif
endmodule
