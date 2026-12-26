// The engine block and the reference machine side by side.
//
// Every input is free in every clock: host traffic, pins, lane status and the
// word that the program memory returns. So the statement holds for any
// program, also one that changes while it runs.
//
//   same   every register of the block has the value the reference gives it
//   BASE   from any state, one clock with clear high makes "same" true
//   STEP   from any state with "same", one clock keeps "same", and every
//          output in that clock is what the reference says
//   ALL    both in one: from a first clock with clear high, "same" and the
//          outputs hold in every clock, with clear free afterwards. The
//          solver joins the parts by induction over the clock
//
// BASE and STEP together cover every clock of every run. STEP has one clock,
// so there is no depth to run out of. isa.sby splits STEP by the instruction
// in the slot (CLASS). Every slot has a class from 0 to 10, because class_
// below has a default, and there is one task for each number.
module isa_proof (
  input         clock,
`ifdef ALL
  input         clear,
`endif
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
  input  [7:0]  pins_in0, pins_in1, pins_in2, pins_in3,
  input  [31:0] pmem_dout,
  input  [7:0]  lane0_status, lane1_status,
  input  [5:0]  lane0_tx_room, lane1_tx_room, lane0_rx_count, lane1_rx_count,
  input  [31:0] lane0_rx_data, lane1_rx_data, lane0_crc, lane1_crc,
  input         lane0_crc_emit_ready, lane1_crc_emit_ready,
  input  [1:0]  dbg_engine,
  input  [2:0]  dbg_reg
);
  // Two states only: the free one, and the one a clock later.
  reg second = 1'b0;
  always @(posedge clock) second <= 1'b1;
`ifdef BASE
  wire clear = !second;
`elsif COVER
  wire clear = !second;
`elsif ALL
`else
  wire clear = 1'b0;
