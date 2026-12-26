// A slot changes no private state of the other three engines: shown on the
// reference, and through "same" it holds for the engine block.
// One clock from any state. The host is free, so what the host may change is
// compared only while the host does not touch it.
module isa_apart (
  input  clock, clear,
  input  cfg_we,
  input [1:0] cfg_engine, cfg_addr,
  input [31:0] cfg_data,
  input [3:0] start, stop, resume, sticky_clear, fifo_clear,
  input [3:0] tx_push,
  input [31:0] tx_data,
  input [3:0] rx_pop,
  input  pm_we, pm_re,
  input [9:0] pm_addr,
  input [31:0] pm_data,
  input [7:0] host_flag_set, host_flag_clr,
  input [31:0] pins_in,
  input [31:0] pmem_dout,
  input [7:0] l0_status, l1_status,
  input [5:0] l0_room, l1_room, l0_count, l1_count,
  input [31:0] l0_rx, l1_rx, l0_crc, l1_crc,
  input  l0_emit_ok, l1_emit_ok,
  input [15:0] any_wt, any_wx
);
  wire [1:0] slot;
  wire [11:0] q_run;
  wire [39:0] q_pc;
  wire [63:0] q_x;
  wire [63:0] q_y;
  wire [127:0] q_osr;
  wire [23:0] q_osr_bits;
  wire [127:0] q_isr;
  wire [23:0] q_isr_bits;
  wire [3:0] q_z;
  wire [3:0] q_c;
  wire [3:0] q_t;
  wire [3:0] q_lsel;
  wire [3:0] q_stalled;
  wire [3:0] q_busy;
  wire [7:0] q_depth;
  wire [39:0] q_stk0;
  wire [39:0] q_stk1;
  wire [63:0] q_tmo;
  wire [63:0] q_wt;
  wire [63:0] q_wx;
  wire [3:0] q_wt_ok;
  wire [3:0] q_wx_ok;
  wire [127:0] q_hold;
  wire [31:0] q_pins;
  wire [31:0] q_oes;
  wire [31:0] q_prev;
  wire [95:0] q_acc;
  wire [19:0] q_left;
  wire [3:0] q_irq;
  wire [3:0] q_ovf;
  wire [31:0] q_code;
  wire [7:0] q_txn;
  wire [7:0] q_rxn;
  wire [127:0] q_tx0;
  wire [127:0] q_rx0;
  isa_ref m (
    .slot(slot), .clock(clock), .clear(clear), .cfg_we(cfg_we),
    .cfg_engine(cfg_engine), .cfg_addr(cfg_addr), .cfg_data(cfg_data),
    .start(start), .stop(stop), .resume(resume), .sticky_clear(sticky_clear),
    .fifo_clear(fifo_clear), .tx_push(tx_push), .tx_data(tx_data),
    .rx_pop(rx_pop), .pm_we(pm_we), .pm_re(pm_re), .pm_addr(pm_addr),
    .pm_data(pm_data), .host_flag_set(host_flag_set),
    .host_flag_clr(host_flag_clr), .pins_in(pins_in), .pmem_dout(pmem_dout),
    .l0_status(l0_status), .l1_status(l1_status), .l0_room(l0_room),
    .l1_room(l1_room), .l0_count(l0_count), .l1_count(l1_count),
    .l0_rx(l0_rx), .l1_rx(l1_rx), .l0_crc(l0_crc), .l1_crc(l1_crc),
    .l0_emit_ok(l0_emit_ok), .l1_emit_ok(l1_emit_ok), .any_wt(any_wt),
    .any_wx(any_wx), .q_run(q_run), .q_pc(q_pc), .q_x(q_x), .q_y(q_y),
    .q_osr(q_osr), .q_osr_bits(q_osr_bits), .q_isr(q_isr),
    .q_isr_bits(q_isr_bits), .q_z(q_z), .q_c(q_c), .q_t(q_t), .q_lsel(q_lsel),
    .q_stalled(q_stalled), .q_busy(q_busy), .q_depth(q_depth),
    .q_stk0(q_stk0), .q_stk1(q_stk1), .q_tmo(q_tmo), .q_wt(q_wt), .q_wx(q_wx),
    .q_wt_ok(q_wt_ok), .q_wx_ok(q_wx_ok), .q_hold(q_hold), .q_pins(q_pins),
    .q_oes(q_oes), .q_prev(q_prev), .q_acc(q_acc), .q_left(q_left),
    .q_irq(q_irq), .q_ovf(q_ovf), .q_code(q_code), .q_txn(q_txn),
    .q_rxn(q_rxn), .q_tx0(q_tx0), .q_rx0(q_rx0));
  reg second = 1'b0;
  always @(posedge clock) second <= 1'b1;
  always @* assume (!clear);
  genvar e;
  generate for (e = 0; e < 4; e = e + 1) begin : one
    wire [283:0] mine = {q_run[3*e +: 3],
      q_pc[10*e +: 10],
      q_x[16*e +: 16],
      q_y[16*e +: 16],
      q_osr[32*e +: 32],
      q_osr_bits[6*e +: 6],
      q_isr[32*e +: 32],
      q_isr_bits[6*e +: 6],
      q_z[1*e +: 1],
      q_c[1*e +: 1],
      q_t[1*e +: 1],
      q_lsel[1*e +: 1],
      q_stalled[1*e +: 1],
      q_busy[1*e +: 1],
      q_depth[2*e +: 2],
      q_stk0[10*e +: 10],
      q_stk1[10*e +: 10],
      q_tmo[16*e +: 16],
      q_wt[16*e +: 16],
      q_wx[16*e +: 16],
      q_wt_ok[1*e +: 1],
      q_wx_ok[1*e +: 1],
      q_hold[32*e +: 32],
      q_pins[8*e +: 8],
      q_oes[8*e +: 8],
      q_prev[8*e +: 8],
      q_acc[24*e +: 24],
      q_left[5*e +: 5]};
    wire [9:0] sticky = {q_irq[e], q_ovf[e], q_code[8*e +: 8]};
    wire [35:0] tx = {q_txn[2*e +: 2], q_rxn[2*e +: 2], q_tx0[32*e +: 32]};
    reg [283:0] mine_q;
    reg [9:0] sticky_q;
    reg [35:0] tx_q;
    reg other, quiet;
    always @(posedge clock) begin
      mine_q <= mine; sticky_q <= sticky; tx_q <= tx;
      other <= slot != e;
      quiet <= !sticky_clear[e] && !fifo_clear[e] && !tx_push[e] && !rx_pop[e];
    end
    always @* if (second && other) begin
      assert (mine == mine_q);
      assert (!quiet || (sticky == sticky_q && tx == tx_q));
    end
  end endgenerate
endmodule
