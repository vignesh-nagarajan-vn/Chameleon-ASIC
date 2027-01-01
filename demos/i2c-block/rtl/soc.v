// The microcontroller of this demo. It has the ports of the one in demos/jtag-gdb/rtl, so w2c_top.v
// of demos/wire-to-code takes it as it is: a clock, JTAG, and two open-drain pins. Inside there is
// more:
//
//   0x0000_0000  192 KiB of RAM
//   0x1000_0000  a ROM with one instruction, a jump to itself. The core starts here
//   0x4001_0000  the machine timer of Hazard3's example SoC. It stops while a debugger holds the core
//   0x4002_0000  the I2C controller of OpenCores
//   0x4003_0000  LiteI2C
//   0x4004_0000  our DMA engine, which drives the OpenCores controller when it is told to
//   0x4005_0000  a byte written here is printed by the simulator
//
// Both I2C controllers are on the same two pins. The program uses one of them. The interrupts of
// LiteI2C and of the DMA engine are ORed on the one external interrupt of the core.
//
// Ours: this file with its bus bridge, ram.v, i2c_dma.v. Not ours: the core and its debug module,
// the timer, and the two I2C controllers.
`default_nettype none

module hazard3_soc (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tck,
    input  wire       tms,
    input  wire       tdi,
    output wire       tdo,
    output wire [1:0] pull,   // 1: this pin is pulled low. Bit 0 is SCL, bit 1 is SDA
    input  wire [1:0] level   // what is on the two wires
);

  // JTAG and the debug module, wired as in demos/jtag-gdb/rtl/hazard3_soc.v -----------------
  wire        dmi_psel, dmi_penable, dmi_pwrite, dmi_pready, dmi_pslverr;
  wire [8:0]  dmi_paddr;
  wire [31:0] dmi_pwdata, dmi_prdata;
  wire        dmihardreset_req, rst_n_dmi;

  hazard3_reset_sync dmi_reset_sync (
      .clk(clk), .rst_n_in(rst_n && !dmihardreset_req), .rst_n_out(rst_n_dmi)
  );

  hazard3_jtag_dtm #(
      .IDCODE(32'h1CA3_0FFF), .DTMCS_IDLE_HINT(3'd7)
  ) dtm (
      .tck(tck), .trst_n(rst_n), .tms(tms), .tdi(tdi), .tdo(tdo),
      .dmihardreset_req(dmihardreset_req), .clk_dmi(clk), .rst_n_dmi(rst_n_dmi),
      .dmi_psel(dmi_psel), .dmi_penable(dmi_penable), .dmi_pwrite(dmi_pwrite), .dmi_paddr(dmi_paddr),
      .dmi_pwdata(dmi_pwdata), .dmi_prdata(dmi_prdata), .dmi_pready(dmi_pready), .dmi_pslverr(dmi_pslverr)
  );

  wire        sys_reset_req, sys_reset_done, hart_reset_req, hart_reset_done;
  wire        hart_req_halt, hart_req_halt_on_reset, hart_req_resume, hart_halted, hart_running;
  wire [31:0] hart_data0_rdata, hart_data0_wdata, hart_instr_data;
  wire        hart_data0_wen, hart_instr_data_vld, hart_instr_data_rdy;
  wire        hart_instr_caught_exception, hart_instr_caught_ebreak;
  wire [31:0] sbus_addr, sbus_wdata, sbus_rdata;
  wire [1:0]  sbus_size;
  wire        sbus_write, sbus_vld, sbus_rdy, sbus_err;

  hazard3_dm #(
      .N_HARTS(1), .HAVE_SBA(1), .NEXT_DM_ADDR(0)
  ) dm (
      .clk(clk), .rst_n(rst_n),
      .dmi_psel(dmi_psel), .dmi_penable(dmi_penable), .dmi_pwrite(dmi_pwrite), .dmi_paddr(dmi_paddr),
      .dmi_pwdata(dmi_pwdata), .dmi_prdata(dmi_prdata), .dmi_pready(dmi_pready), .dmi_pslverr(dmi_pslverr),
      .sys_reset_req(sys_reset_req), .sys_reset_done(sys_reset_done),
      .hart_reset_req(hart_reset_req), .hart_reset_done(hart_reset_done),
      .hart_req_halt(hart_req_halt), .hart_req_halt_on_reset(hart_req_halt_on_reset),
      .hart_req_resume(hart_req_resume), .hart_halted(hart_halted), .hart_running(hart_running),
      .hart_data0_rdata(hart_data0_rdata), .hart_data0_wdata(hart_data0_wdata), .hart_data0_wen(hart_data0_wen),
      .hart_instr_data(hart_instr_data), .hart_instr_data_vld(hart_instr_data_vld),
      .hart_instr_data_rdy(hart_instr_data_rdy), .hart_instr_caught_exception(hart_instr_caught_exception),
      .hart_instr_caught_ebreak(hart_instr_caught_ebreak),
      .sbus_addr(sbus_addr), .sbus_write(sbus_write), .sbus_size(sbus_size), .sbus_vld(sbus_vld),
      .sbus_rdy(sbus_rdy), .sbus_err(sbus_err), .sbus_wdata(sbus_wdata), .sbus_rdata(sbus_rdata)
  );

  wire rst_n_cpu;
  hazard3_reset_sync cpu_reset_sync (
      .clk(clk), .rst_n_in(rst_n && !sys_reset_req && !hart_reset_req), .rst_n_out(rst_n_cpu)
  );
  assign sys_reset_done  = rst_n_cpu;
  assign hart_reset_done = rst_n_cpu;

  // The core ---------------------------------------------------------------------------------
  wire [31:0] haddr, hwdata, hrdata;
  wire        hwrite, hready;
  wire [1:0]  htrans;
  wire [2:0]  hsize;
  wire        pwrup_req, unblock_out, timer_irq, external_irq;

  hazard3_cpu_1port #(
      .RESET_VECTOR(32'h1000_0000), .MTVEC_INIT(32'h1000_0000),
      .EXTENSION_A(0), .EXTENSION_C(1), .EXTENSION_M(1),
      .CSR_M_MANDATORY(1), .CSR_M_TRAP(1), .CSR_COUNTER(1),
      .DEBUG_SUPPORT(1), .NUM_IRQS(1), .RESET_REGFILE(1)
  ) cpu (
      .clk(clk), .clk_always_on(clk), .rst_n(rst_n_cpu),
      .pwrup_req(pwrup_req), .pwrup_ack(pwrup_req), .clk_en(),
      .unblock_out(unblock_out), .unblock_in(unblock_out),
      .haddr(haddr), .hwrite(hwrite), .htrans(htrans), .hsize(hsize), .hburst(), .hprot(), .hmastlock(),
      .hmaster(), .hexcl(), .hready(hready), .hresp(1'b0), .hexokay(1'b1), .hwdata(hwdata), .hrdata(hrdata),
      .fence_i_vld(), .fence_d_vld(), .fence_rdy(1'b1),
      .dbg_req_halt(hart_req_halt), .dbg_req_halt_on_reset(hart_req_halt_on_reset),
      .dbg_req_resume(hart_req_resume), .dbg_halted(hart_halted), .dbg_running(hart_running),
      .dbg_data0_rdata(hart_data0_rdata), .dbg_data0_wdata(hart_data0_wdata), .dbg_data0_wen(hart_data0_wen),
      .dbg_instr_data(hart_instr_data), .dbg_instr_data_vld(hart_instr_data_vld),
      .dbg_instr_data_rdy(hart_instr_data_rdy), .dbg_instr_caught_exception(hart_instr_caught_exception),
      .dbg_instr_caught_ebreak(hart_instr_caught_ebreak),
      .dbg_sbus_addr(sbus_addr), .dbg_sbus_write(sbus_write), .dbg_sbus_size(sbus_size),
      .dbg_sbus_vld(sbus_vld), .dbg_sbus_rdy(sbus_rdy), .dbg_sbus_err(sbus_err),
      .dbg_sbus_wdata(sbus_wdata), .dbg_sbus_rdata(sbus_rdata),
      .mhartid_val(32'd0), .eco_version(4'd0),
      .irq(external_irq), .soft_irq(1'b0), .timer_irq(timer_irq)
  );

  // The bus ----------------------------------------------------------------------------------
  // RAM and ROM answer at once. An access to anything else takes four clocks or more.
  localparam IDLE = 2'd0, SETUP = 2'd1, ACCESS = 2'd2, ANSWER = 2'd3;
  reg  [1:0]  state;
  reg  [31:0] paddr, pdata;
  reg         pwrite, from_ram, from_rom, first;
  reg  [2:0]  psize;
  wire        begins = htrans[1] && hready;
  wire [31:0] ram_rdata;
  reg  [31:0] prdata;
  reg         pready;

  assign hready = state == IDLE || state == ANSWER;
  assign hrdata = from_ram ? ram_rdata : from_rom ? 32'h0000_006f : pdata;

  // A store drives all byte lanes. The peripherals want the value in the lowest ones, and zeros
  wire [31:0] lane   = hwdata >> {paddr[1:0], 3'b000};
  wire [31:0] pwdata = psize == 3'd0 ? {24'd0, lane[7:0]} : psize == 3'd1 ? {16'd0, lane[15:0]} : lane;
  wire        access = state == ACCESS;
  wire [3:0]  which  = paddr[19:16];
  wire        timer = access && which == 4'd1, oc = access && which == 4'd2, lite = access && which == 4'd3,
              dma = access && which == 4'd4, text = access && which == 4'd5;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      state <= IDLE; paddr <= 32'd0; pdata <= 32'd0; pwrite <= 1'b0; psize <= 3'd0;
      from_ram <= 1'b0; from_rom <= 1'b0; first <= 1'b0;
    end else begin
      if (begins) begin
        paddr <= haddr; pwrite <= hwrite; psize <= hsize;
        from_ram <= haddr[31:28] == 4'd0; from_rom <= haddr[31:28] == 4'd1;
      end
      first <= state == SETUP;
      case (state)
        IDLE, ANSWER: state <= begins && haddr[30] ? SETUP : IDLE;
        SETUP: state <= ACCESS;
        ACCESS: if (pready) begin pdata <= prdata << {paddr[1:0], 3'b000}; state <= ANSWER; end
      endcase
    end

  wire [31:0] b_addr, b_rdata;
  wire        b_write;
  wire [7:0]  b_data;

  i2cb_ram ram (
      .clk(clk), .rst_n(rst_n), .haddr(haddr), .hwrite(hwrite), .hsel(begins && haddr[31:28] == 4'd0),
      .hsize(hsize), .hwdata(hwdata), .hrdata(ram_rdata),
      .b_addr(b_addr), .b_write(b_write), .b_data(b_data), .b_rdata(b_rdata)
  );

  // The timer --------------------------------------------------------------------------------
  wire [31:0] timer_rdata;
  wire        timer_ready;
  hazard3_riscv_timer #(.TICK_IS_NRZ(0)) mtimer (
      .clk(clk), .rst_n(rst_n_cpu), .paddr({paddr[15:2], 2'b00}), .psel(timer), .penable(timer), .pwrite(pwrite),
      .pwdata(pwdata), .prdata(timer_rdata), .pready(timer_ready), .pslverr(),
      .dbg_halt(hart_halted), .tick(1'b1), .timer_irq(timer_irq)
  );

  // The pins ---------------------------------------------------------------------------------
  reg [1:0] sync0, sync1;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {sync0, sync1} <= 4'hf;
    else {sync0, sync1} <= {level, sync0};

  wire oc_scl_n, oc_sda_n, lite_scl, lite_sda;
  assign pull = {~oc_sda_n | lite_sda, ~oc_scl_n | lite_scl};

  // OpenCores, for the processor or for the DMA engine ----------------------------------------
  wire [7:0] oc_rdata, d_dat;
  wire [2:0] d_adr;
  wire       oc_ack, d_busy, d_stb, d_we, dma_irq;
  wire [31:0] dma_rdata;
  wire       stb = d_busy ? d_stb : oc && !oc_ack;

  i2c_master_top #(.ARST_LVL(1'b0)) opencores (
      .wb_clk_i(clk), .wb_rst_i(1'b0), .arst_i(rst_n_cpu),
      .wb_adr_i(d_busy ? d_adr : paddr[4:2]), .wb_dat_i(d_busy ? d_dat : pwdata[7:0]), .wb_dat_o(oc_rdata),
      .wb_we_i(d_busy ? d_we : pwrite), .wb_stb_i(stb), .wb_cyc_i(stb), .wb_ack_o(oc_ack), .wb_inta_o(),
      .scl_pad_i(level[0]), .scl_pad_o(), .scl_padoen_o(oc_scl_n),
      .sda_pad_i(level[1]), .sda_pad_o(), .sda_padoen_o(oc_sda_n)
  );

  i2cb_dma engine (
      .clk(clk), .rst_n(rst_n_cpu), .sel(dma && first), .write(pwrite), .addr(paddr[2]), .wdata(pwdata),
      .rdata(dma_rdata), .irq(dma_irq),
      .m_addr(b_addr), .m_write(b_write), .m_data(b_data), .m_rdata(b_rdata),
      .busy(d_busy), .w_stb(d_stb), .w_we(d_we), .w_adr(d_adr), .w_dat(d_dat), .w_rdat(oc_rdata),
      .w_ack(oc_ack && d_busy)
  );

  // LiteI2C -----------------------------------------------------------------------------------
  wire [31:0] lite_rdata;
  wire        lite_irq;
  litei2c lite_i2c (
      .sys_clk(clk), .sys_rst(~rst_n_cpu),
      .adr(paddr[13:2]), .we(lite && first && pwrite), .re(lite && first && !pwrite),
      .dat_w(pwdata), .dat_r(lite_rdata), .irq(lite_irq),
      .scl_i(sync1[0]), .scl_oe(lite_scl), .sda_i(sync1[1]), .sda_oe(lite_sda)
  );
  assign external_irq = lite_irq | dma_irq;

  always @(*) begin
    prdata = 32'd0;
    pready = 1'b1;
    if (timer) begin prdata = timer_rdata; pready = timer_ready; end
    if (oc) begin prdata = {24'd0, oc_rdata}; pready = oc_ack && !d_busy; end
    if (lite) begin prdata = lite_rdata; pready = !first; end
    if (dma) prdata = dma_rdata;
  end

  always @(posedge clk) if (text && pwrite) $fwrite(32'h8000_0002, "%c", pwdata[7:0]);

endmodule
