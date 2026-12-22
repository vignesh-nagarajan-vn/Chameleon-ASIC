// Formal properties of the pin crossbar (PLAN section 7), from the spec
// only: architecture.md section 5 and 5.1, host-interface.md section 3.4.
// The design is the generated chameleon_crossbar; only its ports are known
// (ai-log, notes on independence).
//
// One wrapper, several checks, picked by a define from crossbar.sby:
//
//   REGS    register readback against a shadow of the writes, with the
//           reset values of 3.4, unused bits 0 and unmapped offsets 0.
//           Free writes to every offset.
//   OUT     every output pin (uo and uio, value and output enable) equals
//           the source the shadow registers select, with inv, od and
//           oe_src, exactly one clock after the source and the route are
//           present at the crossbar ports.
//   IN      every engine input and lane input equals the selected pad
//           through 2 synchronizer flops, the glitch filter rule and one
//           register (3 clocks, plus N with a filter of N clocks, V-13).
//   RESET   with no host write and the engines' output enables at their
//           reset value 0: no bidirectional pin drives, and the routes are
//           the reset map of 5.1.
//   COVER   reachability of each source class, open drain driving low,
//           each filter length passing a change, and a host read.
//
// OUT, IN and COVER share one environment: free sources, pads and host
// writes, except that the filter registers (XF_UI, XF_UIO) are written
// only in the first clock after reset. The spec does not say what a
// filter does when its length changes while it counts (assumption A4).
//
// Assumptions about the spec (listed in docs/ai-log.md):
//   A1 The crossbar's `addr` is the word offset in the 0x1100 window, and
//      `rdata` follows `addr` in the same clock (as a combinational read
//      port; found by a probe). A write acts at the end of its clock.
//   A2 Bit i of `lane_value` and `lane_oe` is source code 32 + i (lane 0
//      line_p, lane 0 line_n, lane 1 line_p, lane 1 line_n); `lane_oe`
//      bits 0 and 1 are lane 0's oe, 2 and 3 lane 1's. Bit j of `lane_rx`
//      is the XL field j.
//   A3 The `pads` bit n is input pin number n (0 to 4 ui_in, 5 to 12 uio).
//   A4 Filter registers do not change after the first clock (above). A
//      filter starts with output 0 and no count, like the synchronizer.
//   A5 With od on and the pin released (oe 0), uio_out is not checked;
//      with od off, uio_out is checked only while uio_oe is 1. The pad
//      ignores uio_out while oe is 0.

