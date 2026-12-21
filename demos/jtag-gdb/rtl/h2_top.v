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
  // Hazard3: JTAG-DTM, debug module, core, 16 KiB of RAM at 0x0
  wire        dmi_psel, dmi_penable, dmi_pwrite, dmi_pready, dmi_pslverr;
  wire [8:0]  dmi_paddr;
  wire [31:0] dmi_pwdata, dmi_prdata;
  wire        dmihardreset_req;
  wire        rst_n_dmi;

  hazard3_reset_sync dmi_reset_sync (
      .clk      (clk),
      .rst_n_in (rst_n && !dmihardreset_req),
      .rst_n_out(rst_n_dmi)
  );

  // DTMCS_IDLE_HINT 7: a DMI access crosses into the core clock and back
  // through 2-flop synchronizers clocked by TCK, about 9 TCK edges in all.
  // The hint tells OpenOCD to idle long enough after each DMI scan.
  hazard3_jtag_dtm #(
      .IDCODE         (32'h1CA3_0FFF),  // no JEP106 vendor (0x7ff); bit 0 set as IEEE 1149.1 requires
      .DTMCS_IDLE_HINT(3'd7)
  ) dtm (
      .tck             (tck),
      .trst_n          (rst_n),
      .tms             (tms),
      .tdi             (tdi),
      .tdo             (tdo),
      .dmihardreset_req(dmihardreset_req),
      .clk_dmi         (clk),
      .rst_n_dmi       (rst_n_dmi),
      .dmi_psel        (dmi_psel),
      .dmi_penable     (dmi_penable),
      .dmi_pwrite      (dmi_pwrite),
      .dmi_paddr       (dmi_paddr),
      .dmi_pwdata      (dmi_pwdata),
      .dmi_prdata      (dmi_prdata),
      .dmi_pready      (dmi_pready),
      .dmi_pslverr     (dmi_pslverr)
  );

  wire        sys_reset_req, sys_reset_done;
  wire        hart_reset_req, hart_reset_done;
  wire        hart_req_halt, hart_req_halt_on_reset, hart_req_resume;
  wire        hart_halted, hart_running;
  wire [31:0] hart_data0_rdata, hart_data0_wdata, hart_instr_data;
  wire        hart_data0_wen, hart_instr_data_vld, hart_instr_data_rdy;
  wire        hart_instr_caught_exception, hart_instr_caught_ebreak;
  wire [31:0] sbus_addr, sbus_wdata, sbus_rdata;
  wire [1:0]  sbus_size;
  wire        sbus_write, sbus_vld, sbus_rdy, sbus_err;

  hazard3_dm #(
      .N_HARTS     (1),
      .HAVE_SBA    (0),
      .NEXT_DM_ADDR(0)
  ) dm (
      .clk                        (clk),
      .rst_n                      (rst_n),
      .dmi_psel                   (dmi_psel),
      .dmi_penable                (dmi_penable),
      .dmi_pwrite                 (dmi_pwrite),
      .dmi_paddr                  (dmi_paddr),
      .dmi_pwdata                 (dmi_pwdata),
      .dmi_prdata                 (dmi_prdata),
      .dmi_pready                 (dmi_pready),
      .dmi_pslverr                (dmi_pslverr),
      .sys_reset_req              (sys_reset_req),
      .sys_reset_done             (sys_reset_done),
      .hart_reset_req             (hart_reset_req),
      .hart_reset_done            (hart_reset_done),
      .hart_req_halt              (hart_req_halt),
      .hart_req_halt_on_reset     (hart_req_halt_on_reset),
      .hart_req_resume            (hart_req_resume),
      .hart_halted                (hart_halted),
      .hart_running               (hart_running),
      .hart_data0_rdata           (hart_data0_rdata),
      .hart_data0_wdata           (hart_data0_wdata),
      .hart_data0_wen             (hart_data0_wen),
      .hart_instr_data            (hart_instr_data),
      .hart_instr_data_vld        (hart_instr_data_vld),
      .hart_instr_data_rdy        (hart_instr_data_rdy),
      .hart_instr_caught_exception(hart_instr_caught_exception),
      .hart_instr_caught_ebreak   (hart_instr_caught_ebreak),
      .sbus_addr                  (sbus_addr),
      .sbus_write                 (sbus_write),
      .sbus_size                  (sbus_size),
      .sbus_vld                   (sbus_vld),
      .sbus_rdy                   (sbus_rdy),
      .sbus_err                   (sbus_err),
      .sbus_wdata                 (sbus_wdata),
      .sbus_rdata                 (sbus_rdata)
  );

  wire rst_n_cpu;
  hazard3_reset_sync cpu_reset_sync (
      .clk      (clk),
      .rst_n_in (rst_n && !sys_reset_req && !hart_reset_req),
      .rst_n_out(rst_n_cpu)
  );
  assign sys_reset_done  = rst_n_cpu;
  assign hart_reset_done = rst_n_cpu;

  wire [31:0] haddr, hwdata, hrdata;
  wire        hwrite, hready, hresp, hmastlock, hexcl;
  wire [1:0]  htrans;
  wire [2:0]  hsize, hburst;
  wire [3:0]  hprot;
  wire [7:0]  hmaster;
  wire        pwrup_req, unblock_out;

  hazard3_cpu_1port #(
      .RESET_VECTOR   (32'h0000_0000),
      .MTVEC_INIT     (32'h0000_0000),
      .EXTENSION_A    (0),
      .EXTENSION_C    (1),
      .EXTENSION_M    (1),
      .CSR_M_MANDATORY(1),
      .CSR_M_TRAP     (1),
      .CSR_COUNTER    (1),
      .DEBUG_SUPPORT  (1),
      .NUM_IRQS       (1),
      .RESET_REGFILE  (1)
  ) cpu (
      .clk                       (clk),
      .clk_always_on             (clk),
      .rst_n                     (rst_n_cpu),
      .pwrup_req                 (pwrup_req),
      .pwrup_ack                 (pwrup_req),
      .clk_en                    (),
      .unblock_out               (unblock_out),
      .unblock_in                (unblock_out),
      .haddr                     (haddr),
      .hwrite                    (hwrite),
      .htrans                    (htrans),
      .hsize                     (hsize),
      .hburst                    (hburst),
      .hprot                     (hprot),
      .hmastlock                 (hmastlock),
      .hmaster                   (hmaster),
      .hexcl                     (hexcl),
      .hready                    (hready),
      .hresp                     (hresp),
      .hexokay                   (1'b1),
      .hwdata                    (hwdata),
      .hrdata                    (hrdata),
      .fence_i_vld               (),
      .fence_d_vld               (),
      .fence_rdy                 (1'b1),
      .dbg_req_halt              (hart_req_halt),
      .dbg_req_halt_on_reset     (hart_req_halt_on_reset),
      .dbg_req_resume            (hart_req_resume),
      .dbg_halted                (hart_halted),
      .dbg_running               (hart_running),
      .dbg_data0_rdata           (hart_data0_rdata),
      .dbg_data0_wdata           (hart_data0_wdata),
      .dbg_data0_wen             (hart_data0_wen),
      .dbg_instr_data            (hart_instr_data),
      .dbg_instr_data_vld        (hart_instr_data_vld),
      .dbg_instr_data_rdy        (hart_instr_data_rdy),
      .dbg_instr_caught_exception(hart_instr_caught_exception),
      .dbg_instr_caught_ebreak   (hart_instr_caught_ebreak),
      .dbg_sbus_addr             (sbus_addr),
      .dbg_sbus_write            (sbus_write),
      .dbg_sbus_size             (sbus_size),
      .dbg_sbus_vld              (sbus_vld),
      .dbg_sbus_rdy              (sbus_rdy),
      .dbg_sbus_err              (sbus_err),
      .dbg_sbus_wdata            (sbus_wdata),
      .dbg_sbus_rdata            (sbus_rdata),
      .mhartid_val               (32'd0),
      .eco_version               (4'd0),
      .irq                       (1'b0),
      .soft_irq                  (1'b0),
      .timer_irq                 (1'b0)
  );

  ahb_ram #(
      .WORDS(4096)
  ) ram (
      .clk   (clk),
      .rst_n (rst_n),
      .haddr (haddr),
      .hwrite(hwrite),
      .htrans(htrans),
      .hsize (hsize),
      .hwdata(hwdata),
      .hrdata(hrdata),
      .hready(hready),
      .hresp (hresp)
  );

endmodule
