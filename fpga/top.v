// Chameleon on a ULX3S board with an ECP5-85F: a clock of 60 MHz from the board's 25 MHz,
// a reset, and the 24 pins. src/chameleon.v goes in as it is.
//
//   uio[0..7]  gp[0..7]     both directions
//   ui[0..7]   gn[0..7]     in. The host's SPI port is ui[5] MOSI, ui[6] SCK, ui[7] CS_N
//   uo[0..7]   gp[14..21]   out, and on the eight LEDs. uo[7] is MISO
//   btn[0]     the PWR button resets the chip while it is pressed
`default_nettype none

module chameleon_ulx3s (
    input  wire       clk_25mhz,
    input  wire [0:0] btn,
    inout  wire [7:0] uio,
    input  wire [7:0] ui,
    output wire [7:0] uo,
    output wire [7:0] led
);
  wire clk, locked;
  pll60 pll (.clkin(clk_25mhz), .clkout(clk), .locked(locked));

  // In reset until the clock is good, and for 255 clocks after that.
  reg [7:0] count = 0;
  always @(posedge clk or negedge locked)
    if (!locked) count <= 0;
    else if (!(&count)) count <= count + 8'd1;
  reg rst_n = 0;
  always @(posedge clk) rst_n <= (&count) & btn[0];

  wire [7:0] uio_out, uio_oe;
  tt_um_vignesh_nagarajan_vn_chameleon chip (
      .ui_in(ui), .uo_out(uo), .uio_in(uio), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));

  genvar i;
  generate
    for (i = 0; i < 8; i = i + 1) begin : pad
      assign uio[i] = uio_oe[i] ? uio_out[i] : 1'bz;
    end
  endgenerate
  assign led = uo;
endmodule

// 25 MHz / 5 * 12 = 60 MHz, with the oscillator at 600 MHz.
module pll60 (
    input  wire clkin,
    output wire clkout,
    output wire locked
);
`ifdef SIM
  assign clkout = clkin;       // the simulation gives the clock itself
  assign locked = 1'b1;
`else
  (* ICP_CURRENT = "12" *) (* LPF_RESISTOR = "8" *) (* MFG_ENABLE_FILTEROPAMP = "1" *) (* MFG_GMCREF_SEL = "2" *)
  EHXPLLL #(
      .PLLRST_ENA("DISABLED"), .INTFB_WAKE("DISABLED"), .STDBY_ENABLE("DISABLED"), .DPHASE_SOURCE("DISABLED"),
      .OUTDIVIDER_MUXA("DIVA"), .OUTDIVIDER_MUXB("DIVB"), .OUTDIVIDER_MUXC("DIVC"), .OUTDIVIDER_MUXD("DIVD"),
      .CLKI_DIV(5), .CLKFB_DIV(12), .FEEDBK_PATH("CLKOP"),
      .CLKOP_ENABLE("ENABLED"), .CLKOP_DIV(10), .CLKOP_CPHASE(4), .CLKOP_FPHASE(0)
  ) pll (
      .RST(1'b0), .STDBY(1'b0), .CLKI(clkin), .CLKOP(clkout), .CLKFB(clkout), .CLKINTFB(),
      .PHASESEL0(1'b0), .PHASESEL1(1'b0), .PHASEDIR(1'b1), .PHASESTEP(1'b1), .PHASELOADREG(1'b1),
      .PLLWAKESYNC(1'b0), .ENCLKOP(1'b0), .LOCK(locked));
`endif
endmodule

`default_nettype wire