module crossbar_props (
    input clock,
    input f_we,
    input [4:0] f_addr,
    input [31:0] f_wdata,
    input [12:0] f_pads,
    input [3:0] f_lane_value, f_lane_oe,
    input [7:0] f_po0, f_po1, f_po2, f_po3,
    input [7:0] f_oe0, f_oe1, f_oe2, f_oe3
);
  // ------------------------------------------------------------ the crossbar
  reg clear;
  wire [5:0] uo;
  wire [7:0] uio_out, uio_oe, pins_in0, pins_in1, pins_in2, pins_in3;
  wire [3:0] lane_rx;
  wire [31:0] rdata;
  reg we;
  reg [4:0] addr;
  reg [31:0] wdata;
  reg [7:0] po0, po1, po2, po3, oe0, oe1, oe2, oe3;

  chameleon_crossbar dut (
      .clock(clock), .clear(clear), .we(we), .addr(addr), .wdata(wdata),
      .rdata(rdata), .pads(f_pads), .lane_value(f_lane_value),
      .lane_oe(f_lane_oe),
      .pins_out0(po0), .pins_out1(po1), .pins_out2(po2), .pins_out3(po3),
      .pins_oe0(oe0), .pins_oe1(oe1), .pins_oe2(oe2), .pins_oe3(oe3),
      .uo(uo), .uio_out(uio_out), .uio_oe(uio_oe),
      .pins_in0(pins_in0), .pins_in1(pins_in1), .pins_in2(pins_in2),
      .pins_in3(pins_in3), .lane_rx(lane_rx));

  // Reset in the first clock: flops do not power up at 0.
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) clear = init;

  // Clocks since reset, saturating; t = 0 is the first clock after it.
  reg [4:0] t = 0;
  always @(posedge clock) if (!init && t != 5'h1F) t <= t + 1'b1;

  wire filt_write = f_we && (f_addr == 5'h18 || f_addr == 5'h19);

  always @(*) begin
    we = f_we; addr = f_addr; wdata = f_wdata;
    po0 = f_po0; po1 = f_po1; po2 = f_po2; po3 = f_po3;
    oe0 = f_oe0; oe1 = f_oe1; oe2 = f_oe2; oe3 = f_oe3;
`ifdef RESET
    // No host write; engine output enables at their reset value.
    we = 1'b0;
    oe0 = 8'h00; oe1 = 8'h00; oe2 = 8'h00; oe3 = 8'h00;
`elsif REGS
`else
    if (!init && t != 0) assume (!filt_write);
`endif
  end

  // ------------------------------------------------------- shadow registers
  // host-interface.md 3.4: offsets, fields and reset values.
  reg [6*32-1:0] xo;
  reg [8*32-1:0] xb;
  reg [4*32-1:0] xi;
  reg [31:0] xl, xfu, xfio;
  integer n;
  always @(posedge clock) begin
    if (init) begin
      for (n = 0; n < 6; n = n + 1) xo[n*32 +: 32] <= n;
      for (n = 0; n < 8; n = n + 1) xb[n*32 +: 32] <= 32'h0101 * (8 + n);
      for (n = 0; n < 4; n = n + 1) xi[n*32 +: 32] <= 32'h7654_3210;
      xl <= 32'hFFFF;
      xfu <= 0;
      xfio <= 0;
    end else if (we) begin
      for (n = 0; n < 6; n = n + 1)
        if (addr == n) xo[n*32 +: 32] <= wdata & 32'h0002_003F;
      for (n = 0; n < 8; n = n + 1)
        if (addr == 8 + n) xb[n*32 +: 32] <= wdata & 32'h0003_3F3F;
      for (n = 0; n < 4; n = n + 1)
        if (addr == 16 + n) xi[n*32 +: 32] <= wdata;
      if (addr == 5'h14) xl <= wdata & 32'hFFFF;
      if (addr == 5'h18) xfu <= wdata & 32'h7FFF;
      if (addr == 5'h19) xfio <= wdata & 32'hFF_FFFF;
    end
  end

  reg [31:0] exp_rdata;
  always @(*) begin
    exp_rdata = 0;
    for (n = 0; n < 6; n = n + 1) if (addr == n) exp_rdata = xo[n*32 +: 32];
    for (n = 0; n < 8; n = n + 1) if (addr == 8 + n) exp_rdata = xb[n*32 +: 32];
    for (n = 0; n < 4; n = n + 1) if (addr == 16 + n) exp_rdata = xi[n*32 +: 32];
    if (addr == 5'h14) exp_rdata = xl;
    if (addr == 5'h18) exp_rdata = xfu;
    if (addr == 5'h19) exp_rdata = xfio;
  end

  // ------------------------------------------- reference input path (5.1)
  // Pad, 2 synchronizer flops, glitch filter, then (below) the select and
  // one register. A filter of N clocks takes the synchronized value once it
  // has differed from the filter output for N clocks in a row.
  reg [12:0] sy1 = 0, sy2 = 0, ff = 0;
  reg [13*4-1:0] cnt = 0;        // count of pin i in bits 4i+3:4i
  reg [12:0] filt;
  reg [2:0] fc;
  reg [13*4-1:0] flen;           // filter length of pin i, 0 when off
  integer i;
  always @(*) begin
    for (i = 0; i < 13; i = i + 1) begin
      fc = (i < 5) ? xfu[3*i +: 3] : xfio[3*(i-5) +: 3];
      case (fc)
        3'd1: flen[4*i +: 4] = 4'd1;
        3'd2: flen[4*i +: 4] = 4'd2;
        3'd3: flen[4*i +: 4] = 4'd4;
        3'd4: flen[4*i +: 4] = 4'd8;
        default: flen[4*i +: 4] = 4'd0;     // 0 and 5 to 7: off
      endcase
      filt[i] = (flen[4*i +: 4] != 0) ? ff[i] : sy2[i];
    end
  end
  always @(posedge clock) begin
    if (init) begin
      sy1 <= 0; sy2 <= 0; ff <= 0; cnt <= 0;
    end else begin
      sy1 <= f_pads;
      sy2 <= sy1;
      for (i = 0; i < 13; i = i + 1) begin
        if (flen[4*i +: 4] == 0) begin
          ff[i] <= sy2[i];
          cnt[4*i +: 4] <= 0;
        end else if (sy2[i] != ff[i]) begin
          if (cnt[4*i +: 4] + 4'd1 == flen[4*i +: 4]) begin
            ff[i] <= sy2[i];
            cnt[4*i +: 4] <= 0;
          end else cnt[4*i +: 4] <= cnt[4*i +: 4] + 4'd1;
        end else cnt[4*i +: 4] <= 0;
      end
    end
  end

  // Input select codes 13 to 15 read 0.
  wire [15:0] filt16 = {3'b000, filt};

  // Source space (3.4): 0-31 engine pins, 32-35 lane lines, 40-52
  // passthrough of input pins 0 to 12, 63 constant 1, the rest 0.
  wire [63:0] vsrc = {1'b1, 1'b0, 9'b0, filt, 4'b0, f_lane_value,
                      po3, po2, po1, po0};
  // As oe_src: an engine pin's output enable, a lane's oe, else the same.
  wire [63:0] osrc = {1'b1, 1'b0, 9'b0, filt, 4'b0, f_lane_oe,
                      oe3, oe2, oe1, oe0};

  // Expected outputs one clock later.
  reg [5:0] e_uo, e_uo_q;
  reg [7:0] e_out, e_oe, e_od, e_out_q, e_oe_q, e_od_q;
  reg [31:0] e_pin;              // engine e input k in bit 8e+k
  reg [31:0] e_pin_q;
  reg [3:0] e_lane, e_lane_q;
  reg [31:0] w;
  reg v;
  integer k, e;
  always @(*) begin
    for (k = 0; k < 6; k = k + 1) begin
      w = xo[k*32 +: 32];
      e_uo[k] = vsrc[w[5:0]] ^ w[17];
    end
    for (k = 0; k < 8; k = k + 1) begin
      w = xb[k*32 +: 32];
      v = vsrc[w[5:0]] ^ w[17];
      e_od[k] = w[16];
      if (w[16]) begin
        e_oe[k] = osrc[w[13:8]] && !v;
        e_out[k] = 1'b0;
      end else begin
        e_oe[k] = osrc[w[13:8]];
        e_out[k] = v;
      end
    end
    for (e = 0; e < 4; e = e + 1)
      for (k = 0; k < 8; k = k + 1) begin
        w = xi[e*32 +: 32] >> (4 * k);
        e_pin[8*e + k] = filt16[w[3:0]];
      end
    for (k = 0; k < 4; k = k + 1) begin
      w = xl >> (4 * k);
      e_lane[k] = filt16[w[3:0]];
    end
  end
  always @(posedge clock) begin
    e_uo_q <= e_uo; e_out_q <= e_out; e_oe_q <= e_oe; e_od_q <= e_od;
    e_pin_q <= e_pin;
    e_lane_q <= e_lane;
  end

`ifdef REGS
  // ------------------------------------------------------------ REGS
  always @(*) if (!init) assert (rdata == exp_rdata);
`endif

`ifdef OUT
  // ------------------------------------------------------------ OUT
  always @(*) begin
    if (!init && t != 0) begin
      assert (uo == e_uo_q);
      assert (uio_oe == e_oe_q);
      for (k = 0; k < 8; k = k + 1) if (e_oe_q[k]) assert (uio_out[k] == e_out_q[k]);
      // Open drain never drives high (PLAN 7 property list).
      for (k = 0; k < 8; k = k + 1) if (e_od_q[k] && uio_oe[k]) assert (!uio_out[k]);
    end
  end
`endif

`ifdef IN
  // ------------------------------------------------------------ IN
  always @(*) begin
    if (!init && t != 0) begin
      assert (pins_in0 == e_pin_q[7:0]);
      assert (pins_in1 == e_pin_q[15:8]);
      assert (pins_in2 == e_pin_q[23:16]);
      assert (pins_in3 == e_pin_q[31:24]);
      assert (lane_rx == e_lane_q);
    end
  end
`endif

`ifdef RESET
  // ------------------------------------------------------------ RESET
  // The pads and engine pins of the last three clocks.
  reg [12:0] p1 = 0, p2 = 0, p3 = 0;
  reg [7:0] po0_q = 0, po1_q = 0;
  always @(posedge clock) begin
    p1 <= init ? 13'd0 : f_pads; p2 <= p1; p3 <= p2;
    po0_q <= po0; po1_q <= po1;
  end
  always @(*) begin
    // No bidirectional pin drives after reset, in any clock.
    assert (uio_oe == 8'h00);
    if (!init && t != 0) begin
      // uo_out[5:0] is engine 0 pins 5 to 0; uio is engine 1 pins 7 to 0.
      assert (uo == po0_q[5:0]);
      assert (uio_out == po1_q);
    end
    if (!init && t >= 2) begin
      // Every engine sees ui_in[4:0] on inputs 4 to 0 and uio[2:0] on
      // inputs 7 to 5, 3 clocks late with the filters off.
      assert (pins_in0 == p3[7:0]);
      assert (pins_in1 == p3[7:0]);
      assert (pins_in2 == p3[7:0]);
      assert (pins_in3 == p3[7:0]);
      // Lane inputs read 0 until the host picks pins (XL = 0xFFFF).
      assert (lane_rx == 4'd0);
    end
  end
`endif

`ifdef COVER
  // ------------------------------------------------------------ COVER
  // Route of the bidirectional pin 0 and output pin 0 one clock ago.
  reg [31:0] xb0_q, xo0_q, xo1_q, xi0_q;
  reg [2:0] fc0_q;
  reg pin0_q;
  always @(posedge clock) begin
    xb0_q <= xb[31:0]; xo0_q <= xo[31:0]; xo1_q <= xo[63:32];
    xi0_q <= xi[31:0]; fc0_q <= xfu[2:0]; pin0_q <= pins_in0[0];
  end
  wire live = !init && t != 0;
  wire [5:0] s0 = xo0_q[5:0];
  always @(*) begin
    if (live) begin
      // Each source class drives a 1 to an output pin.
      cover (s0 < 32 && uo[0] && !xo0_q[17]);
      cover (s0 >= 32 && s0 <= 35 && uo[0] && !xo0_q[17]);
      cover (s0 >= 40 && s0 <= 52 && uo[0] && !xo0_q[17]);
      cover (s0 == 63 && uo[0] && !xo0_q[17]);
      cover (s0 == 62 && uo[0] && xo0_q[17]);
      cover (((s0 >= 36 && s0 <= 39) || (s0 >= 53 && s0 <= 61))
             && uo[0] && xo0_q[17]);
      // A bidirectional pin driven by an engine, by a lane, and open drain
      // pulling low.
      cover (xb0_q[13:8] < 32 && uio_oe[0] && uio_out[0] && !xb0_q[16]);
      cover (xb0_q[13:8] >= 32 && xb0_q[13:8] <= 35 && uio_oe[0]
             && !xb0_q[16]);
      cover (xb0_q[16] && uio_oe[0]);
      // A changed route, and two pins with different routes at once.
      cover (xo0_q[5:0] == 6'd40 && xo1_q[5:0] == 6'd33 && uo[0] && uo[1]);
      // Each filter length passes a rising input to engine 0 input 0,
      // routed from ui_in[0].
      cover (fc0_q == 3'd0 && xi0_q[3:0] == 0 && pins_in0[0] && !pin0_q);
      cover (fc0_q == 3'd1 && xi0_q[3:0] == 0 && pins_in0[0] && !pin0_q);
      cover (fc0_q == 3'd2 && xi0_q[3:0] == 0 && pins_in0[0] && !pin0_q);
      cover (fc0_q == 3'd3 && xi0_q[3:0] == 0 && pins_in0[0] && !pin0_q);
      cover (fc0_q == 3'd4 && xi0_q[3:0] == 0 && pins_in0[0] && !pin0_q);
      // A lane input picks a pin.
      cover (lane_rx[0] && lane_rx[3]);
    end
  end
`endif
endmodule
