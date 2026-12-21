// Lockstep testbench: the RTL engine core (engine block plus the two lanes)
// and a behavioral program SRAM. Same harness as lockstep_tb.v.
//
// Written by the verification agent from the engine block's port list only
// (names and widths; see docs/ai-log.md for this exception to D6). The SRAM
// follows the IHP single-port macro convention: active-high enables, write
// and registered read on the rising edge (V-22, provisional).
`default_nettype none
`timescale 1ns / 1ps

module lockstep_core_tb;
  reg clock = 0;
  reg clear = 1;

  // Host side.
  reg  [3:0]  start = 0, stop = 0, resume = 0;
  reg  [1:0]  cfg_engine = 0, cfg_addr = 0;
  reg         cfg_we = 0;
  reg  [31:0] cfg_data = 0;
  reg  [31:0] tx_data = 0;
  reg  [3:0]  tx_push = 0, rx_pop = 0, fifo_clear = 0, sticky_clear = 0;
  reg  [31:0] pm_data = 0;
  reg  [9:0]  pm_addr = 0;
  reg         pm_we = 0;
  reg         pm_re = 0;
  // Host flag writes (driven by the harness since 2026-12-21).
  reg  [7:0]  host_flag_set = 0, host_flag_clr = 0;
  reg  [1:0]  dbg_engine = 0;
  reg  [2:0]  dbg_reg = 0;
  reg  [7:0]  pins_in0 = 0, pins_in1 = 0, pins_in2 = 0, pins_in3 = 0;

  // Lane status inputs: driven by the harness from the model's lanes.
  reg  [7:0]  lane0_status = 0, lane1_status = 0;
  reg  [5:0]  lane0_tx_room = 0, lane1_tx_room = 0;
  reg  [5:0]  lane0_rx_count = 0, lane1_rx_count = 0;
  reg  [31:0] lane0_rx_data = 0, lane1_rx_data = 0;
  reg  [31:0] lane0_crc = 0, lane1_crc = 0;
  reg         lane0_crc_emit_ready = 0, lane1_crc_emit_ready = 0;

  wire [7:0]  pins_out0, pins_out1, pins_out2, pins_out3;
  wire [7:0]  pins_oe0, pins_oe1, pins_oe2, pins_oe3;
  wire [2:0]  state0, state1, state2, state3;
  wire [3:0]  irq, rx_overflow, tx_full, rx_empty;
  wire [7:0]  irq_code0, irq_code1, irq_code2, irq_code3;
  wire [31:0] rx_data0, rx_data1, rx_data2, rx_data3;
  wire [7:0]  flags;
  wire        pm_ack;
  wire [31:0] pm_rdata, cycles, cfg_rdata;
  wire [1:0]  tx_level0, tx_level1, tx_level2, tx_level3;
  wire [1:0]  rx_level0, rx_level1, rx_level2, rx_level3;
  wire [31:0] dbg_data;
  wire        trace_tick, trace_issue, trace_retire;
  wire [1:0]  trace_engine;
  wire [9:0]  trace_pc;
  // Lane config and lines (engine core only).
  reg         lcfg_we = 0, lcfg_lane = 0;
  reg  [3:0]  lcfg_addr = 0;
  reg  [31:0] lcfg_data = 0;
  reg  [1:0]  lane_rx_p = 0, lane_rx_n = 0;
  wire [1:0]  lane_tx_p, lane_tx_n, lane_tx_oe;
  wire [7:0]  ls0_status, ls1_status;
  wire [5:0]  ls0_tx_room, ls1_tx_room, ls0_rx_count, ls1_rx_count;
  wire [31:0] ls0_rx_data, ls1_rx_data, ls0_crc, ls1_crc;
  wire        ls0_crc_emit_ready, ls1_crc_emit_ready;
  // Slot views for the host interface (2026-12-19), checked in hw/test.
  wire [31:0] slot_cfg, slot_dbg, slot_rx;
  wire        lc_lane, lc_tx_push, lc_rx_take, lc_mode_we, lc_crc_emit;
  wire        lc_line_we, lc_rx_arm;
  wire [5:0]  lc_tx_n, lc_rx_n;
  wire [31:0] lc_tx_data;
  wire [14:0] lc_mode;
  wire [2:0]  lc_crc_reset;
  wire [1:0]  lc_line;

  // Program SRAM, 1024 x 32.
  wire        pmem_men, pmem_wen, pmem_ren;
  wire [9:0]  pmem_addr;
  wire [31:0] pmem_din;
  reg  [31:0] pmem_dout = 0;
  reg  [31:0] mem [0:1023];
  integer i;
  initial for (i = 0; i < 1024; i = i + 1) mem[i] = 0;
  always @(posedge clock) begin
    if (clear) begin
      // The model starts from an all-zero memory; match it on every reset.
      for (i = 0; i < 1024; i = i + 1) mem[i] <= 0;
      pmem_dout <= 0;
    end else if (pmem_men) begin
      if (pmem_wen) mem[pmem_addr] <= pmem_din;
      if (pmem_ren) pmem_dout <= mem[pmem_addr];
    end
  end

  chameleon_engine_core dut (.*);
endmodule
