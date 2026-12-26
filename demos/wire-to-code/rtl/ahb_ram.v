// Zero-wait-state AHB-Lite RAM for the microcontroller of this demo. Every word
// starts as "j ." (0x0000006f), so an unloaded core spins in place.
//
// It takes the place of demos/jtag-gdb/rtl/ahb_ram.v, which gives the old value to
// a load that directly follows a store to the same word. The data of a write comes
// one clock after its address, together with the address of the next access. So
// a read has to look at the write that is under way. Code built with -O0 does
// "sh a5,-28(s0)" and then "lhu a4,-28(s0)" all the time.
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

  // The bytes of the write under way that belong to the word that is read
  wire [3:0] now = wr_pending && wr_addr == a ? wr_mask : 4'b0;

  always @(posedge clk) begin
    if (wr_pending) begin
      if (wr_mask[0]) mem[wr_addr][7:0]   <= hwdata[7:0];
      if (wr_mask[1]) mem[wr_addr][15:8]  <= hwdata[15:8];
      if (wr_mask[2]) mem[wr_addr][23:16] <= hwdata[23:16];
      if (wr_mask[3]) mem[wr_addr][31:24] <= hwdata[31:24];
    end
    if (htrans[1] && !hwrite)
      for (i = 0; i < 4; i = i + 1)
        rdata[8*i +: 8] <= now[i] ? hwdata[8*i +: 8] : mem[a][8*i +: 8];
  end
endmodule
