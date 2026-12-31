// The RAM of the microcontroller as block memories of the FPGA. It takes the place of
// demos/wire-to-code/rtl/ahb_ram.v, with the same ports and the same answers on the same clock: no wait
// states, and a load right after a store to the same word gets the new bytes.
//
// Two things are different. It has 64 KiB whatever WORDS says, as demos/real-bugs has. And while the
// microcontroller is in reset it writes "j ." (0x0000006f) into every word, which the simulation does before
// it starts. So a run never meets the program of the run before.
//
// Only memories of 4096 x 8, because of two faults of nextpnr-xilinx 0.8.2 (fpga/acorn/top.v).
`default_nettype none

module ahb_ram #(
    parameter WORDS = 4096
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [31:0] haddr,
    input  wire        hwrite,
    input  wire [1:0]  htrans,
    input  wire [2:0]  hsize,
    input  wire [31:0] hwdata,
    output wire [31:0] hrdata,
    output wire        hready,
    output wire        hresp
);
  localparam AW = 14;
  assign hready = 1'b1;
  assign hresp  = 1'b0;

  wire [AW-1:0] a = haddr[AW+1:2];
  wire [3:0] mask = hsize == 3'd0 ? 4'b0001 << haddr[1:0] :
                    hsize == 3'd1 ? 4'b0011 << {haddr[1], 1'b0} : 4'b1111;
  wire read = htrans[1] && !hwrite;

  reg [AW-1:0] count = 0;  // for the reset
  always @(posedge clk) count <= count + 1'b1;

  reg          wr = 0;
  reg [AW-1:0] wr_addr = 0;
  reg [3:0]    wr_mask = 0;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      wr      <= 1'b0;
      wr_addr <= 0;
      wr_mask <= 0;
    end else begin
      wr <= htrans[1] && hwrite;
      if (htrans[1]) begin
        wr_addr <= a;
        wr_mask <= mask;
      end
    end

  wire [3:0]    we = rst_n ? wr_mask & {4{wr}} : 4'b1111;
  wire [AW-1:0] wa = rst_n ? wr_addr : count;
  wire [31:0]   wd = rst_n ? hwdata : 32'h0000_006f;

  // The bytes of the write under way that belong to the word that is read
  reg [3:0]  now = 0;
  reg [31:0] kept = 0;
  reg [1:0]  bank = 0;
  always @(posedge clk)
    if (read) begin
      now  <= wr && wr_addr == a ? wr_mask : 4'b0;
      kept <= hwdata;
      bank <= a[AW-1:12];
    end

  genvar n, b;
  generate
    for (n = 0; n < 4; n = n + 1) begin : lane
      wire [7:0] outs[0:3];
      for (b = 0; b < 4; b = b + 1) begin : part
        (* ram_style = "block" *) reg [7:0] mem[0:4095];
        reg [7:0] out;
        always @(posedge clk) if (we[n] && wa[AW-1:12] == b) mem[wa[11:0]] <= wd[8*n+:8];
        always @(posedge clk) if (read) out <= mem[a[11:0]];
        assign outs[b] = out;
      end
      assign hrdata[8*n+:8] = now[n] ? kept[8*n+:8] : outs[bank];
    end
  endgenerate
endmodule

`default_nettype wire
