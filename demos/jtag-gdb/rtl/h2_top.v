// H2 demo top: the Chameleon chip next to a Hazard3 RISC-V core with its
// JTAG debug transport. The only link between them is four wires:
//   Chameleon uo_out[0] (engine 0 pin 0, side-set) -> TCK
//   Chameleon uo_out[1] (engine 0 pin 1)           -> TMS
//   Chameleon uo_out[2] (engine 0 pin 2)           -> TDI
//   Hazard3 TDO                                    -> Chameleon ui_in[3] (engine 0 input 3)
// These are the reset values of the crossbar (host-interface.md 3.4), so the
// host only loads programs/jtag into engine 0. The harness drives clk, rst_n
// and the host SPI pins (ui_in[7:5]) and reads HOST_MISO (uo_out[7]). It
// never touches the JTAG wires.
`default_nettype none

module h2_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       host_mosi,
    input  wire       host_sck,
    input  wire       host_cs_n,
    output wire       host_miso,
    output wire       host_irq,
    // Observation only, for the TCK counter in the harness
    output wire       jtag_tck,
    output wire       jtag_tms,
    output wire       jtag_tdi,
    output wire       jtag_tdo
);

  // ------------------------------------------------------------------
  // Chameleon
  wire [7:0] uo_out, uio_out, uio_oe;
  wire       tdo;
  wire [7:0] ui_in = {host_cs_n, host_sck, host_mosi, 1'b0, tdo, 3'b000};

  tt_um_vignesh_nagarajan_vn_chameleon chameleon (
      .ui_in  (ui_in),
      .uo_out (uo_out),
      .uio_in (8'h00),
      .uio_out(uio_out),
      .uio_oe (uio_oe),
      .ena    (1'b1),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  wire tck = uo_out[0];
  wire tms = uo_out[1];
  wire tdi = uo_out[2];
  assign host_miso = uo_out[7];
  assign host_irq  = uo_out[6];
  assign jtag_tck  = tck;
  assign jtag_tms  = tms;
  assign jtag_tdi  = tdi;
  assign jtag_tdo  = tdo;

  // ------------------------------------------------------------------
  // Hazard3 with its debug module, and nobody on its two open-drain pins
  hazard3_soc soc (
      .clk  (clk),
      .rst_n(rst_n),
      .tck  (tck),
      .tms  (tms),
      .tdi  (tdi),
      .tdo  (tdo),
      .pull (),
      .level(2'b11)
  );

endmodule
