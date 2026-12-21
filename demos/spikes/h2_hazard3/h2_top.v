// G5 spike (H2): Chameleon and Hazard3 in one simulation. Chameleon's engine 0
// runs programs/jtag (TCK pin 0, TMS 1, TDI 2, TDO input 3); with the reset
// crossbar map that is uo_out[2:0] out and ui_in[3] in. Hazard3's test
// harness (JTAG DTM, Debug Module, CPU) takes those as its JTAG port. Its
// two AHB ports stay at the top for the C++ memory model of Hazard3's tb.cpp.
`default_nettype none
module h2_top (
    input  wire        clk,
    input  wire        rst_n,
    // Chameleon host SPI, driven by the bridge from OpenOCD's remote_bitbang
    input  wire        host_cs_n,
    input  wire        host_sck,
    input  wire        host_mosi,
    output wire        host_miso,
    // Hazard3 memory ports
    output wire [31:0] i_haddr,  output wire i_hwrite, output wire [1:0] i_htrans,
    output wire [2:0]  i_hsize,  input  wire i_hready, input  wire i_hresp,
    input  wire [31:0] i_hrdata,
    output wire [31:0] d_haddr,  output wire d_hwrite, output wire [1:0] d_htrans,
    output wire [2:0]  d_hsize,  output wire [31:0] d_hwdata,
    input  wire        d_hready, input  wire d_hresp, input wire [31:0] d_hrdata
);
    wire [7:0] uo_out, uio_out, uio_oe;
    wire tdo;
    tt_um_vignesh_nagarajan_vn_chameleon chameleon (
        .ui_in  ({host_mosi, host_sck, host_cs_n, 1'b0, tdo, 3'b000}),
        .uo_out (uo_out),
        .uio_in (8'h00), .uio_out(uio_out), .uio_oe(uio_oe),
        .ena    (1'b1), .clk(clk), .rst_n(rst_n)
    );
    assign host_miso = uo_out[7];

    /* verilator lint_off PINCONNECTEMPTY */
    tb hazard3 (
        .clk(clk), .rst_n(rst_n),
        .tck(uo_out[0]), .trst_n(rst_n), .tms(uo_out[1]), .tdi(uo_out[2]), .tdo(tdo),
        .i_haddr(i_haddr), .i_hwrite(i_hwrite), .i_htrans(i_htrans), .i_hexcl(),
        .i_hsize(i_hsize), .i_hburst(), .i_hprot(), .i_hmastlock(), .i_hmaster(),
        .i_hready(i_hready), .i_hresp(i_hresp), .i_hexokay(1'b1), .i_hwdata(),
        .i_hrdata(i_hrdata),
        .d_haddr(d_haddr), .d_hwrite(d_hwrite), .d_htrans(d_htrans), .d_hexcl(),
        .d_hsize(d_hsize), .d_hburst(), .d_hprot(), .d_hmastlock(), .d_hmaster(),
        .d_hready(d_hready), .d_hresp(d_hresp), .d_hexokay(1'b1), .d_hwdata(d_hwdata),
        .d_hrdata(d_hrdata),
        .irq(32'h0), .soft_irq(2'b00), .timer_irq(2'b00)
    );
    /* verilator lint_on PINCONNECTEMPTY */
endmodule
