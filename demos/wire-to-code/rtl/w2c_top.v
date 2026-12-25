// One Chameleon on both sides of a microcontroller: on its JTAG port, and in
// the middle of its I2C bus.
//
//   uo_out[2:0], ui_in[3]   TCK, TMS, TDI, TDO of the microcontroller (engine 0)
//   uio[1:0]                SCL and SDA of the microcontroller (engine 1)
//   uio[3:2]                SCL and SDA of its sensor and EEPROM (engine 1)
//   ui_in[7:5], uo_out[7:6] the host's SPI and interrupt
//
// The microcontroller has no other connection to anything.
`default_nettype none

module w2c_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       host_mosi,
    input  wire       host_sck,
    input  wire       host_cs_n,
    output wire       host_miso,
    output wire       host_irq,
    input  wire       device_sda,   // 1: the sensor or the EEPROM pulls SDA low
    output wire [3:0] lines,        // the levels on uio[3:0]
    output wire       clash,        // the chip drove an I2C line high
    output wire       jtag_tck
);

  wire [7:0] uo_out, uio_out, uio_oe;
  wire       tdo;
  wire [1:0] pull;

  assign lines = ~{(uio_oe[3] & ~uio_out[3]) | device_sda,
                   (uio_oe[2] & ~uio_out[2]),
                   (uio_oe[1] & ~uio_out[1]) | pull[1],
                   (uio_oe[0] & ~uio_out[0]) | pull[0]};
  assign clash     = |(uio_oe[3:0] & uio_out[3:0]);
  assign host_miso = uo_out[7];
  assign host_irq  = uo_out[6];
  assign jtag_tck  = uo_out[0];

  tt_um_vignesh_nagarajan_vn_chameleon chameleon (
      .ui_in  ({host_cs_n, host_sck, host_mosi, 1'b0, tdo, 3'b000}),
      .uo_out (uo_out),
      .uio_in ({4'b0000, lines}),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  hazard3_soc soc (
      .clk  (clk),
      .rst_n(rst_n),
      .tck  (uo_out[0]),
      .tms  (uo_out[1]),
      .tdi  (uo_out[2]),
      .tdo  (tdo),
      .pull (pull),
      .level(lines[1:0])
  );

endmodule
