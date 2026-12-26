// Two short runs of the engine block in simulation, for deviations.py: the
// places where the proof found that the chip differs from docs/isa.md.
`timescale 1ns/1ps
module tb;
  reg clock = 0, clear = 1;
  always #5 clock = ~clock;
  reg cfg_we = 0;
  reg [1:0] cfg_engine = 0, cfg_addr = 0;
  reg [31:0] cfg_data = 0, tx_data = 0;
  reg [3:0] start = 0, resume = 0, tx_push = 0;
  reg [7:0] pins = 0;
  reg [31:0] mem [0:1023];
  reg [31:0] dout = 0;
  wire men, wen, ren;
  wire [9:0] addr;
  wire [31:0] din, status;
  wire [9:0] pc;
  reg [2:0] what = 0;
  wire [31:0] dbg;
  always @(posedge clock) if (men) begin
    if (wen) mem[addr] <= din;
    if (ren) dout <= mem[addr];
  end
  chameleon_engine_block dut (
    .clock(clock), .clear(clear), .cfg_we(cfg_we), .cfg_engine(cfg_engine),
    .cfg_addr(cfg_addr), .cfg_data(cfg_data), .start(start), .stop(4'd0),
    .resume(resume), .sticky_clear(4'd0), .fifo_clear(4'd0),
    .tx_push(tx_push), .tx_data(tx_data), .rx_pop(4'd0), .pm_we(1'b0),
    .pm_re(1'b0), .pm_addr(10'd0), .pm_data(32'd0), .host_flag_set(8'd0),
    .host_flag_clr(8'd0), .pins_in0(pins), .pins_in1(8'd0), .pins_in2(8'd0),
    .pins_in3(8'd0), .lane0_status(8'd0), .lane0_tx_room(6'd0),
    .lane0_rx_count(6'd0), .lane0_rx_data(32'd0), .lane0_crc(32'd0),
    .lane0_crc_emit_ready(1'b0), .lane1_status(8'd0), .lane1_tx_room(6'd0),
    .lane1_rx_count(6'd0), .lane1_rx_data(32'd0), .lane1_crc(32'd0),
    .lane1_crc_emit_ready(1'b0), .dbg_engine(2'd0), .dbg_reg(what),
    .pmem_dout(dout), .pmem_men(men), .pmem_wen(wen), .pmem_ren(ren),
    .pmem_addr(addr), .pmem_din(din), .dbg_data(dbg));
  integer k;
  task pulse_start(input [3:0] who);
    begin @(negedge clock) start = who; @(negedge clock) start = 0; end
  endtask
  initial begin
    for (k = 0; k < 1024; k = k + 1) mem[k] = 32'h0;
    mem[2] = 32'h08000002;                 // JMP 2: stay here
    repeat (3) @(negedge clock);
    clear = 0;
    if ($test$plusargs("b04")) begin
      mem[1] = 32'hF8000000;               // reserved: halts with ILLEGAL
      pulse_start(4'd1);
      while (dbg[9:0] != 10'd1) @(negedge clock);
      pins = 8'd1;                         // high before the reserved word
      repeat (12) @(negedge clock);
      mem[1] = 32'h20011000;               // WAIT 1 edge 0
      @(negedge clock) resume = 4'd1; @(negedge clock) resume = 0;
      repeat (40) @(negedge clock);
      $display("%0d", dbg[9:0]);           // PC
    end else begin
      mem[0] = 32'h20030000;               // WAIT 1 pin 0 timeout, TMO = 0
      mem[1] = 32'h48020000;               // PULL block: stalls
      mem[16] = 32'h48020000;              // engine 1: PULL block
      mem[17] = 32'h70018001;              //           ST osr, [1]
      mem[18] = 32'hF0000000;              //           HALT
      @(negedge clock) cfg_we = 1; cfg_engine = 1; cfg_addr = 0; cfg_data = 16;
      @(negedge clock) cfg_we = 0;
      pulse_start(4'd3);
      repeat (40) @(negedge clock);
      pins = 8'd1;
      @(negedge clock) tx_push = 4'd2; tx_data = 32'h20030000;
      @(negedge clock) tx_push = 0;
      repeat (60) @(negedge clock);
      what = 3'd5;
      #1 $display("%0d", dbg[6]);          // T
    end
    $finish;
  end
endmodule