`endif

  // ---- the hardware ------------------------------------------------------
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
  // Its registers, named by open_block.py. Rings: stage p in entry p.
  wire [95:0]  r_acc;
  wire [3:0]   r_c, r_z, r_t, r_lsel, r_stalled, r_ldst;
  wire [31:0]  r_code, r_oes, r_pins, r_prev;
  wire [3:0]   r_cstart, r_cstop, r_cresume, r_irq, r_ovf;
  wire [31:0]  r_cycles, r_d_instr, r_d_mask, r_d_op;
  wire [5:0]   r_d_comp, r_d_n;
  wire         r_d_illegal;
  wire [19:0]  r_delay;
  wire [7:0]   r_flags;
  wire [3:0]   r_g_autopull, r_g_autopush, r_g_in_right, r_g_out_right;
  wire [95:0]  r_g_div;
  wire [39:0]  r_g_entry, r_g_wbot, r_g_wtop;
  wire [11:0]  r_g_in_base, r_g_out_base, r_g_side_base;
  wire [7:0]   r_g_pull_bits, r_g_push_bits, r_g_side_count;
  wire [127:0] r_isr, r_osr;
  wire [23:0]  r_isr_bits, r_osr_bits;
  wire [3:0]   r_macc;
  wire [39:0]  r_maddr, r_pc, r_stk0, r_stk1;
  wire [79:0]  r_mop;
  wire [127:0] r_rx_m0, r_rx_m1, r_tx_m0, r_tx_m1;
  wire [7:0]   r_rx_n, r_tx_n, r_sp;
  wire [3:0]   r_rx_rd, r_rx_wr, r_tx_rd, r_tx_wr;
  wire [1:0]   r_slot;
  wire [11:0]  r_state;
  wire [63:0]  r_tcnt, r_tmo, r_wcnt, r_x, r_y;

  chameleon_engine_block dut (.*);

  // ---- the reference -----------------------------------------------------
  wire [1:0]   slot;
  wire [31:0]  m_cycles;
  wire [7:0]   m_flags;
  wire [11:0]  q_run;
  wire [39:0]  q_pc;
  wire [63:0]  q_x, q_y, q_tmo, q_wt, q_wx;
  wire [127:0] q_osr, q_isr, q_hold, q_mword;
  wire [23:0]  q_osr_bits, q_isr_bits;
  wire [3:0]   q_z, q_c, q_t, q_lsel, q_stalled, q_busy, q_wt_ok, q_wx_ok;
  wire [7:0]   q_depth;
  wire [39:0]  q_stk0, q_stk1;
  wire [31:0]  q_pins, q_oes, q_prev;
  wire [95:0]  q_acc;
  wire [19:0]  q_left;
  wire [3:0]   q_irq, q_ovf;
  wire [31:0]  q_code;
  wire [3:0]   q_cstart, q_cstop, q_cresume;
  wire [39:0]  q_entry, q_wbot, q_wtop;
  wire [95:0]  q_div, q_shift;
  wire [7:0]   q_txn, q_rxn;
  wire [127:0] q_tx0, q_tx1, q_rx0, q_rx1;
  wire         want_fetch, want_write, host_free;
  wire [9:0]   pm_a;
  wire [31:0]  pm_d;
  wire [1:0]   pm_engine;
  wire         due1, due2, due1_we, due2_we, load;
  wire [9:0]   due1_a, due2_a;
  wire [31:0]  due1_d, due2_d, word;
  wire [1:0]   load_e;
  wire [31:0]  ins;
  wire         evald, tr_tick, tr_issue, tr_retire;
  wire         fx_lane, fx_l_send, fx_l_take, fx_l_mode, fx_l_crc_tx;
  wire         fx_l_crc_rx, fx_l_preset, fx_l_emit, fx_l_line, fx_l_arm;
  wire [5:0]   fx_l_n;
  wire [31:0]  fx_l_data;
  wire [14:0]  fx_l_arg;

  isa_ref m (
    .*, .cycles(m_cycles), .flags(m_flags),
    .pins_in({pins_in3, pins_in2, pins_in1, pins_in0}),
    .l0_status(lane0_status), .l1_status(lane1_status),
    .l0_room(lane0_tx_room), .l1_room(lane1_tx_room),
    .l0_count(lane0_rx_count), .l1_count(lane1_rx_count),
    .l0_rx(lane0_rx_data), .l1_rx(lane1_rx_data),
    .l0_crc(lane0_crc), .l1_crc(lane1_crc),
    .l0_emit_ok(lane0_crc_emit_ready), .l1_emit_ok(lane1_crc_emit_ready),
    .any_wt(r_tcnt[15:0]), .any_wx(r_wcnt[15:0]));

  // ---- the same state ----------------------------------------------------
  // isa.md section 3 and the operand tables: what halts with ILLEGAL.
  function reserved(input [31:0] w);
    case (w[31:27])
      5'd1, 5'd2, 5'd3: reserved = w[17:13] > 5'd21;
      5'd4:  reserved = w[15:12] > 4'd5;
      5'd8:  reserved = w[17:14] > 4'd8 || w[13:10] > 4'd8 || w[9:8] == 2'd3;
      5'd11: reserved = w[17:15] > 3'd5;
      5'd12: reserved = w[17:16] == 2'd3;
      5'd13: reserved = w[17:15] > 3'd5 || w[14:13] == 2'd3;
      5'd14: reserved = w[17:15] == 3'd7 || w[14:13] == 2'd3;
      5'd0, 5'd5, 5'd6, 5'd7, 5'd9, 5'd10, 5'd16, 5'd17, 5'd18, 5'd19, 5'd20,
      5'd21, 5'd22, 5'd23, 5'd30: reserved = 1'b0;
      default: reserved = 1'b1;
    endcase
  endfunction

  wire [3:0] s_regs, s_mem, s_cfg, s_fifo, s_place;
  genvar e;
  generate for (e = 0; e < 4; e = e + 1) begin : same_
    wire [1:0] p = e[1:0] - slot;          // the ring stage engine e is in
    wire [1:0] dp = q_depth[2*e +: 2];
    assign s_regs[e] =
      r_state[3*p +: 3] == q_run[3*e +: 3] && q_run[3*e +: 3] <= 3'd4 &&
      r_pc[10*p +: 10] == q_pc[10*e +: 10] &&
      r_x[16*p +: 16] == q_x[16*e +: 16] &&
      r_y[16*p +: 16] == q_y[16*e +: 16] &&
      r_osr[32*p +: 32] == q_osr[32*e +: 32] &&
      r_osr_bits[6*p +: 6] == q_osr_bits[6*e +: 6] &&
      q_osr_bits[6*e +: 6] <= 6'd32 &&
      r_isr[32*p +: 32] == q_isr[32*e +: 32] &&
      r_isr_bits[6*p +: 6] == q_isr_bits[6*e +: 6] &&
      q_isr_bits[6*e +: 6] <= 6'd32 &&
      r_z[p] == q_z[e] && r_c[p] == q_c[e] && r_t[p] == q_t[e] &&
      r_lsel[p] == q_lsel[e] && r_tmo[16*p +: 16] == q_tmo[16*e +: 16] &&
      r_sp[2*p +: 2] == dp && dp <= 2'd2 &&
      (dp == 2'd0 || r_stk0[10*p +: 10] == q_stk0[10*e +: 10]) &&
      (dp != 2'd2 || r_stk1[10*p +: 10] == q_stk1[10*e +: 10]) &&
      r_prev[8*p +: 8] == q_prev[8*e +: 8] &&
      r_acc[24*p +: 24] == q_acc[24*e +: 24] &&
      r_delay[5*p +: 5] == q_left[5*e +: 5] &&
      r_stalled[p] == q_stalled[e];

    // LD, ST and the counters of WAIT share registers.
    wire [31:0] hold = q_hold[32*e +: 32];
    wire [31:0] both = {r_tcnt[16*p +: 16], r_wcnt[16*p +: 16]};
    wire flying = (p == 2'd3 && due1) || (p == 2'd2 && due2) ||
                  (p == 2'd1 && load);
    assign s_mem[e] =
      r_ldst[p] == q_busy[e] &&
      (!q_busy[e] || (q_stalled[e] && r_mop[20*p +: 20] == hold[31:12] &&
        (hold[31:27] == 5'd13 || hold[31:27] == 5'd14) && !reserved(hold))) &&
      (!q_busy[e] || hold[31:27] != 5'd13 || flying ||
        both == q_mword[32*e +: 32]) &&
      (!flying || q_busy[e]) &&
      (!q_wt_ok[e] || (q_stalled[e] && !q_busy[e] &&
        r_tcnt[16*p +: 16] == q_wt[16*e +: 16])) &&
      (!q_wx_ok[e] || (q_stalled[e] && !q_busy[e] &&
        r_wcnt[16*p +: 16] == q_wx[16*e +: 16]));

    wire [23:0] sh = q_shift[24*e +: 24];
    assign s_cfg[e] =
      r_g_entry[10*p +: 10] == q_entry[10*e +: 10] &&
      r_g_wbot[10*p +: 10] == q_wbot[10*e +: 10] &&
      r_g_wtop[10*p +: 10] == q_wtop[10*e +: 10] &&
      r_g_div[24*p +: 24] == q_div[24*e +: 24] &&
      sh == {1'b0, r_g_in_base[3*p +: 3], 1'b0, r_g_out_base[3*p +: 3], 2'b0,
             r_g_side_count[2*p +: 2], 1'b0, r_g_side_base[3*p +: 3],
             r_g_push_bits[2*p +: 2], r_g_pull_bits[2*p +: 2],
             r_g_autopush[p], r_g_autopull[p], r_g_in_right[p],
             r_g_out_right[p]};

    wire [1:0] tn = q_txn[2*e +: 2], rn = q_rxn[2*e +: 2];
    wire [31:0] t0 = r_tx_m0[32*e +: 32], t1 = r_tx_m1[32*e +: 32];
    wire [31:0] r0 = r_rx_m0[32*e +: 32], r1 = r_rx_m1[32*e +: 32];
    assign s_fifo[e] =
      r_tx_n[2*e +: 2] == tn && tn <= 2'd2 && r_rx_n[2*e +: 2] == rn &&
      rn <= 2'd2 && r_tx_wr[e] == (r_tx_rd[e] ^ tn[0]) &&
      r_rx_wr[e] == (r_rx_rd[e] ^ rn[0]) &&
      (tn == 2'd0 || q_tx0[32*e +: 32] == (r_tx_rd[e] ? t1 : t0)) &&
      (tn != 2'd2 || q_tx1[32*e +: 32] == (r_tx_rd[e] ? t0 : t1)) &&
      (rn == 2'd0 || q_rx0[32*e +: 32] == (r_rx_rd[e] ? r1 : r0)) &&
      (rn != 2'd2 || q_rx1[32*e +: 32] == (r_rx_rd[e] ? r0 : r1));

    assign s_place[e] =
      r_pins[8*e +: 8] == q_pins[8*e +: 8] &&
      r_oes[8*e +: 8] == q_oes[8*e +: 8] &&
      r_irq[e] == q_irq[e] && r_ovf[e] == q_ovf[e] &&
      r_code[8*e +: 8] == q_code[8*e +: 8] &&
      r_cstart[e] == q_cstart[e] && r_cstop[e] == q_cstop[e] &&
      r_cresume[e] == q_cresume[e];
  end endgenerate

  // Accesses under way: stage 3 one clock after the slot, then stage 2, 1.
  wire s_flight =
    r_macc[3] == due1 && r_macc[2] == due2 && !r_macc[0] &&
    (!load || load_e == slot + 2'd1) &&
    load == (r_macc[1] && r_mop[20*1 + 15 +: 5] == 5'd13) &&
    (!due1 || (r_maddr[30 +: 10] == due1_a &&
       due1_we == (r_mop[20*3 + 15 +: 5] == 5'd14) &&
       (!due1_we || {r_tcnt[48 +: 16], r_wcnt[48 +: 16]} == due1_d))) &&
    (!due2 || (r_maddr[20 +: 10] == due2_a &&
       due2_we == (r_mop[20*2 + 15 +: 5] == 5'd14) &&
       (!due2_we || {r_tcnt[32 +: 16], r_wcnt[32 +: 16]} == due2_d)));

  // The decoded word of this slot. Right after reset nothing is decoded yet,
  // and no engine runs.
  wire        mem_now = q_busy[slot];
  wire [31:0] now = mem_now ? q_hold[32*slot +: 32] : word;
  wire [5:0]  n = now[4:0] == 5'd0 ? 6'd32 : {1'b0, now[4:0]};
  wire s_decode = q_run[3*slot +: 3] != 3'd1 ||
    r_d_instr[31:12] == now[31:12] && r_d_op == 32'd1 << now[31:27] &&
    r_d_illegal == reserved(now) &&
    (mem_now || (r_d_instr[11:0] == now[11:0] && r_d_n == n &&
                 r_d_comp == 6'd32 - n && r_d_mask == ~(32'hFFFF_FFFF << n)));

  wire s_shared = r_slot == slot && r_cycles == m_cycles && r_flags == m_flags;
  wire same = s_shared && s_decode && s_flight && &s_regs && &s_mem &&
              &s_cfg && &s_fifo && &s_place;

  // ---- the same outputs --------------------------------------------------
  function [31:0] cfg_word(input [1:0] a, input [9:0] ent, wb, wt,
                           input [23:0] dv, sf);
    case (a)
      2'd0: cfg_word = {22'd0, ent};
      2'd1: cfg_word = {6'd0, wt, 6'd0, wb};
      2'd2: cfg_word = {8'd0, dv};
      2'd3: cfg_word = {8'd0, sf};
    endcase
  endfunction
  function [31:0] dbg_word(input [2:0] a, input [9:0] pc, input [15:0] x, y,
                           input [31:0] osr, isr, status, input [15:0] tmo,
                           input [7:0] code, input [4:0] left);
    case (a)
      3'd0: dbg_word = {22'd0, pc};
      3'd1: dbg_word = {16'd0, x};
      3'd2: dbg_word = {16'd0, y};
      3'd3: dbg_word = osr;
      3'd4: dbg_word = isr;
      3'd5: dbg_word = status;
      3'd6: dbg_word = {16'd0, tmo};
      3'd7: dbg_word = {16'd0, code, 3'd0, left};
    endcase
  endfunction
  wire [127:0] m_status, m_dbg, m_cfg;
  generate for (e = 0; e < 4; e = e + 1) begin : view
    assign m_status[32*e +: 32] =
      {4'd0, q_irq[e], q_ovf[e], q_depth[2*e +: 2], 2'd0, q_isr_bits[6*e +: 6],
       2'd0, q_osr_bits[6*e +: 6], q_lsel[e], q_t[e], q_c[e], q_z[e],
       q_stalled[e], q_run[3*e +: 3]};
    assign m_dbg[32*e +: 32] =
      dbg_word(dbg_reg, q_pc[10*e +: 10], q_x[16*e +: 16], q_y[16*e +: 16],
               q_osr[32*e +: 32], q_isr[32*e +: 32], m_status[32*e +: 32],
               q_tmo[16*e +: 16], q_code[8*e +: 8], q_left[5*e +: 5]);
    assign m_cfg[32*e +: 32] =
      cfg_word(cfg_addr, q_entry[10*e +: 10], q_wbot[10*e +: 10],
               q_wtop[10*e +: 10], q_div[24*e +: 24], q_shift[24*e +: 24]);
  end endgenerate

  wire o_state =
    {pins_out3, pins_out2, pins_out1, pins_out0} == q_pins &&
    {pins_oe3, pins_oe2, pins_oe1, pins_oe0} == q_oes &&
    {state3, state2, state1, state0} == q_run &&
    irq == q_irq && rx_overflow == q_ovf &&
    {irq_code3, irq_code2, irq_code1, irq_code0} == q_code &&
    flags == m_flags && cycles == m_cycles &&
    cfg_rdata == m_cfg[32*cfg_engine +: 32] &&
    dbg_data == m_dbg[32*dbg_engine +: 32] &&
    slot_cfg == m_cfg[32*slot +: 32] && slot_dbg == m_dbg[32*slot +: 32];
  wire [127:0] heads = {rx_data3, rx_data2, rx_data1, rx_data0};
  wire [3:0] o_head;
  generate for (e = 0; e < 4; e = e + 1) begin : fifo_out
    assign o_head[e] = rx_empty[e] == (q_rxn[2*e +: 2] == 2'd0) &&
      tx_full[e] == (q_txn[2*e +: 2] == 2'd2) &&
      (rx_empty[e] || heads[32*e +: 32] == q_rx0[32*e +: 32]);
  end endgenerate
  wire o_fifo =
    {tx_level3, tx_level2, tx_level1, tx_level0} == q_txn &&
    {rx_level3, rx_level2, rx_level1, rx_level0} == q_rxn && &o_head &&
    (rx_empty[slot] || slot_rx == q_rx0[32*slot +: 32]);
  // The memory port. Every write is one that the reference makes, and no
  // clock reads and writes at once.
  wire o_port =
    (pmem_men && pmem_wen) == want_write &&
    (!want_write || (pmem_addr == pm_a && pmem_din == pm_d && !pmem_ren)) &&
    (!want_fetch || (pmem_men && pmem_ren && !pmem_wen && pmem_addr == pm_a))
    && pm_ack == ((pm_we || pm_re) && host_free) && pm_rdata == pmem_dout;
  wire o_lane =
    lc_tx_push == fx_l_send && lc_rx_take == fx_l_take &&
    lc_mode_we == fx_l_mode && lc_crc_emit == fx_l_emit &&
    lc_line_we == fx_l_line && lc_rx_arm == fx_l_arm &&
    lc_crc_reset[0] == fx_l_crc_tx && lc_crc_reset[1] == fx_l_crc_rx &&
    lc_lane == fx_lane &&
    (!fx_l_send || (lc_tx_n == fx_l_n && lc_tx_data == fx_l_data)) &&
    (!fx_l_take || lc_rx_n == fx_l_n) &&
    (!fx_l_mode || lc_mode == fx_l_arg) &&
    (!fx_l_line || lc_line == fx_l_arg[1:0]) &&
    (!(fx_l_crc_tx || fx_l_crc_rx) || lc_crc_reset[2] == fx_l_preset);
  wire o_trace =
    trace_tick == tr_tick && trace_issue == tr_issue &&
    trace_retire == tr_retire && trace_engine == slot &&
    trace_pc == q_pc[10*slot +: 10];

  // ---- the classes -------------------------------------------------------
  // 0 no instruction in this slot: other run states, commands, no tick, delay
  // 1 ALU and CMP   2 NOP, jumps, calls, returns, HALT   3 SET, MOV
  // 4 OUT, PULL     5 IN, PUSH   6 WAIT   7 EVT   8 LD, ST   9 LANE
  // 10 opcodes with no instruction
  (* keep *) reg [3:0] class_;
  always @* begin
    case (ins[31:27])
      5'd16, 5'd17, 5'd18, 5'd19, 5'd20, 5'd21, 5'd22, 5'd23: class_ = 4'd1;
      5'd0, 5'd1, 5'd2, 5'd3, 5'd30: class_ = 4'd2;
      5'd5, 5'd8: class_ = 4'd3;
      5'd6, 5'd9: class_ = 4'd4;
      5'd7, 5'd10: class_ = 4'd5;
      5'd4: class_ = 4'd6;
      5'd12: class_ = 4'd7;
      5'd13, 5'd14: class_ = 4'd8;
      5'd11: class_ = 4'd9;
      default: class_ = 4'd10;
    endcase
    if (!evald) class_ = 4'd0;
  end

`ifdef BASE
  always @* if (second) begin
    assert (s_shared); assert (s_decode); assert (s_flight);
    assert (&s_regs); assert (&s_mem); assert (&s_cfg); assert (&s_fifo);
    assert (&s_place);
  end
