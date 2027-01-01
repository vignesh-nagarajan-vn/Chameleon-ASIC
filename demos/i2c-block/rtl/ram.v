// The RAM of the microcontroller: 192 KiB, no wait states. Port A is the processor's AHB-Lite
// bus. Port B is for the DMA engine: an address, and the word one clock later.
//
// It is the RAM of demos/wire-to-code with two changes. It looks at `hready`, because other parts
// of this bus do have wait states, and it has the second port.
`default_nettype none

module i2cb_ram #(
    parameter WORDS = 49152
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [31:0] haddr,
    input  wire        hwrite,
    input  wire        hsel,      // an access to this RAM starts
    input  wire [2:0]  hsize,
    input  wire [31:0] hwdata,
    output wire [31:0] hrdata,
    input  wire [31:0] b_addr,
    input  wire        b_write,   // one byte of b_data, at b_addr
    input  wire [7:0]  b_data,
    output reg  [31:0] b_rdata
);
  localparam AW = $clog2(WORDS);

  reg [31:0] mem[0:WORDS-1];
  integer i;
  initial for (i = 0; i < WORDS; i = i + 1) mem[i] = 32'h0000_006f;

  reg          wr_pending;
  reg [AW-1:0] wr_addr;
  reg [3:0]    wr_mask;
  reg [31:0]   rdata;
  assign hrdata = rdata;

  wire [AW-1:0] a = haddr[AW+1:2];
  wire [AW-1:0] b = b_addr[AW+1:2];
  wire [3:0] mask = hsize == 3'd0 ? 4'b0001 << haddr[1:0] :
                    hsize == 3'd1 ? 4'b0011 << {haddr[1], 1'b0} : 4'b1111;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wr_pending <= 1'b0;
      wr_addr    <= {AW{1'b0}};
      wr_mask    <= 4'b0;
    end else begin
      wr_pending <= hsel && hwrite;
      if (hsel) begin
        wr_addr <= a;
        wr_mask <= mask;
      end
    end
  end

  // The bytes of the write under way that belong to the word that is read
  wire [3:0] now = wr_pending && wr_addr == a ? wr_mask : 4'b0;

  always @(posedge clk) begin
    if (wr_pending) begin
      if (wr_mask[0]) mem[wr_addr][7:0]   <= hwdata[7:0];
      if (wr_mask[1]) mem[wr_addr][15:8]  <= hwdata[15:8];
      if (wr_mask[2]) mem[wr_addr][23:16] <= hwdata[23:16];
      if (wr_mask[3]) mem[wr_addr][31:24] <= hwdata[31:24];
    end
    if (b_write) mem[b][8*b_addr[1:0]+:8] <= b_data;
    if (hsel && !hwrite)
      for (i = 0; i < 4; i = i + 1)
        rdata[8*i+:8] <= now[i] ? hwdata[8*i+:8] : mem[a][8*i+:8];
    b_rdata <= mem[b];
  end
endmodule
