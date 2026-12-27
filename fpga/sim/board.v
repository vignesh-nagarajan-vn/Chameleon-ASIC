// The chip's ports for the tests in test/, on the pins of the mapped design. The tests see
// what a wire on the board would show: the outputs come from the pads, not from inside.
// Only the direction of a pad is read from inside, because a wire does not show it.
`timescale 1ns / 1ps
`default_nettype none

module tt_um_vignesh_nagarajan_vn_chameleon (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  // 300 fast clocks before the test begins, for the reset that the design makes itself.
  reg warm = 1, fast = 0;
  integer n;
  initial begin
    for (n = 0; n < 600; n = n + 1) #0.001 fast = ~fast;
    fast = 0;
    warm = 0;
  end

  wire [7:0] pads, leds;
  chameleon_ulx3s fpga (
      .clk_25mhz(warm ? fast : clk), .btn(rst_n | warm), .uio(pads), .ui(ui_in), .uo(uo_out), .led(leds));

  assign uio_oe = fpga.uio_oe;
  assign uio_out = pads;
  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : outside
      assign pads[i] = uio_oe[i] ? 1'bz : uio_in[i];
    end
  endgenerate

  always @(leds or uo_out) #0.001 if (leds !== uo_out) begin
    $display("ERROR: the LEDs show %b and the pins %b", leds, uo_out);
    $fatal;
  end
endmodule

`default_nettype wire
