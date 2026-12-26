// One slot of one engine, written from docs/isa.md (v1.4, rulings R1 to R22)
// and docs/architecture.md, before the author opened hw/src or
// src/chameleon.v. The git history of this file is the evidence.
//
// Combinational. Inputs: the engine's state at the start of its slot clock,
// its config, the word fetched two clocks earlier, and what the slot sees of
// the rest of the chip. Outputs: the state after the slot and the effects on
// FIFOs, flags, memory and lanes. "n_" marks a next state, "fx_" an effect.
//
// State the specification names only in words, and the names used here:
//   stalled   the instruction at PC has been evaluated and did not complete
//   left      delay ticks left
//   wt        ticks left before a timed WAIT gives up (section 4.3)
//   wx        ticks left of WAIT ticks (X at the issue tick)
//   busy      an LD or ST has issued and not completed (section 4.7)
//   hold      the word of that LD or ST as it issued (RTL-03)
//   mword     the memory word an LD read, held until it completes
module isa_step (
  // Config registers 0 to 3, as architecture.md section 3.1 lays them out
  input  [9:0]  entry, wrap_bottom, wrap_top,
  input  [23:0] div,
  input         out_right, in_right, autopull, autopush,
  input  [1:0]  pull_sel, push_sel,
  input  [2:0]  side_base,
  input  [1:0]  side_count,
  input  [2:0]  out_base, in_base,
  // Commands waiting for this slot (R14, R15)
  input         c_start, c_stop, c_resume,
  // State
  input  [2:0]  run,
  input  [9:0]  pc,
  input  [15:0] x, y,
  input  [31:0] osr,
  input  [5:0]  osr_bits,
  input  [31:0] isr,
  input  [5:0]  isr_bits,
  input         z, c, t,
  input  [1:0]  depth,
  input  [9:0]  stk0, stk1,          // stk0 is the older entry
  input  [15:0] tmo,
  input         lsel,
  input  [7:0]  pins, oes, prev,
  input  [23:0] acc,
  input  [4:0]  left,
  input         stalled,
  input  [15:0] wt, wx,
  input         busy,
  input  [31:0] hold, mword,
  // What the slot sees
  input  [31:0] word,                // fetched from PC two clocks earlier
  input  [7:0]  in,                  // engine inputs, sampled in this clock
  input  [31:0] cycles,
  input  [7:0]  flags,
  input         tx_empty,
  input  [31:0] tx_word,             // head of the TX FIFO
  input         rx_full,
  // The two lanes
  input  [7:0]  l0_status, l1_status,
  input  [5:0]  l0_room, l1_room,    // free bits in the TX queue
  input  [5:0]  l0_count, l1_count,  // received bits
  input  [31:0] l0_rx, l1_rx,        // first received bit in bit 0
  input  [31:0] l0_crc, l1_crc,
  input         l0_emit_ok, l1_emit_ok,
  // State after the slot
  output reg [2:0]  n_run,
  output reg [9:0]  n_pc,
  output reg [15:0] n_x, n_y,
  output reg [31:0] n_osr,
  output reg [5:0]  n_osr_bits,
  output reg [31:0] n_isr,
  output reg [5:0]  n_isr_bits,
  output reg        n_z, n_c, n_t,
  output reg [1:0]  n_depth,
  output reg [9:0]  n_stk0, n_stk1,
  output reg [15:0] n_tmo,
  output reg        n_lsel,
  output reg [7:0]  n_pins, n_oes, n_prev,
  output reg [23:0] n_acc,
  output reg [4:0]  n_left,
  output reg        n_stalled,
  output reg [15:0] n_wt, n_wx,
  output reg        n_busy,
  output reg [31:0] n_hold,
  // Effects
  output reg        fx_started,      // clears IRQ, RX_OVERFLOW, IRQ_CODE (R22)
  output reg        fx_pull,         // pops the TX FIFO
  output reg        fx_push,         // pushes fx_word into the RX FIFO
  output reg [31:0] fx_word,
  output reg        fx_overflow,
  output reg [7:0]  fx_set, fx_clr,  // event flags
  output reg        fx_irq,
  output reg [7:0]  fx_irq_code,
  output reg        fx_mem,          // takes the memory in clock s + 2
  output reg        fx_mem_we,
  output reg [9:0]  fx_mem_addr,
  output reg [31:0] fx_mem_data,
  // Lane commands, all to lane fx_lane
  output            fx_lane,
  output reg        fx_l_send,       // append fx_l_n bits of fx_l_data
  output reg        fx_l_take,       // take fx_l_n received bits
  output reg [5:0]  fx_l_n,
  output reg [31:0] fx_l_data,
  output reg        fx_l_mode,       // MODE = fx_l_arg[14:0]
  output reg        fx_l_crc_tx, fx_l_crc_rx, fx_l_preset,
  output reg        fx_l_emit,
  output reg        fx_l_line,       // line state = fx_l_arg[1:0]
  output reg        fx_l_arm,
  output     [14:0] fx_l_arg,
  // Trace
  output reg        tr_tick, tr_issue, tr_retire,
  output reg        evald,           // an instruction is evaluated in this slot
  output     [31:0] ins              // the word it is evaluated from
);
  localparam STOPPED = 3'd0, RUNNING = 3'd1, HALTED = 3'd2, ILLEGAL = 3'd3,
             STACK = 3'd4;

  // ---- helpers -----------------------------------------------------------
  function [7:0] rotl8(input [7:0] v, input [2:0] n);   // bit i to pin n + i
    reg [15:0] w;
    begin w = {8'd0, v} << n; rotl8 = w[7:0] | w[15:8]; end
  endfunction
  function [7:0] rotr8(input [7:0] v, input [2:0] n);   // pin n + i to bit i
    reg [15:0] w;
    begin w = {v, v} >> n; rotr8 = w[7:0]; end
  endfunction
  function [31:0] rev32(input [31:0] v);
    integer i;
    for (i = 0; i < 32; i = i + 1) rev32[i] = v[31 - i];
  endfunction
  function [15:0] rev16(input [15:0] v);
    integer i;
    for (i = 0; i < 16; i = i + 1) rev16[i] = v[15 - i];
  endfunction
  function [9:0] rev10(input [9:0] v);
    integer i;
    for (i = 0; i < 10; i = i + 1) rev10[i] = v[9 - i];
  endfunction
  function [7:0] rev8(input [7:0] v);
    integer i;
    for (i = 0; i < 8; i = i + 1) rev8[i] = v[7 - i];
  endfunction
  function [5:0] width(input [1:0] sel);                // PULL_BITS, PUSH_BITS
    case (sel)
      2'd1: width = 6'd8;
      2'd2: width = 6'd16;
      default: width = 6'd32;
    endcase
  endfunction

  // ---- decode ------------------------------------------------------------
  assign ins = busy ? hold : word;
  wire [4:0]  op   = ins[31:27];
  wire [4:0]  dly  = ins[26:22];
  wire        sse  = ins[21];
  wire [2:0]  ssv  = ins[20:18];
  wire [15:0] imm  = ins[15:0];
  wire [9:0]  addr = ins[9:0];
  wire [2:0]  idx  = ins[12:10];
  wire [4:0]  cond = ins[17:13];
  wire [5:0]  n    = (ins[4:0] == 5'd0) ? 6'd32 : {1'b0, ins[4:0]};
  wire [31:0] nmask = ~(32'hFFFF_FFFF << n);

  // ---- what the lane this engine addresses says --------------------------
  assign fx_lane  = lsel;
  assign fx_l_arg = ins[14:0];
  wire [7:0]  l_status = lsel ? l1_status  : l0_status;
  wire [5:0]  l_room   = lsel ? l1_room    : l0_room;
  wire [5:0]  l_count  = lsel ? l1_count   : l0_count;
  wire [31:0] l_rx     = lsel ? l1_rx      : l0_rx;
  wire [31:0] l_crc    = lsel ? l1_crc     : l0_crc;
  wire        l_emit   = lsel ? l1_emit_ok : l0_emit_ok;

  // ---- the divider (section 2, R10) --------------------------------------
  wire [23:0] div_eff = (div < 24'h100) ? 24'h100 : div;
  wire        due     = acc < 24'h100;

  // ---- side-set (section 3, R3) ------------------------------------------
  wire [7:0] ss_mask = !sse ? 8'd0
                     : rotl8(~(8'hFF << side_count), side_base);
  wire [7:0] ss_val  = rotl8({5'd0, ssv}, side_base);

  // ---- flow --------------------------------------------------------------
  wire [9:0] pc_adv = (pc == wrap_top) ? wrap_bottom : pc + 10'd1;
  reg holds, cond_ok;
  always @* begin
    cond_ok = 1'b1;
    case (cond)
      5'd0:  holds = 1'b1;
      5'd1:  holds = x == 16'd0;
      5'd2:  holds = x != 16'd0;
      5'd3:  holds = y == 16'd0;
      5'd4:  holds = y != 16'd0;
      5'd5:  holds = x != y;
      5'd6:  holds = in[idx];
      5'd7:  holds = !in[idx];
      5'd8:  holds = osr_bits == 6'd0;
      5'd9:  holds = osr_bits != 6'd0;
      5'd10: holds = z;
      5'd11: holds = !z;
      5'd12: holds = c;
      5'd13: holds = !c;
      5'd14: holds = t;
      5'd15: holds = !t;
      5'd16: holds = flags[idx];
      5'd17: holds = !flags[idx];
      5'd18: holds = l_status[idx];
      5'd19: holds = !l_status[idx];
      5'd20: holds = tx_empty;
      5'd21: holds = rx_full;
      default: begin holds = 1'b0; cond_ok = 1'b0; end
    endcase
  end

  // ---- OUT and PULL ------------------------------------------------------
  wire [5:0]  pull_n    = width(pull_sel);
  wire [31:0] pulled    = out_right ? tx_word : tx_word << (6'd32 - pull_n);
  wire        need_pull = autopull && osr_bits == 6'd0;
  wire [31:0] o_from    = need_pull ? pulled : osr;
  wire [5:0]  o_have    = need_pull ? pull_n : osr_bits;
  wire [31:0] o_bits    = (out_right ? o_from : o_from >> (6'd32 - n)) & nmask;
  wire [31:0] o_rest    = out_right ? o_from >> n : o_from << n;
  wire [5:0]  o_left    = (o_have > n) ? o_have - n : 6'd0;
  wire [7:0]  o_mask    = rotl8(nmask[7:0], out_base);
  wire [7:0]  o_pins    = rotl8(o_bits[7:0], out_base);

  // ---- IN and PUSH -------------------------------------------------------
  reg [31:0] i_src;
  always @*
    case (ins[17:15])
      3'd0: i_src = {24'd0, rotr8(in, in_base)};
      3'd1: i_src = {16'd0, x};
      3'd2: i_src = {16'd0, y};
      3'd3: i_src = 32'd0;
      3'd4: i_src = l_rx;
      3'd5: i_src = l_crc;
      3'd6: i_src = osr;
      default: i_src = cycles;
    endcase
  wire [31:0] i_isr  = in_right ? (isr >> n) | ((i_src & nmask) << (6'd32 - n))
                                : (isr << n) | (i_src & nmask);
  wire [6:0]  i_sum  = {1'b0, isr_bits} + {1'b0, n};
  wire [5:0]  i_bits = (i_sum > 7'd32) ? 6'd32 : i_sum[5:0];
  wire        need_push = autopush && i_bits >= width(push_sel);

  // ---- MOV ---------------------------------------------------------------
  reg [31:0] m_src;
  reg        m_ok;
  always @* begin
    m_ok = ins[9:8] != 2'd3 && ins[17:14] <= 4'd8;
    case (ins[13:10])
      4'd0: m_src = {24'd0, in};
      4'd1: m_src = {16'd0, x};
      4'd2: m_src = {16'd0, y};
      4'd3: m_src = 32'd0;
      4'd4: m_src = isr;
      4'd5: m_src = osr;
      4'd6: m_src = {16'd0, flags, 2'd0, rx_full, tx_empty,
                     osr_bits == 6'd0, t, c, z};
      4'd7: m_src = cycles;
      4'd8: m_src = {24'd0, l_status};
      default: begin m_src = 32'd0; m_ok = 1'b0; end
    endcase
  end
  // R13: fit the source to the destination width, then invert or reverse.
  wire m_inv = ins[9:8] == 2'd1, m_rev = ins[9:8] == 2'd2;
  wire [31:0] m32 = m_inv ? ~m_src       : m_rev ? rev32(m_src)       : m_src;
  wire [15:0] m16 = m_inv ? ~m_src[15:0] : m_rev ? rev16(m_src[15:0]) : m_src[15:0];
  wire [9:0]  m10 = m_inv ? ~m_src[9:0]  : m_rev ? rev10(m_src[9:0])  : m_src[9:0];
  wire [7:0]  m8  = m_inv ? ~m_src[7:0]  : m_rev ? rev8(m_src[7:0])   : m_src[7:0];
  wire        m1  = m_inv ? ~m_src[0]    : m_src[0];

  // ---- ALU (section 4.4, R13) --------------------------------------------
  wire [15:0] a = ins[17] ? y : x;
  wire [15:0] b = !ins[16] ? imm : ins[0] ? y : x;
  reg [15:0] r;
  reg        r_c;
  integer    k;
  always @* begin
    r = 16'd0;
    r_c = c;
    case (op)
      5'd16: {r_c, r} = {1'b0, a} + {1'b0, b};
      5'd17, 5'd23: begin r = a - b; r_c = a >= b; end
      5'd18: r = a & b;
      5'd19: r = a | b;
      5'd20: r = a ^ b;
      5'd21: begin
        r = a << b[4:0];
        // The last bit shifted out: bit 16 - n for n from 1 to 16.
        if (b[4:0] != 5'd0) begin
          r_c = 1'b0;
          for (k = 1; k <= 16; k = k + 1) if (b[4:0] == k) r_c = a[16 - k];
        end
      end
      5'd22: begin
        r = a >> b[4:0];
        if (b[4:0] != 5'd0) begin
          r_c = 1'b0;
          for (k = 1; k <= 16; k = k + 1) if (b[4:0] == k) r_c = a[k - 1];
        end
      end
      default: ;
    endcase
  end

  // ---- WAIT (section 4.3) ------------------------------------------------
  wire [2:0]  w_idx = ins[2:0];
  wire        w_pol = ins[16];
  wire        w_ok  = ins[15:12] <= 4'd5;
  // The counters as this evaluation sees them: loaded at issue.
  wire [15:0] w_t   = stalled ? wt : tmo;
  wire [15:0] w_x   = stalled ? wx : x;
  reg w_cond;
  always @*
    case (ins[15:12])
      4'd0: w_cond = in[w_idx] == w_pol;
      4'd1: w_cond = in[w_idx] == w_pol && prev[w_idx] != w_pol;
      4'd2: w_cond = ((in & x[15:8]) == x[7:0]) == w_pol;
      4'd3: w_cond = flags[w_idx] == w_pol;
      4'd4: w_cond = l_status[w_idx] == w_pol;
      default: w_cond = w_x == 16'd0;
    endcase
  wire w_expire = ins[17] && !w_cond && w_t == 16'd0;

  // ---- LD and ST (section 4.7) -------------------------------------------
  wire [2:0]  ls_reg  = ins[17:15];
  wire [1:0]  ls_base = ins[14:13];
  wire        ls_inc  = ins[12];
  wire [9:0]  ls_addr = (ls_base == 2'd1 ? x[9:0] :
                         ls_base == 2'd2 ? y[9:0] : 10'd0) + addr;
  reg [31:0] st_val;
  always @*
    case (ls_reg)
      3'd0: st_val = {16'd0, x};
      3'd1: st_val = {16'd0, y};
      3'd2: st_val = {y, x};
      3'd3: st_val = osr;
      3'd4: st_val = isr;
      3'd5: st_val = {24'd0, rotr8(in, in_base)};
      default: st_val = cycles;
    endcase

  // ---- one slot ----------------------------------------------------------
  reg fault, stall, halt;
  reg [2:0] fault_run;
  reg [7:0] w_pins, w_oes;     // the instruction's own pin writes
  reg       moved;             // the instruction wrote PC itself
  always @* begin
    n_run = run; n_pc = pc; n_x = x; n_y = y;
    n_osr = osr; n_osr_bits = osr_bits; n_isr = isr; n_isr_bits = isr_bits;
    n_z = z; n_c = c; n_t = t;
    n_depth = depth; n_stk0 = stk0; n_stk1 = stk1;
    n_tmo = tmo; n_lsel = lsel; n_pins = pins; n_oes = oes; n_prev = prev;
    n_acc = acc; n_left = left; n_stalled = stalled; n_wt = wt; n_wx = wx;
    n_busy = busy; n_hold = hold;
    fx_started = 0; fx_pull = 0; fx_push = 0; fx_word = isr; fx_overflow = 0;
    fx_set = 0; fx_clr = 0; fx_irq = 0; fx_irq_code = ins[7:0];
    fx_mem = 0; fx_mem_we = 0; fx_mem_addr = ls_addr; fx_mem_data = st_val;
    fx_l_send = 0; fx_l_take = 0; fx_l_n = n; fx_l_data = o_bits;
    fx_l_mode = 0; fx_l_crc_tx = 0; fx_l_crc_rx = 0; fx_l_preset = ins[2];
    fx_l_emit = 0; fx_l_line = 0; fx_l_arm = 0;
    tr_tick = 0; tr_issue = 0; tr_retire = 0; evald = 0;
    fault = 0; stall = 0; halt = 0; fault_run = ILLEGAL;
    w_pins = pins; w_oes = oes; moved = 0;

    if (c_start) begin
      // R11, R15, R17, R22: the reset state, but pins and enables stay.
      n_run = RUNNING; n_pc = entry; n_x = 0; n_y = 0;
      n_osr = 0; n_osr_bits = 0; n_isr = 0; n_isr_bits = 0;
      n_z = 0; n_c = 0; n_t = 0; n_depth = 0; n_tmo = 0; n_lsel = 0;
      n_prev = 0; n_acc = 0; n_left = 0; n_stalled = 0; n_busy = 0;
      fx_started = 1;
    end else if (c_stop) begin
      n_run = STOPPED;                        // R16: all else frozen
    end else if (c_resume) begin
      n_run = RUNNING; n_acc = 0;             // R11, R20
    end else if (run == RUNNING) begin
      if (!due) n_acc = acc - 24'h100;
      else begin
        tr_tick = 1;
        n_acc = acc + div_eff - 24'h100;
        n_prev = in;                          // R1: every tick
        if (left != 5'd0) n_left = left - 5'd1;
        else begin
          evald = 1;
          case (op)
            5'd0: ;                                             // NOP
            5'd1, 5'd2, 5'd3: begin                             // JMP CALL RET
              if (!cond_ok) fault = 1;
              else if (holds && op == 5'd2 && depth == 2'd2) begin
                fault = 1; fault_run = STACK;
              end else if (holds && op == 5'd3 && depth == 2'd0) begin
                fault = 1; fault_run = STACK;
              end else begin
                if (cond == 5'd2) n_x = x - 16'd1;
                if (cond == 5'd4) n_y = y - 16'd1;
                if (holds) begin
                  moved = 1;
                  if (op == 5'd3) begin
                    n_pc = depth == 2'd2 ? stk1 : stk0;
                    n_depth = depth - 2'd1;
                  end else n_pc = addr;
                  if (op == 5'd2) begin
                    if (depth == 2'd0) n_stk0 = pc_adv; else n_stk1 = pc_adv;
                    n_depth = depth + 2'd1;
                  end
                end
              end
            end
            5'd4: begin                                         // WAIT
              if (!w_ok) fault = 1;
              else begin
`ifdef B05
                // The chip clears T on every tick of a timed WAIT. That is
                // the same, unless an ST put the WAIT over an instruction
                // that was stalled: then R21 keeps T (B-05). Kept.
                if (ins[17]) n_t = 0;
`else
                if (ins[17] && !stalled) n_t = 0;
`endif
                if (w_cond || w_expire) begin
                  if (w_expire) n_t = 1;
                  if (ins[15:12] == 4'd3 && ins[3]) begin
                    if (w_pol) fx_clr = 8'd1 << w_idx;
                    else       fx_set = 8'd1 << w_idx;
                  end
                end else begin
                  stall = 1;
                  if (ins[17]) n_wt = w_t - 16'd1;
                  if (ins[15:12] == 4'd5) n_wx = w_x - 16'd1;
                end
              end
            end
            5'd5:                                               // SET
              case (ins[17:16])
                2'd0: w_pins = (pins & ~ins[15:8]) | (ins[7:0] & ins[15:8]);
                2'd1: w_oes  = (oes  & ~ins[15:8]) | (ins[7:0] & ins[15:8]);
                2'd2: n_x = imm;
                2'd3: n_y = imm;
              endcase
            5'd6: begin                                         // OUT
              if ((need_pull && tx_empty) ||
                  (ins[17:15] == 3'd5 && l_room < n)) stall = 1;
              else begin
                fx_pull = need_pull;
                n_osr = o_rest;
                n_osr_bits = o_left;
                case (ins[17:15])
                  3'd0: w_pins = (pins & ~o_mask) | (o_pins & o_mask);
                  3'd1: w_oes  = (oes  & ~o_mask) | (o_pins & o_mask);
                  3'd2: n_x = o_bits[15:0];
                  3'd3: n_y = o_bits[15:0];
                  3'd4: ;
                  3'd5: fx_l_send = 1;
                  3'd6: begin n_pc = o_bits[9:0]; moved = 1; end
                  3'd7: begin n_isr = o_bits; n_isr_bits = n; end
                endcase
              end
            end
            5'd7: begin                                         // IN
              if ((ins[17:15] == 3'd4 && l_count < n) ||
                  (need_push && rx_full)) stall = 1;
              else begin
                fx_l_take = ins[17:15] == 3'd4;
                fx_push = need_push;
                fx_word = i_isr;
                n_isr = need_push ? 32'd0 : i_isr;
                n_isr_bits = need_push ? 6'd0 : i_bits;
              end
            end
            5'd8: begin                                         // MOV
              if (!m_ok) fault = 1;
              else
                case (ins[17:14])
                  4'd0: w_pins = m8;
                  4'd1: w_oes = m8;
                  4'd2: n_x = m16;
                  4'd3: n_y = m16;
                  4'd4: begin n_isr = m32; n_isr_bits = 6'd0; end
                  4'd5: begin n_osr = m32; n_osr_bits = 6'd32; end
                  4'd6: begin n_pc = m10; moved = 1; end
                  4'd7: n_tmo = m16;
                  default: n_lsel = m1;
                endcase
            end
            5'd9: begin                                         // PULL
              if (!tx_empty) begin
                fx_pull = 1; n_osr = pulled; n_osr_bits = pull_n;
              end else if (ins[17]) stall = 1;
              else n_osr_bits = 6'd0;
            end
            5'd10: begin                                        // PUSH
              if (rx_full && ins[17]) stall = 1;
              else begin
                fx_push = !rx_full;
                fx_overflow = rx_full;
                n_isr = 32'd0;
                n_isr_bits = 6'd0;
              end
            end
            5'd11:                                              // LANE
              case (ins[17:15])
                3'd0: n_lsel = ins[0];
                3'd1: fx_l_mode = 1;
                3'd2: begin fx_l_crc_tx = ins[0]; fx_l_crc_rx = ins[1]; end
                3'd3: if (l_emit) fx_l_emit = 1; else stall = 1;
                3'd4: fx_l_line = 1;
                3'd5: fx_l_arm = 1;
                default: fault = 1;
              endcase
            5'd12:                                              // EVT
              case (ins[17:16])
                2'd0: fx_set = ins[7:0];
                2'd1: fx_clr = ins[7:0];
                2'd2: fx_irq = 1;
                2'd3: fault = 1;
              endcase
            5'd13, 5'd14: begin                                 // LD ST
              if (ls_base == 2'd3 || ls_reg == 3'd7 ||
                  (op == 5'd13 && ls_reg == 3'd6)) fault = 1;
              else if (!busy) begin                             // issue tick
                stall = 1;
                fx_mem = 1;
                fx_mem_we = op == 5'd14;
                n_busy = 1;
                n_hold = word;
              end else begin                                    // completion
                n_busy = 0;
                if (ls_inc && ls_base == 2'd1) n_x = x + 16'd1;
                if (ls_inc && ls_base == 2'd2) n_y = y + 16'd1;
                if (op == 5'd13)
                  case (ls_reg)
                    3'd0: n_x = mword[15:0];
                    3'd1: n_y = mword[15:0];
                    3'd2: begin n_x = mword[15:0]; n_y = mword[31:16]; end
                    3'd3: begin n_osr = mword; n_osr_bits = 6'd32; end
                    3'd4: begin n_isr = mword; n_isr_bits = 6'd32; end
                    default: begin n_pc = mword[9:0]; moved = 1; end
                  endcase
              end
            end
            5'd16, 5'd17, 5'd18, 5'd19,
            5'd20, 5'd21, 5'd22, 5'd23: begin                   // ALU
              n_z = r == 16'd0;
              n_c = r_c;
              if (op != 5'd23) begin
                if (ins[17]) n_y = r; else n_x = r;
              end
            end
            5'd30: halt = 1;                                    // HALT
            default: fault = 1;                                 // reserved
          endcase

          tr_issue = !stalled;                // faults included (V-23)
          if (fault) begin
            n_run = fault_run;                // R4, R21: nothing else changes
`ifdef B04
            // The chip does not take the input sample on this tick, where R1
            // says every tick (B-04 in docs/ai-log.md). Kept, and named here.
            n_prev = prev;
`endif
          end
          else begin
            // R3: side-set on every evaluated tick, over the own write.
            n_pins = (w_pins & ~ss_mask) | (ss_val & ss_mask);
            n_oes = w_oes;
            if (stall) n_stalled = 1;
            else begin
              n_stalled = 0;
              tr_retire = 1;
              if (halt) n_run = HALTED;       // R4: PC stays on the HALT
              else begin
                n_left = dly;
                if (!moved) n_pc = pc_adv;
              end
            end
          end
        end
      end
    end
  end
endmodule
