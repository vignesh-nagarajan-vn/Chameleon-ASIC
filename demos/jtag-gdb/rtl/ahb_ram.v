// Zero-wait-state AHB-Lite RAM for the Hazard3 side of the H2 demo.
// Every word starts as "j ." (0x0000006f), so an unloaded core spins in place.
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
  localparam AW = $clog2(WORDS);

  reg [31:0] mem[0:WORDS-1];
  integer i;
  initial for (i = 0; i < WORDS; i = i + 1) mem[i] = 32'h0000_006f;

  reg          wr_pending;
  reg [AW-1:0] wr_addr;
  reg [3:0]    wr_mask;
  reg [31:0]   rdata;

  assign hready = 1'b1;
  assign hresp  = 1'b0;
  assign hrdata = rdata;

  wire [AW-1:0] a = haddr[AW+1:2];
  wire [3:0] mask = hsize == 3'd0 ? 4'b0001 << haddr[1:0] :
                    hsize == 3'd1 ? 4'b0011 << {haddr[1], 1'b0} : 4'b1111;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_pending <= 1'b0;
      wr_addr    <= {AW{1'b0}};
      wr_mask    <= 4'b0;
    end else begin
      wr_pending <= htrans[1] && hwrite;
      if (htrans[1]) begin
        wr_addr <= a;
        wr_mask <= mask;
      end
    end
  end

  always @(posedge clk) begin
    if (wr_pending) begin
      if (wr_mask[0]) mem[wr_addr][7:0]   <= hwdata[7:0];
      if (wr_mask[1]) mem[wr_addr][15:8]  <= hwdata[15:8];
      if (wr_mask[2]) mem[wr_addr][23:16] <= hwdata[23:16];
      if (wr_mask[3]) mem[wr_addr][31:24] <= hwdata[31:24];
    end
    if (htrans[1] && !hwrite) rdata <= mem[a];
  end
endmodule
