// The whole engine block as a reference machine: four engines that take turns
// through isa_step, their FIFOs, the event flags and the program memory port.
// Written from docs/isa.md and docs/architecture.md sections 2 and 3, before
// the author opened hw/src or src/chameleon.v.
//
// Clock 0 is the first clock with clear low. Engine e owns clocks 4k + e.
//
// "want_" outputs say in which clocks the specification fixes a value:
//   want_fetch   the port must read the program word at pm_a
//   want_write   the port must write pm_d at pm_a
// In other clocks the port may do anything except write.
//
// One corner has no value in the specification. A stalled instruction is
// fetched again (V-44). If its word was replaced by a WAIT meanwhile, that
// WAIT has not issued (R21), so its counters were never loaded. The counters
// then come from the inputs any_wt and any_wx, which the proof leaves to the
// hardware. The reference does not say what they are.
module isa_ref (
  input         clock, clear,
  input         cfg_we,
  input  [1:0]  cfg_engine, cfg_addr,
  input  [31:0] cfg_data,
  input  [3:0]  start, stop, resume, sticky_clear, fifo_clear,
  input  [3:0]  tx_push,
  input  [31:0] tx_data,
  input  [3:0]  rx_pop,
  input         pm_we, pm_re,
  input  [9:0]  pm_addr,
  input  [31:0] pm_data,
  input  [7:0]  host_flag_set, host_flag_clr,
  input  [31:0] pins_in,             // engine e in bits 8e+7 : 8e
  input  [31:0] pmem_dout,
  input  [7:0]  l0_status, l1_status,
  input  [5:0]  l0_room, l1_room, l0_count, l1_count,
  input  [31:0] l0_rx, l1_rx, l0_crc, l1_crc,
  input         l0_emit_ok, l1_emit_ok,
  input  [15:0] any_wt, any_wx,
  // Registered state, for comparison
  output reg [1:0]   slot,
  output reg [31:0]  cycles,
  output reg [7:0]   flags,
  output     [11:0]  q_run,
  output     [39:0]  q_pc,
  output     [63:0]  q_x, q_y, q_tmo, q_wt, q_wx,
  output     [127:0] q_osr, q_isr, q_hold, q_mword,
  output     [23:0]  q_osr_bits, q_isr_bits,
  output     [3:0]   q_z, q_c, q_t, q_lsel, q_stalled, q_busy,
  output     [3:0]   q_wt_ok, q_wx_ok,  // the counter was loaded
  output     [7:0]   q_depth,
  output     [39:0]  q_stk0, q_stk1,
  output     [31:0]  q_pins, q_oes, q_prev,
  output     [95:0]  q_acc,
  output     [19:0]  q_left,
  output     [3:0]   q_irq, q_ovf,
  output     [31:0]  q_code,
  output     [3:0]   q_cstart, q_cstop, q_cresume,
  output     [39:0]  q_entry, q_wbot, q_wtop,
  output     [95:0]  q_div,
  output     [95:0]  q_shift,        // config register 3, 24 bits each
  output     [7:0]   q_txn, q_rxn,
  output     [127:0] q_tx0, q_tx1, q_rx0, q_rx1,   // 0 is the head
  // Memory port in this clock
  output             want_fetch, want_write, host_free,
  output     [9:0]   pm_a,
  output     [31:0]  pm_d,
  output     [1:0]   pm_engine,      // the engine whose slot is in 2 clocks
  // Data accesses under way
  output reg         due1, due2, due1_we, due2_we,
  output reg [9:0]   due1_a, due2_a,
  output reg [31:0]  due1_d, due2_d,
  output reg         load,           // an LD's word is on pmem_dout now
  output reg [1:0]   load_e,
  output reg [31:0]  word,           // the memory word of the last clock
  // Effects of the slot in this clock
  output     [31:0]  ins,
  output             evald, tr_tick, tr_issue, tr_retire,
  output             fx_lane, fx_l_send, fx_l_take,
  output     [5:0]   fx_l_n,
  output     [31:0]  fx_l_data,
  output             fx_l_mode, fx_l_crc_tx, fx_l_crc_rx, fx_l_preset,
  output             fx_l_emit, fx_l_line, fx_l_arm,
  output     [14:0]  fx_l_arg
);
  // ---- state -------------------------------------------------------------
  reg [2:0]  run [0:3];
  reg [9:0]  pc [0:3], stk0 [0:3], stk1 [0:3];
  reg [15:0] x [0:3], y [0:3], tmo [0:3], wt [0:3], wx [0:3];
  reg [31:0] osr [0:3], isr [0:3], hold [0:3], mword [0:3];
  reg [5:0]  osr_bits [0:3], isr_bits [0:3];
  reg [1:0]  depth [0:3];
  reg [7:0]  pins [0:3], oes [0:3], prev [0:3], code [0:3];
  reg [23:0] acc [0:3];
  reg [4:0]  left [0:3];
  reg [3:0]  z, c, t, lsel, stalled, busy, irq, ovf;
  reg [3:0]  cstart, cstop, cresume;
  reg [9:0]  entry [0:3], wbot [0:3], wtop [0:3];
  reg [23:0] div [0:3];
  reg [23:0] shift [0:3];
  reg [1:0]  txn [0:3], rxn [0:3];
  reg [31:0] tx0 [0:3], tx1 [0:3], rx0 [0:3], rx1 [0:3];
  reg [3:0]  wt_ok, wx_ok;

  // ---- the slot ----------------------------------------------------------
  wire [2:0]  n_run;
  wire [9:0]  n_pc, n_stk0, n_stk1;
  wire [15:0] n_x, n_y, n_tmo, n_wt, n_wx;
  wire [31:0] n_osr, n_isr, n_hold;
  wire [5:0]  n_osr_bits, n_isr_bits;
  wire        n_z, n_c, n_t, n_lsel, n_stalled, n_busy;
  wire [1:0]  n_depth;
  wire [7:0]  n_pins, n_oes, n_prev;
  wire [23:0] n_acc;
  wire [4:0]  n_left;
  wire        fx_started, fx_pull, fx_push, fx_overflow, fx_irq;
  wire [31:0] fx_word, fx_mem_data;
  wire [7:0]  fx_set, fx_clr, fx_irq_code;
  wire        fx_mem, fx_mem_we;
  wire [9:0]  fx_mem_addr;
  wire [23:0] sh = shift[slot];

  isa_step step (
    .entry(entry[slot]), .wrap_bottom(wbot[slot]), .wrap_top(wtop[slot]),
    .div(div[slot]),
    .out_right(sh[0]), .in_right(sh[1]), .autopull(sh[2]), .autopush(sh[3]),
    .pull_sel(sh[5:4]), .push_sel(sh[7:6]), .side_base(sh[10:8]),
    .side_count(sh[13:12]), .out_base(sh[18:16]), .in_base(sh[22:20]),
    .c_start(cstart[slot]), .c_stop(cstop[slot]), .c_resume(cresume[slot]),
    .run(run[slot]), .pc(pc[slot]), .x(x[slot]), .y(y[slot]),
    .osr(osr[slot]), .osr_bits(osr_bits[slot]),
    .isr(isr[slot]), .isr_bits(isr_bits[slot]),
    .z(z[slot]), .c(c[slot]), .t(t[slot]),
    .depth(depth[slot]), .stk0(stk0[slot]), .stk1(stk1[slot]),
    .tmo(tmo[slot]), .lsel(lsel[slot]),
    .pins(pins[slot]), .oes(oes[slot]), .prev(prev[slot]),
    .acc(acc[slot]), .left(left[slot]), .stalled(stalled[slot]),
    .wt(wt_ok[slot] ? wt[slot] : any_wt),
    .wx(wx_ok[slot] ? wx[slot] : any_wx),
    .busy(busy[slot]), .hold(hold[slot]), .mword(mword[slot]),
    .word(word), .in(pins_in[8 * slot +: 8]), .cycles(cycles), .flags(flags),
    .tx_empty(txn[slot] == 2'd0), .tx_word(tx0[slot]),
    .rx_full(rxn[slot] == 2'd2),
    .l0_status(l0_status), .l1_status(l1_status),
    .l0_room(l0_room), .l1_room(l1_room),
    .l0_count(l0_count), .l1_count(l1_count),
    .l0_rx(l0_rx), .l1_rx(l1_rx), .l0_crc(l0_crc), .l1_crc(l1_crc),
    .l0_emit_ok(l0_emit_ok), .l1_emit_ok(l1_emit_ok),
    .n_run(n_run), .n_pc(n_pc), .n_x(n_x), .n_y(n_y),
    .n_osr(n_osr), .n_osr_bits(n_osr_bits),
    .n_isr(n_isr), .n_isr_bits(n_isr_bits),
    .n_z(n_z), .n_c(n_c), .n_t(n_t),
    .n_depth(n_depth), .n_stk0(n_stk0), .n_stk1(n_stk1),
    .n_tmo(n_tmo), .n_lsel(n_lsel),
    .n_pins(n_pins), .n_oes(n_oes), .n_prev(n_prev),
    .n_acc(n_acc), .n_left(n_left), .n_stalled(n_stalled),
    .n_wt(n_wt), .n_wx(n_wx), .n_busy(n_busy), .n_hold(n_hold),
    .fx_started(fx_started), .fx_pull(fx_pull), .fx_push(fx_push),
    .fx_word(fx_word), .fx_overflow(fx_overflow),
    .fx_set(fx_set), .fx_clr(fx_clr),
    .fx_irq(fx_irq), .fx_irq_code(fx_irq_code),
    .fx_mem(fx_mem), .fx_mem_we(fx_mem_we), .fx_mem_addr(fx_mem_addr),
    .fx_mem_data(fx_mem_data),
    .fx_lane(fx_lane), .fx_l_send(fx_l_send), .fx_l_take(fx_l_take),
    .fx_l_n(fx_l_n), .fx_l_data(fx_l_data), .fx_l_mode(fx_l_mode),
    .fx_l_crc_tx(fx_l_crc_tx), .fx_l_crc_rx(fx_l_crc_rx),
    .fx_l_preset(fx_l_preset), .fx_l_emit(fx_l_emit),
    .fx_l_line(fx_l_line), .fx_l_arm(fx_l_arm), .fx_l_arg(fx_l_arg),
    .tr_tick(tr_tick), .tr_issue(tr_issue), .tr_retire(tr_retire),
    .evald(evald), .ins(ins));

  // ---- the memory port (architecture.md 2 and 3.1, RTL-01) ---------------
  // One access a clock, for the engine whose slot is two clocks later.
  assign pm_engine = slot + 2'd2;
  // A pulse in this clock or the next cannot make the engine execute at its
  // coming slot, so the registered commands decide.
  wire executes = run[pm_engine] == 3'd1 && !cstart[pm_engine] &&
                  !cstop[pm_engine];
  assign host_free  = !executes && !due2;
  assign want_fetch = (executes && !due2 && !cresume[pm_engine]) ||
                      (due2 && !due2_we) || (host_free && pm_re && !pm_we);
  assign want_write = (due2 && due2_we) || (host_free && pm_we);
  assign pm_a = due2 ? due2_a : executes ? pc[pm_engine] : pm_addr;
  assign pm_d = due2 ? due2_d : pm_data;

  // ---- the clock ---------------------------------------------------------
  integer e;
  always @(posedge clock or posedge clear)
    if (clear) begin
      slot <= 0; cycles <= 0; flags <= 0; word <= 0;
      due1 <= 0; due2 <= 0; load <= 0; load_e <= 0;
      due1_we <= 0; due2_we <= 0; due1_a <= 0; due2_a <= 0;
      due1_d <= 0; due2_d <= 0;
      z <= 0; c <= 0; t <= 0; lsel <= 0; stalled <= 0; busy <= 0;
      wt_ok <= 0; wx_ok <= 0;
      irq <= 0; ovf <= 0; cstart <= 0; cstop <= 0; cresume <= 0;
      for (e = 0; e < 4; e = e + 1) begin
        run[e] <= 0; pc[e] <= 0; x[e] <= 0; y[e] <= 0; tmo[e] <= 0;
        osr[e] <= 0; osr_bits[e] <= 0; isr[e] <= 0; isr_bits[e] <= 0;
        depth[e] <= 0; stk0[e] <= 0; stk1[e] <= 0;
        pins[e] <= 0; oes[e] <= 0; prev[e] <= 0; code[e] <= 0;
        acc[e] <= 0; left[e] <= 0; wt[e] <= 0; wx[e] <= 0;
        hold[e] <= 0; mword[e] <= 0;
        entry[e] <= 0; wbot[e] <= 0; wtop[e] <= 10'd1023;       // R9
        div[e] <= 24'h100; shift[e] <= 24'h000003;
        txn[e] <= 0; rxn[e] <= 0;
        tx0[e] <= 0; tx1[e] <= 0; rx0[e] <= 0; rx1[e] <= 0;
      end
    end else begin
      slot <= slot + 2'd1;
      cycles <= cycles + 32'd1;
      word <= pmem_dout;

      // The engine that owns this slot
      run[slot] <= n_run; pc[slot] <= n_pc; x[slot] <= n_x; y[slot] <= n_y;
      osr[slot] <= n_osr; osr_bits[slot] <= n_osr_bits;
      isr[slot] <= n_isr; isr_bits[slot] <= n_isr_bits;
      z[slot] <= n_z; c[slot] <= n_c; t[slot] <= n_t;
      depth[slot] <= n_depth; stk0[slot] <= n_stk0; stk1[slot] <= n_stk1;
      tmo[slot] <= n_tmo; lsel[slot] <= n_lsel;
      pins[slot] <= n_pins; oes[slot] <= n_oes; prev[slot] <= n_prev;
      acc[slot] <= n_acc; left[slot] <= n_left;
      stalled[slot] <= n_stalled; wt[slot] <= n_wt; wx[slot] <= n_wx;
      busy[slot] <= n_busy; hold[slot] <= n_hold;
      // A counter is loaded while the stall that loaded it lasts. An LD or
      // ST in its place starts anew.
      if (!n_stalled || n_busy) begin
        wt_ok[slot] <= 0; wx_ok[slot] <= 0;
      end else if (evald && n_run == 3'd1 && ins[31:27] == 5'd4) begin
        if (ins[17]) wt_ok[slot] <= 1;
        if (ins[15:12] == 4'd5) wx_ok[slot] <= 1;
      end

      // Flags: a set from either side wins over a clear (R12, R19)
      flags <= (flags & ~(host_flag_clr | fx_clr)) | host_flag_set | fx_set;

      // Memory access of LD and ST
      due1 <= fx_mem; due1_we <= fx_mem_we;
      due1_a <= fx_mem_addr; due1_d <= fx_mem_data;
      due2 <= due1; due2_we <= due1_we; due2_a <= due1_a; due2_d <= due1_d;
      load <= due2 && !due2_we;
      load_e <= pm_engine;
      if (load) mword[load_e] <= pmem_dout;

      // Sticky bits. The specification does not say what a clear and an
      // event in one clock give. The event wins here, as for flags.
      for (e = 0; e < 4; e = e + 1) begin
        if (sticky_clear[e]) begin irq[e] <= 0; ovf[e] <= 0; end
      end
      if (fx_started) begin irq[slot] <= 0; ovf[slot] <= 0; code[slot] <= 0; end
      if (fx_irq) begin irq[slot] <= 1; code[slot] <= fx_irq_code; end
      if (fx_overflow) ovf[slot] <= 1;

      // Commands: a pulse in clock c acts in the first slot after c (R14)
      for (e = 0; e < 4; e = e + 1) begin
        cstart[e]  <= start[e]  || (cstart[e]  && slot != e);
        cstop[e]   <= stop[e]   || (cstop[e]   && slot != e);
        cresume[e] <= resume[e] || (cresume[e] && slot != e);
      end

      // Config registers
      if (cfg_we)
        case (cfg_addr)
          2'd0: entry[cfg_engine] <= cfg_data[9:0];
          2'd1: begin
            wbot[cfg_engine] <= cfg_data[9:0];
            wtop[cfg_engine] <= cfg_data[25:16];
          end
          2'd2: div[cfg_engine] <= cfg_data[23:0];
          2'd3: shift[cfg_engine] <= cfg_data[23:0] & 24'h7737FF;
        endcase

      // FIFOs, judged by their level at the start of the clock (R18)
      for (e = 0; e < 4; e = e + 1) begin
        if (fifo_clear[e]) begin txn[e] <= 0; rxn[e] <= 0; end
        else begin
          txn[e] <= txn[e] + (tx_push[e] && txn[e] != 2)
                           - (fx_pull && slot == e);
          rxn[e] <= rxn[e] + (fx_push && slot == e)
                           - (rx_pop[e] && rxn[e] != 0);
        end
        if (fx_pull && slot == e) tx0[e] <= tx1[e];
        if (tx_push[e] && txn[e] != 2) begin
          if (txn[e] - (fx_pull && slot == e) == 0) tx0[e] <= tx_data;
          else tx1[e] <= tx_data;
        end
        if (rx_pop[e] && rxn[e] != 0) rx0[e] <= rx1[e];
        if (fx_push && slot == e) begin
          if (rxn[e] - (rx_pop[e] && rxn[e] != 0) == 0) rx0[e] <= fx_word;
          else rx1[e] <= fx_word;
        end
      end
    end

  // ---- flat views --------------------------------------------------------
  assign q_z = z; assign q_c = c; assign q_t = t; assign q_lsel = lsel;
  assign q_stalled = stalled; assign q_busy = busy;
  assign q_wt_ok = wt_ok; assign q_wx_ok = wx_ok;
  assign q_irq = irq; assign q_ovf = ovf;
  assign q_cstart = cstart; assign q_cstop = cstop; assign q_cresume = cresume;
  genvar g;
  generate for (g = 0; g < 4; g = g + 1) begin : view
    assign q_run[3 * g +: 3] = run[g];
    assign q_pc[10 * g +: 10] = pc[g];
    assign q_x[16 * g +: 16] = x[g];
    assign q_y[16 * g +: 16] = y[g];
    assign q_tmo[16 * g +: 16] = tmo[g];
    assign q_wt[16 * g +: 16] = wt[g];
    assign q_wx[16 * g +: 16] = wx[g];
    assign q_osr[32 * g +: 32] = osr[g];
    assign q_isr[32 * g +: 32] = isr[g];
    assign q_hold[32 * g +: 32] = hold[g];
    assign q_mword[32 * g +: 32] = mword[g];
    assign q_osr_bits[6 * g +: 6] = osr_bits[g];
    assign q_isr_bits[6 * g +: 6] = isr_bits[g];
    assign q_depth[2 * g +: 2] = depth[g];
    assign q_stk0[10 * g +: 10] = stk0[g];
    assign q_stk1[10 * g +: 10] = stk1[g];
    assign q_pins[8 * g +: 8] = pins[g];
    assign q_oes[8 * g +: 8] = oes[g];
    assign q_prev[8 * g +: 8] = prev[g];
    assign q_code[8 * g +: 8] = code[g];
    assign q_acc[24 * g +: 24] = acc[g];
    assign q_left[5 * g +: 5] = left[g];
    assign q_entry[10 * g +: 10] = entry[g];
    assign q_wbot[10 * g +: 10] = wbot[g];
    assign q_wtop[10 * g +: 10] = wtop[g];
    assign q_div[24 * g +: 24] = div[g];
    assign q_shift[24 * g +: 24] = shift[g];
    assign q_txn[2 * g +: 2] = txn[g];
    assign q_rxn[2 * g +: 2] = rxn[g];
    assign q_tx0[32 * g +: 32] = tx0[g];
    assign q_tx1[32 * g +: 32] = tx1[g];
    assign q_rx0[32 * g +: 32] = rx0[g];
    assign q_rx1[32 * g +: 32] = rx1[g];
  end endgenerate
endmodule
