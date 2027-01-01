// A small DMA engine for the OpenCores I2C controller. It is ours.
//
// The processor writes the address of a list of messages, and goes to sleep. The engine fetches
// each message from RAM, writes the registers of the I2C controller as a driver would, moves every
// byte between RAM and the controller, and raises its interrupt after the last one. So while the
// bytes are on the wire no instruction of the processor has to do with them.
//
// A message is three words:
//   0   bits 7:0 the address byte with the read bit, bit 8 send a STOP after it, bit 9 the last one,
//       bit 10 no START and no address: the bytes go on where the last message ended
//   1   where the bytes are
//   2   how many
// Registers:
//   0x0 write: the address of the list, and start
//   0x4 read: bit 0 busy, bit 1 done, bit 2 a byte was not acknowledged. Write: clear done.
//       A written bit 4 also stops the engine where it is
`default_nettype none

module i2cb_dma (
    input  wire        clk,
    input  wire        rst_n,
    // from the processor
    input  wire        sel,        // for one clock
    input  wire        write,
    input  wire        addr,
    input  wire [31:0] wdata,
    output wire [31:0] rdata,
    output wire        irq,
    // RAM, port B
    output reg  [31:0] m_addr,
    output reg         m_write,
    output reg  [7:0]  m_data,
    input  wire [31:0] m_rdata,
    // the Wishbone bus of the I2C controller. It belongs to this engine while `busy`
    output reg         busy,
    output reg         w_stb,
    output reg         w_we,
    output reg  [2:0]  w_adr,
    output reg  [7:0]  w_dat,
    input  wire [7:0]  w_rdat,
    input  wire        w_ack
);
  localparam TXR = 3'd3, CR = 3'd4;          // RXR and SR when read
  localparam STA = 8'h90, WR = 8'h10, RD = 8'h20, STO = 8'h40, NACK = 8'h08;

  localparam IDLE = 0, FETCH0 = 1, FETCH1 = 2, FETCH2 = 3, FETCH3 = 4, FETCH4 = 5, ADDRESS = 6, START = 7,
             WAIT = 8, WAITED = 9, NEXT = 10, LOAD = 11, LOADED = 12, GO = 13, TAKE = 14, END = 15, SETTLE = 16;

  reg [4:0]  state;
  reg [1:0]  settle;
  reg        done, failed, loading;          // loading: the register to write is TXR
  reg [31:0] list, place, left;
  reg [10:0] head;
  wire reading = head[0];
  wire last    = left == 32'd1;

  assign irq   = done;
  assign rdata = addr ? {29'd0, failed, done, busy} : list;

  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      state <= IDLE; busy <= 1'b0; done <= 1'b0; failed <= 1'b0; loading <= 1'b0; settle <= 2'd0;
      list <= 32'd0; place <= 32'd0; left <= 32'd0; head <= 11'd0;
      m_addr <= 32'd0; m_write <= 1'b0; m_data <= 8'd0;
      w_stb <= 1'b0; w_we <= 1'b0; w_adr <= 3'd0; w_dat <= 8'd0;
    end else begin
      m_write <= 1'b0;
      if (w_ack) w_stb <= 1'b0;
      if (sel && write && addr) done <= 1'b0;
      case (state)
        IDLE: if (sel && write && !addr) begin
          list <= wdata; m_addr <= wdata; busy <= 1'b1; done <= 1'b0; failed <= 1'b0;
          state <= FETCH0;
        end
        FETCH0: begin m_addr <= list + 32'd4; state <= FETCH1; end
        FETCH1: begin head <= m_rdata[10:0]; m_addr <= list + 32'd8; state <= FETCH2; end
        FETCH2: begin place <= m_rdata; list <= list + 32'd12; state <= FETCH3; end
        FETCH3: begin left <= m_rdata; state <= head[10] ? NEXT : ADDRESS; end
        ADDRESS: begin
          w_stb <= 1'b1; w_we <= 1'b1; w_adr <= TXR; w_dat <= head[7:0];
          state <= START;
        end
        START: if (w_ack) state <= FETCH4;
        FETCH4: begin
          w_stb <= 1'b1; w_we <= 1'b1; w_adr <= CR; w_dat <= STA;
          loading <= 1'b0;
          state <= SETTLE;
        end
        // The command is out. The status says so a few clocks later. Then read it until the command is done
        SETTLE: if (!w_stb) begin settle <= settle + 2'd1; if (&settle) state <= WAIT; end
        WAIT: if (!w_stb) begin w_stb <= 1'b1; w_we <= 1'b0; w_adr <= CR; state <= WAITED; end
        WAITED: if (w_ack) begin
          if (w_rdat[1]) state <= WAIT;
          else if (w_rdat[7] && !(reading && loading)) begin failed <= 1'b1; state <= END; end
          else if (loading && reading) state <= TAKE;
          else state <= NEXT;
        end
        NEXT: if (left == 32'd0) state <= END;
              else if (reading) state <= GO;
              else begin m_addr <= place; state <= LOAD; end
        LOAD: state <= LOADED;
        LOADED: begin
          w_stb <= 1'b1; w_we <= 1'b1; w_adr <= TXR; w_dat <= m_rdata[8*place[1:0]+:8];
          state <= GO;
        end
        GO: if (!w_stb) begin
          w_stb <= 1'b1; w_we <= 1'b1; w_adr <= CR;
          w_dat <= (reading ? RD | (last ? NACK : 8'd0) : WR) | (last && head[8] ? STO : 8'd0);
          loading <= 1'b1;
          if (!reading) begin left <= left - 32'd1; place <= place + 32'd1; end
          state <= SETTLE;
        end
        TAKE: if (!w_stb) begin w_stb <= 1'b1; w_we <= 1'b0; w_adr <= TXR; end
              else if (w_ack) begin
                m_addr <= place; m_data <= w_rdat; m_write <= 1'b1;
                left <= left - 32'd1; place <= place + 32'd1;
                state <= NEXT;
              end
        END: if (!w_stb) begin
          if (failed || head[9]) begin busy <= 1'b0; done <= 1'b1; state <= IDLE; end
          else begin m_addr <= list; state <= FETCH0; end
        end
        default: state <= IDLE;
      endcase
      if (sel && write && addr && wdata[4]) begin
        state <= IDLE; busy <= 1'b0; w_stb <= 1'b0; m_write <= 1'b0;
      end
    end
endmodule