`endif
`ifdef STEP
  always @* begin
    if (!second) begin
      assume (same);
`ifdef CLASS
      assume (class_ == `CLASS);
`endif
      assert (o_state); assert (o_fifo); assert (o_port); assert (o_lane);
      assert (o_trace);
    end else begin
      assert (s_shared); assert (s_decode); assert (s_flight);
      assert (&s_regs); assert (&s_mem); assert (&s_cfg); assert (&s_fifo);
      assert (&s_place);
    end
  end
`endif
`ifdef ALL
  always @* begin
    if (!second) assume (clear);
    assert (same);
    if (!clear) assert (o_state && o_fifo && o_port && o_lane && o_trace);
  end
`endif
`ifdef COVER
  // From reset, with "same" true: every class of instruction is reached, and
  // so are the states that the harder cases of STEP start from. So the
  // assumption of STEP does not leave out what it is meant to cover.
  genvar k;
  generate for (k = 0; k <= 10; k = k + 1) begin : reach
    always @* cover (second && same && class_ == k);
  end endgenerate
  always @* if (second && same && evald) begin
    cover (mem_now && ins[31:27] == 5'd13);                 // LD completes
    cover (mem_now && ins[31:27] == 5'd14);                 // ST completes
    cover (ins[31:27] == 5'd4 && q_wt_ok[slot] && tr_retire); // WAIT ends late
    cover (ins[31:27] == 5'd2 && q_depth[2*slot +: 2] == 2'd2); // full stack
    cover (ins[31:27] == 5'd6 && r_g_autopull[0] && tr_retire &&
           q_osr_bits[6*slot +: 6] == 6'd0);                // OUT pulls
    cover (ins[31:27] == 5'd7 && r_g_autopush[0] && q_rxn[2*slot +: 2] == 2'd2
           && !tr_retire);                                  // IN stalls
  end
`endif
endmodule
