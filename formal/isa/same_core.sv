// The engine block of formal/isa and the engine core of the split chip, side
// by side. The core is the engine block with its two lanes; formal/split proves
// that this core, in its shell, is src/chameleon.v. The block gets the lane
// status that the core's own lanes give (ls0_*, ls1_*). Every output of the
// block must equal the core's. Written by hand from the port list.
module same_core (
  input [1:0] dbg_engine,
  input [2:0] dbg_reg,
  input [31:0] pm_data,
  input [9:0] pm_addr,
  input pm_re,
  input pm_we,
  input [3:0] sticky_clear,
  input [31:0] pmem_dout,
  input [1:0] lane_rx_n,
  input [3:0] rx_pop,
  input [7:0] host_flag_set,
  input [7:0] host_flag_clr,
  input [31:0] tx_data,
  input [3:0] tx_push,
  input [3:0] fifo_clear,
  input [3:0] lcfg_addr,
  input lcfg_lane,
  input lcfg_we,
  input [31:0] lcfg_data,
  input [1:0] lane_rx_p,
  input [31:0] cfg_data,
  input [1:0] cfg_addr,
  input [1:0] cfg_engine,
  input cfg_we,
  input [7:0] pins_in3,
  input [7:0] pins_in2,
  input [7:0] pins_in1,
  input [7:0] pins_in0,
  input [3:0] resume,
  input [3:0] stop,
  input [3:0] start,
  input clear,
  input clock,
  input [31:0] lane0_crc,
  input lane0_crc_emit_ready,
  input [5:0] lane0_rx_count,
  input [31:0] lane0_rx_data,
  input [7:0] lane0_status,
  input [5:0] lane0_tx_room,
  input [31:0] lane1_crc,
  input lane1_crc_emit_ready,
  input [5:0] lane1_rx_count,
  input [31:0] lane1_rx_data,
  input [7:0] lane1_status,
  input [5:0] lane1_tx_room
);
  wire ls0_crc_emit_ready;
  wire [5:0] ls0_rx_count;
  wire [5:0] ls0_tx_room;
  wire [7:0] ls0_status;
  wire [31:0] ls0_crc;
  wire [31:0] ls0_rx_data;
  wire ls1_crc_emit_ready;
  wire [5:0] ls1_rx_count;
  wire [5:0] ls1_tx_room;
  wire [7:0] ls1_status;
  wire [31:0] ls1_crc;
  wire [31:0] ls1_rx_data;
  wire [7:0] pins_out0_a, pins_out0_b;
  wire [7:0] pins_out1_a, pins_out1_b;
  wire [7:0] pins_out2_a, pins_out2_b;
  wire [7:0] pins_out3_a, pins_out3_b;
  wire [7:0] pins_oe0_a, pins_oe0_b;
  wire [7:0] pins_oe1_a, pins_oe1_b;
  wire [7:0] pins_oe2_a, pins_oe2_b;
  wire [7:0] pins_oe3_a, pins_oe3_b;
  wire [2:0] state0_a, state0_b;
  wire [2:0] state1_a, state1_b;
  wire [2:0] state2_a, state2_b;
  wire [2:0] state3_a, state3_b;
  wire [3:0] irq_a, irq_b;
  wire [7:0] irq_code0_a, irq_code0_b;
  wire [7:0] irq_code1_a, irq_code1_b;
  wire [7:0] irq_code2_a, irq_code2_b;
  wire [7:0] irq_code3_a, irq_code3_b;
  wire [3:0] rx_overflow_a, rx_overflow_b;
  wire [3:0] tx_full_a, tx_full_b;
  wire [3:0] rx_empty_a, rx_empty_b;
  wire [1:0] tx_level0_a, tx_level0_b;
  wire [1:0] tx_level1_a, tx_level1_b;
  wire [1:0] tx_level2_a, tx_level2_b;
  wire [1:0] tx_level3_a, tx_level3_b;
  wire [1:0] rx_level0_a, rx_level0_b;
  wire [1:0] rx_level1_a, rx_level1_b;
  wire [1:0] rx_level2_a, rx_level2_b;
  wire [1:0] rx_level3_a, rx_level3_b;
  wire [31:0] rx_data0_a, rx_data0_b;
  wire [31:0] rx_data1_a, rx_data1_b;
  wire [31:0] rx_data2_a, rx_data2_b;
  wire [31:0] rx_data3_a, rx_data3_b;
  wire [7:0] flags_a, flags_b;
  wire [31:0] cycles_a, cycles_b;
  wire [31:0] cfg_rdata_a, cfg_rdata_b;
  wire pm_ack_a, pm_ack_b;
  wire [31:0] pm_rdata_a, pm_rdata_b;
  wire pmem_men_a, pmem_men_b;
  wire pmem_wen_a, pmem_wen_b;
  wire pmem_ren_a, pmem_ren_b;
  wire [9:0] pmem_addr_a, pmem_addr_b;
  wire [31:0] pmem_din_a, pmem_din_b;
  wire lc_lane_a, lc_lane_b;
  wire lc_tx_push_a, lc_tx_push_b;
  wire [5:0] lc_tx_n_a, lc_tx_n_b;
  wire [31:0] lc_tx_data_a, lc_tx_data_b;
  wire lc_rx_take_a, lc_rx_take_b;
  wire [5:0] lc_rx_n_a, lc_rx_n_b;
  wire lc_mode_we_a, lc_mode_we_b;
  wire [14:0] lc_mode_a, lc_mode_b;
  wire [2:0] lc_crc_reset_a, lc_crc_reset_b;
  wire lc_crc_emit_a, lc_crc_emit_b;
  wire lc_line_we_a, lc_line_we_b;
  wire [1:0] lc_line_a, lc_line_b;
  wire lc_rx_arm_a, lc_rx_arm_b;
  wire [31:0] dbg_data_a, dbg_data_b;
  wire trace_tick_a, trace_tick_b;
  wire trace_issue_a, trace_issue_b;
  wire trace_retire_a, trace_retire_b;
  wire [1:0] trace_engine_a, trace_engine_b;
  wire [9:0] trace_pc_a, trace_pc_b;
  wire [31:0] slot_cfg_a, slot_cfg_b;
  wire [31:0] slot_dbg_a, slot_dbg_b;
  wire [31:0] slot_rx_a, slot_rx_b;
  chameleon_engine_core core (
    .dbg_engine(dbg_engine),
    .dbg_reg(dbg_reg),
    .pm_data(pm_data),
    .pm_addr(pm_addr),
    .pm_re(pm_re),
    .pm_we(pm_we),
    .sticky_clear(sticky_clear),
    .pmem_dout(pmem_dout),
    .lane_rx_n(lane_rx_n),
    .rx_pop(rx_pop),
    .host_flag_set(host_flag_set),
    .host_flag_clr(host_flag_clr),
    .tx_data(tx_data),
    .tx_push(tx_push),
    .fifo_clear(fifo_clear),
    .lcfg_addr(lcfg_addr),
    .lcfg_lane(lcfg_lane),
    .lcfg_we(lcfg_we),
    .lcfg_data(lcfg_data),
    .lane_rx_p(lane_rx_p),
    .cfg_data(cfg_data),
    .cfg_addr(cfg_addr),
    .cfg_engine(cfg_engine),
    .cfg_we(cfg_we),
    .pins_in3(pins_in3),
    .pins_in2(pins_in2),
    .pins_in1(pins_in1),
    .pins_in0(pins_in0),
    .resume(resume),
    .stop(stop),
    .start(start),
    .clear(clear),
    .clock(clock),
    .lane0_crc(lane0_crc),
    .lane0_crc_emit_ready(lane0_crc_emit_ready),
    .lane0_rx_count(lane0_rx_count),
    .lane0_rx_data(lane0_rx_data),
    .lane0_status(lane0_status),
    .lane0_tx_room(lane0_tx_room),
    .lane1_crc(lane1_crc),
    .lane1_crc_emit_ready(lane1_crc_emit_ready),
    .lane1_rx_count(lane1_rx_count),
    .lane1_rx_data(lane1_rx_data),
    .lane1_status(lane1_status),
    .lane1_tx_room(lane1_tx_room),
    .ls1_crc_emit_ready(ls1_crc_emit_ready),
    .ls0_crc_emit_ready(ls0_crc_emit_ready),
    .ls1_rx_count(ls1_rx_count),
    .ls0_rx_count(ls0_rx_count),
    .ls1_tx_room(ls1_tx_room),
    .ls0_tx_room(ls0_tx_room),
    .ls1_status(ls1_status),
    .ls0_status(ls0_status),
    .ls1_crc(ls1_crc),
    .ls0_crc(ls0_crc),
    .ls1_rx_data(ls1_rx_data),
    .ls0_rx_data(ls0_rx_data),
    .pins_out0(pins_out0_a),
    .pins_out1(pins_out1_a),
    .pins_out2(pins_out2_a),
    .pins_out3(pins_out3_a),
    .pins_oe0(pins_oe0_a),
    .pins_oe1(pins_oe1_a),
    .pins_oe2(pins_oe2_a),
    .pins_oe3(pins_oe3_a),
    .state0(state0_a),
    .state1(state1_a),
    .state2(state2_a),
    .state3(state3_a),
    .irq(irq_a),
    .irq_code0(irq_code0_a),
    .irq_code1(irq_code1_a),
    .irq_code2(irq_code2_a),
    .irq_code3(irq_code3_a),
    .rx_overflow(rx_overflow_a),
    .tx_full(tx_full_a),
    .rx_empty(rx_empty_a),
    .tx_level0(tx_level0_a),
    .tx_level1(tx_level1_a),
    .tx_level2(tx_level2_a),
    .tx_level3(tx_level3_a),
    .rx_level0(rx_level0_a),
    .rx_level1(rx_level1_a),
    .rx_level2(rx_level2_a),
    .rx_level3(rx_level3_a),
    .rx_data0(rx_data0_a),
    .rx_data1(rx_data1_a),
    .rx_data2(rx_data2_a),
    .rx_data3(rx_data3_a),
    .flags(flags_a),
    .cycles(cycles_a),
    .cfg_rdata(cfg_rdata_a),
    .pm_ack(pm_ack_a),
    .pm_rdata(pm_rdata_a),
    .pmem_men(pmem_men_a),
    .pmem_wen(pmem_wen_a),
    .pmem_ren(pmem_ren_a),
    .pmem_addr(pmem_addr_a),
    .pmem_din(pmem_din_a),
    .lc_lane(lc_lane_a),
    .lc_tx_push(lc_tx_push_a),
    .lc_tx_n(lc_tx_n_a),
    .lc_tx_data(lc_tx_data_a),
    .lc_rx_take(lc_rx_take_a),
    .lc_rx_n(lc_rx_n_a),
    .lc_mode_we(lc_mode_we_a),
    .lc_mode(lc_mode_a),
    .lc_crc_reset(lc_crc_reset_a),
    .lc_crc_emit(lc_crc_emit_a),
    .lc_line_we(lc_line_we_a),
    .lc_line(lc_line_a),
    .lc_rx_arm(lc_rx_arm_a),
    .dbg_data(dbg_data_a),
    .trace_tick(trace_tick_a),
    .trace_issue(trace_issue_a),
    .trace_retire(trace_retire_a),
    .trace_engine(trace_engine_a),
    .trace_pc(trace_pc_a),
    .slot_cfg(slot_cfg_a),
    .slot_dbg(slot_dbg_a),
    .slot_rx(slot_rx_a));
  chameleon_engine_block block (
    .dbg_engine(dbg_engine),
    .dbg_reg(dbg_reg),
    .pm_data(pm_data),
    .pm_addr(pm_addr),
    .pm_re(pm_re),
    .pm_we(pm_we),
    .sticky_clear(sticky_clear),
    .lane1_crc_emit_ready(ls1_crc_emit_ready),
    .lane0_crc_emit_ready(ls0_crc_emit_ready),
    .lane1_rx_count(ls1_rx_count),
    .lane0_rx_count(ls0_rx_count),
    .lane1_tx_room(ls1_tx_room),
    .lane0_tx_room(ls0_tx_room),
    .pmem_dout(pmem_dout),
    .lane1_status(ls1_status),
    .lane0_status(ls0_status),
    .rx_pop(rx_pop),
    .host_flag_set(host_flag_set),
    .host_flag_clr(host_flag_clr),
    .tx_data(tx_data),
    .tx_push(tx_push),
    .fifo_clear(fifo_clear),
    .lane1_crc(ls1_crc),
    .lane0_crc(ls0_crc),
    .lane1_rx_data(ls1_rx_data),
    .lane0_rx_data(ls0_rx_data),
    .cfg_data(cfg_data),
    .cfg_addr(cfg_addr),
    .cfg_engine(cfg_engine),
    .cfg_we(cfg_we),
    .pins_in3(pins_in3),
    .pins_in2(pins_in2),
    .pins_in1(pins_in1),
    .pins_in0(pins_in0),
    .resume(resume),
    .stop(stop),
    .start(start),
    .clear(clear),
    .clock(clock),
    .pins_out0(pins_out0_b),
    .pins_out1(pins_out1_b),
    .pins_out2(pins_out2_b),
    .pins_out3(pins_out3_b),
    .pins_oe0(pins_oe0_b),
    .pins_oe1(pins_oe1_b),
    .pins_oe2(pins_oe2_b),
    .pins_oe3(pins_oe3_b),
    .state0(state0_b),
    .state1(state1_b),
    .state2(state2_b),
    .state3(state3_b),
    .irq(irq_b),
    .irq_code0(irq_code0_b),
    .irq_code1(irq_code1_b),
    .irq_code2(irq_code2_b),
    .irq_code3(irq_code3_b),
    .rx_overflow(rx_overflow_b),
    .tx_full(tx_full_b),
    .rx_empty(rx_empty_b),
    .tx_level0(tx_level0_b),
    .tx_level1(tx_level1_b),
    .tx_level2(tx_level2_b),
    .tx_level3(tx_level3_b),
    .rx_level0(rx_level0_b),
    .rx_level1(rx_level1_b),
    .rx_level2(rx_level2_b),
    .rx_level3(rx_level3_b),
    .rx_data0(rx_data0_b),
    .rx_data1(rx_data1_b),
    .rx_data2(rx_data2_b),
    .rx_data3(rx_data3_b),
    .flags(flags_b),
    .cycles(cycles_b),
    .cfg_rdata(cfg_rdata_b),
    .pm_ack(pm_ack_b),
    .pm_rdata(pm_rdata_b),
    .pmem_men(pmem_men_b),
    .pmem_wen(pmem_wen_b),
    .pmem_ren(pmem_ren_b),
    .pmem_addr(pmem_addr_b),
    .pmem_din(pmem_din_b),
    .lc_lane(lc_lane_b),
    .lc_tx_push(lc_tx_push_b),
    .lc_tx_n(lc_tx_n_b),
    .lc_tx_data(lc_tx_data_b),
    .lc_rx_take(lc_rx_take_b),
    .lc_rx_n(lc_rx_n_b),
    .lc_mode_we(lc_mode_we_b),
    .lc_mode(lc_mode_b),
    .lc_crc_reset(lc_crc_reset_b),
    .lc_crc_emit(lc_crc_emit_b),
    .lc_line_we(lc_line_we_b),
    .lc_line(lc_line_b),
    .lc_rx_arm(lc_rx_arm_b),
    .dbg_data(dbg_data_b),
    .trace_tick(trace_tick_b),
    .trace_issue(trace_issue_b),
    .trace_retire(trace_retire_b),
    .trace_engine(trace_engine_b),
    .trace_pc(trace_pc_b),
    .slot_cfg(slot_cfg_b),
    .slot_dbg(slot_dbg_b),
    .slot_rx(slot_rx_b));
  always @* begin
    assert (pins_out0_a == pins_out0_b);
    assert (pins_out1_a == pins_out1_b);
    assert (pins_out2_a == pins_out2_b);
    assert (pins_out3_a == pins_out3_b);
    assert (pins_oe0_a == pins_oe0_b);
    assert (pins_oe1_a == pins_oe1_b);
    assert (pins_oe2_a == pins_oe2_b);
    assert (pins_oe3_a == pins_oe3_b);
    assert (state0_a == state0_b);
    assert (state1_a == state1_b);
    assert (state2_a == state2_b);
    assert (state3_a == state3_b);
    assert (irq_a == irq_b);
    assert (irq_code0_a == irq_code0_b);
    assert (irq_code1_a == irq_code1_b);
    assert (irq_code2_a == irq_code2_b);
    assert (irq_code3_a == irq_code3_b);
    assert (rx_overflow_a == rx_overflow_b);
    assert (tx_full_a == tx_full_b);
    assert (rx_empty_a == rx_empty_b);
    assert (tx_level0_a == tx_level0_b);
    assert (tx_level1_a == tx_level1_b);
    assert (tx_level2_a == tx_level2_b);
    assert (tx_level3_a == tx_level3_b);
    assert (rx_level0_a == rx_level0_b);
    assert (rx_level1_a == rx_level1_b);
    assert (rx_level2_a == rx_level2_b);
    assert (rx_level3_a == rx_level3_b);
    assert (rx_data0_a == rx_data0_b);
    assert (rx_data1_a == rx_data1_b);
    assert (rx_data2_a == rx_data2_b);
    assert (rx_data3_a == rx_data3_b);
    assert (flags_a == flags_b);
    assert (cycles_a == cycles_b);
    assert (cfg_rdata_a == cfg_rdata_b);
    assert (pm_ack_a == pm_ack_b);
    assert (pm_rdata_a == pm_rdata_b);
    assert (pmem_men_a == pmem_men_b);
    assert (pmem_wen_a == pmem_wen_b);
    assert (pmem_ren_a == pmem_ren_b);
    assert (pmem_addr_a == pmem_addr_b);
    assert (pmem_din_a == pmem_din_b);
    assert (lc_lane_a == lc_lane_b);
    assert (lc_tx_push_a == lc_tx_push_b);
    assert (lc_tx_n_a == lc_tx_n_b);
    assert (lc_tx_data_a == lc_tx_data_b);
    assert (lc_rx_take_a == lc_rx_take_b);
    assert (lc_rx_n_a == lc_rx_n_b);
    assert (lc_mode_we_a == lc_mode_we_b);
    assert (lc_mode_a == lc_mode_b);
    assert (lc_crc_reset_a == lc_crc_reset_b);
    assert (lc_crc_emit_a == lc_crc_emit_b);
    assert (lc_line_we_a == lc_line_we_b);
    assert (lc_line_a == lc_line_b);
    assert (lc_rx_arm_a == lc_rx_arm_b);
    assert (dbg_data_a == dbg_data_b);
    assert (trace_tick_a == trace_tick_b);
    assert (trace_issue_a == trace_issue_b);
    assert (trace_retire_a == trace_retire_b);
    assert (trace_engine_a == trace_engine_b);
    assert (trace_pc_a == trace_pc_b);
    assert (slot_cfg_a == slot_cfg_b);
    assert (slot_dbg_a == slot_dbg_b);
    assert (slot_rx_a == slot_rx_b);
  end
endmodule
