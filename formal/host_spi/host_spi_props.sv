// Formal properties of the host SPI interface (PLAN section 7), from the
// spec only: host-interface.md sections 1 and 2, and 3.2 for the FIFO
// ports. The design is the generated chameleon_host_spi; only its ports
// are known (ai-log, notes on independence).
//
// A reference decoder reads the pins as the host drives them: MOSI bits
// at SCK rising edges while CS_N is low, MSB first. From them it expects
// these events, and the checks are:
//
//   - wr only for a complete data word of a WRITE frame (command 0x01),
//     with the word's address and data, at most LAT clocks after the
//     word's last SCK rising edge, and every complete word is written;
//   - rd only in a READ frame (command 0x02), after the 16 address bits,
//     at most one word ahead of the host, at the next word's address;
//   - on MISO, at the SCK rising edge of every data bit of a READ, the
//     bit of the word that rvalid returned for that address, MSB first,
//     and that word had arrived before its first bit;
//   - consume once per READ data word, at most LAT clocks after the SCK
//     rising edge of its first bit, with that word's address, and never
//     for a word whose first bit was not sampled (B-01);
//   - the address increments after each word, except in the FIFO port
//     registers (engine offsets 0x20 and 0x21), and wraps at 16 bits;
//   - unknown command bytes produce no wr, rd or consume;
//   - CS_N high ends the frame at any point: a partial word is dropped;
//   - MISO reads 0 once CS_N has been high for 4 clocks.
//
// The decoder runs on the pins after 2 synchronizer flops, as the
// interface does (section 1), and each check also accepts its event in
// the clock the decoder sees the edge that causes it.
//
// Tasks (host_spi.sby), one define each:
//   WRITES  the wr rules (unbounded).
//   POPS    the consume rules (unbounded).
//   READS   the rd rules and "fetched before its first bit" (unbounded).
//   IDLE    MISO reads 0 with CS_N high (unbounded).
//   MISO    the MISO bits. Bounded (450 clocks) against the scripted host
//           SCRIPT: SCK high HI and low LO clocks, free constants from 3 to
//           5 and 3 to 8, a free 64-bit pattern of MOSI bits and a free
//           frame length; data and rvalid timing stay free. With a free
//           SCK, abc pdr did not close in 40 minutes (task miso_prove, not
//           run by default), and BMC stalls at the first data bit.
//   COVER   a full write frame, a full read frame, a write of a nonzero
//           word, a frame aborted in the address and an unknown command,
//           with the scripted host at 3 clocks high and 3 low.
//
// Host timing assumed (host-interface.md 1): SCK high and low at least 3
// clocks each; CS_N high at least 4 clocks; MOSI changes only while SCK is
// low and not in the clock SCK rises; CS_N falls only while SCK is low,
// and SCK then stays low at least 3 clocks; CS_N may rise in any clock.
//
// Assumptions about the spec (listed in docs/ai-log.md):
//   B1 Port protocol (from a probe, as for the earlier wrappers): `wr` is a
//      one-clock pulse with `addr` and `wdata`; `rd` is a one-clock request
//      at `addr`; the register side answers with one `rvalid` and `rdata`
//      0 to 4 clocks later (the same clock included; "completes within 4
//      clocks", 3.1). `consume` is a one-clock pulse with `addr` holding
//      the word's address.
//   B2 LAT is 6 clocks. The spec gives no write or pop latency. Measured
//      by the proofs: both come in the clock the decoder sees the edge,
//      2 clocks after the pin edge (V-47).
//   B3 The host samples MISO in the clock SCK rises (the pin value of
//      that clock). A low time of 3 clocks is enough: MISO changes 3
//      clocks after a falling edge (V-46).
//   B4 The FIFO ports that do not auto-increment are 0x1000 + 0x40 e +
//      0x20 and + 0x21 for e = 0 to 3. Address 0xFFFF increments to 0.
//   B5 After CS_N rises the interface may still act on the frame for the
//      2 synchronizer clocks; the decoder ends the frame at the same time.

module host_spi_props (
    input clock,
    input f_cs_n, f_sck, f_mosi,
    input f_rv,
    input [31:0] f_rdata
);
  localparam integer LAT = 6;          // from the pin edge (B2)

  reg clear, cs_n, sck, mosi, rvalid;
  reg [31:0] rdata;
  wire wr, rd, miso, active, consume;
  wire [15:0] addr;
  wire [31:0] wdata;

  chameleon_host_spi dut (
      .clock(clock), .clear(clear), .cs_n(cs_n), .sck(sck), .mosi(mosi),
      .rvalid(rvalid), .rdata(rdata), .wr(wr), .rd(rd), .addr(addr),
      .wdata(wdata), .miso(miso), .active(active), .consume(consume));

  // Reset in the first clock: flops do not power up at 0.
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) clear = init;

  // ---------------------------------------------------------- host timing
  reg cs_q = 1'b1, sck_q = 1'b0, mosi_q = 1'b0;
  // Clocks in the current phase, saturating.
  reg [1:0] hi_n = 0;
  reg [2:0] lo_n = 0, csh_n = 0;
  always @(posedge clock) begin
    cs_q <= cs_n; sck_q <= sck; mosi_q <= mosi;
    hi_n <= (sck && sck_q) ? (hi_n == 2'd3 ? hi_n : hi_n + 1'b1) : 2'd1;
    // A CS_N fall restarts the low count: SCK low at least 3 clocks after.
    lo_n <= (!sck && sck_q) || (!cs_n && cs_q) ? 3'd1
          : (!sck ? (lo_n == 3'd7 ? lo_n : lo_n + 1'b1) : 3'd0);
    csh_n <= cs_n ? (csh_n == 3'd7 ? csh_n : csh_n + 1'b1) : 3'd0;
  end
  wire rise = sck && !sck_q;
  wire fall = !sck && sck_q;

`ifdef SCRIPT
  // A scripted host for the bounded MISO check and the covers. SCK runs
  // HI clocks high and LO clocks low (free constants); the frame sends the
  // first NB bits of PAT, MSB first (then zeros), and CS_N rises in the
  // clock SCK falls after bit NB. The register side and its data stay free.
  (* anyconst *) reg [63:0] PAT;
  (* anyconst *) reg [6:0] NB;
  (* anyconst *) reg [2:0] HI;
  (* anyconst *) reg [3:0] LO;
  reg [3:0] ph = 0;
  reg [6:0] sent = 0;
  reg [2:0] st = 0;
  wire go = st == 3'd5;       // CS_N stays high 5 clocks after reset
  wire last = ph == LO + HI - 1;
  always @(*) assume (HI >= 3 && HI <= 5 && LO >= 3 && LO <= 8);
`ifdef COVER
  always @(*) assume (HI == 3 && LO == 3);     // the shortest frames
`endif
  always @(posedge clock) begin
    if (init) begin
      ph <= 0; sent <= 0; st <= 0;
    end else begin
      if (!go) st <= st + 1'b1;
      if (go) ph <= last ? 4'd0 : ph + 1'b1;
      // MOSI moves to the next bit in the clock SCK falls.
      if (go && last && sent != 7'h7F) sent <= sent + 1'b1;
    end
  end
  wire cs_drv = !(go && sent < NB);
  wire sck_drv = !cs_drv && ph >= LO;
  wire [63:0] pat_sh = PAT << sent;
  wire mosi_drv = pat_sh[63];
`else
  wire sck_drv = f_sck, cs_drv = f_cs_n, mosi_drv = f_mosi;
`endif

  always @(*) begin
    cs_n = cs_drv; sck = sck_drv; mosi = mosi_drv;
    if (init) begin
      assume (cs_n && !sck);
    end else begin
      if (fall) assume (hi_n >= 3);
      if (rise) assume (lo_n >= 3);
      if (mosi != mosi_q) assume (!sck);
      if (!cs_n && cs_q) assume (!sck && csh_n >= 4);
    end
  end

  // ------------------------------------------- the register side (B1)
  reg rd_pend = 0;
  reg [2:0] rd_age = 0;
  always @(posedge clock) begin
    if (init) begin
      rd_pend <= 0; rd_age <= 0;
    end else if (rvalid) begin
      rd_pend <= 0; rd_age <= 0;
    end else if (rd || rd_pend) begin
      rd_pend <= 1; rd_age <= rd ? 3'd1 : rd_age + 1'b1;
    end
  end
  always @(*) begin
    rdata = f_rdata;
    rvalid = !init && (rd || rd_pend) && (f_rv || (rd_pend && rd_age >= 4));
  end

  // ------------------------------------------------- reference decoder
  function [15:0] inc(input [15:0] a);
    inc = (a[15:8] == 8'h10 && a[5:1] == 5'b10000) ? a : a + 1'b1;
  endfunction

  // The decoder runs on the pins after 2 synchronizer flops, as the
  // interface does (section 1, "Oversampled"). Latencies below are still
  // stated from the pins: LAT clocks after a pin edge is LAT - 2 clocks
  // after the decoder sees it.
  reg [1:0] y_cs = 2'b11, y_sck = 0, y_mosi = 0;
  always @(posedge clock) begin
    y_cs <= {y_cs[0], cs_n}; y_sck <= {y_sck[0], sck};
    y_mosi <= {y_mosi[0], mosi};
  end
  wire s_cs = y_cs[1], s_mosi = y_mosi[1];
  reg s_sck_q = 0;
  always @(posedge clock) s_sck_q <= y_sck[1];
  wire s_rise = y_sck[1] && !s_sck_q;

  reg [5:0] n = 0;            // header bits so far, up to 32
  reg [4:0] wb = 0;           // bit within the data word
  reg [7:0] cmd = 0;
  reg [15:0] a = 0;           // address of the current data word
  reg [31:0] sh = 0;          // write data shift register
  reg [15:0] fa = 0;          // address the next rd must have
  reg ahead = 0;              // a word is fetched and not yet started
  reg dval = 0;               // rvalid returned the fetched word
  reg [31:0] dat = 0, cur = 0;
  reg pw = 0, pc = 0;         // write and consume expected
  reg [15:0] pwa = 0, pca = 0;
  reg [31:0] pwd = 0;
  reg [2:0] pw_age = 0, pc_age = 0;

  wire sframe = !s_cs;
  wire is_wr = n >= 24 && cmd == 8'h01;
  wire is_rd = n >= 24 && cmd == 8'h02;
  wire wstart = s_rise && sframe && cmd == 8'h02 && n == 32 && wb == 0;
  wire [31:0] sh_next = {sh[30:0], s_mosi};
  // The interface may act in the clock it sees an edge, so each check also
  // accepts the event in the clock of its trigger:
  wire hdr_end = s_rise && sframe && n == 23;           // last address bit
  wire [15:0] fa_now = hdr_end ? {a[14:0], s_mosi} : fa;
  wire rd_ok = is_rd || (hdr_end && cmd == 8'h02);
  wire wtrig = s_rise && sframe && is_wr && wb == 31;   // last data bit

  always @(posedge clock) begin
    if (init || s_cs) begin
      n <= 0; wb <= 0; cmd <= 0; ahead <= 0; dval <= 0;
    end else if (s_rise) begin
      if (n < 8) begin
        cmd <= {cmd[6:0], s_mosi}; n <= n + 1'b1;
      end else if (n < 24) begin
        a <= {a[14:0], s_mosi}; n <= n + 1'b1;
        if (n == 23) fa <= {a[14:0], s_mosi};
      end else if (cmd == 8'h01) begin
        sh <= sh_next; wb <= wb + 1'b1;
        if (wb == 31) a <= inc(a);
      end else if (cmd == 8'h02) begin
        if (n < 32) n <= n + 1'b1;
        else begin
          wb <= wb + 1'b1;
          if (wb == 0) begin
            cur <= dat; ahead <= 0; dval <= 0;
          end
          if (wb == 31) a <= inc(a);
        end
      end
    end
    if (!init && sframe && rd) begin
      ahead <= 1; fa <= inc(fa_now);
    end
    if (!init && sframe && rvalid && (ahead || rd)) begin
      dat <= rdata; dval <= 1;
    end
    // Expected writes and pops, with their age.
    if (init) pw <= 0;
    else if (wtrig && !wr) begin
      pw <= 1; pwa <= a; pwd <= sh_next; pw_age <= 0;
    end else if (wr) pw <= 0;
    else if (pw) pw_age <= pw_age + 1'b1;
    if (init) pc <= 0;
    else if (wstart && !consume) begin
      pc <= 1; pca <= a; pc_age <= 0;
    end else if (consume) pc <= 0;
    else if (pc) pc_age <= pc_age + 1'b1;
  end

  // MISO: the bit the host samples at this rising edge of the pin. The
  // decoder has seen every earlier edge (SCK low and high are >= 3 clocks).
  wire sample = rise && !cs_n && !s_cs && is_rd && n == 32;
  wire [31:0] word = (wb == 0) ? dat : cur;
  wire exp_miso = word[31 - wb];

`ifdef WRITES
  always @(*) begin
    if (!init) begin
      // Only expected words, each within LAT clocks.
      if (wr) assert ((pw && addr == pwa && wdata == pwd)
                      || (!pw && wtrig && addr == a && wdata == sh_next));
      if (pw) assert (pw_age < LAT - 2);
    end
  end
`endif

`ifdef READS
  always @(*) begin
    if (!init) begin
      // Only in READ frames, one word ahead at most, in order.
      if (rd) assert (sframe && rd_ok && !ahead && addr == fa_now && !wr);
      // Each data word was fetched and had arrived before its first bit.
      if (sample && wb == 0) assert (ahead && dval);
    end
  end
`endif

`ifdef ASSUME_FETCH
  // The READS rules, proven in their own task, as assumptions.
  always @(*) begin
    if (!init) begin
      if (rd) assume (sframe && rd_ok && !ahead && addr == fa_now && !wr);
      if (sample && wb == 0) assume (ahead && dval);
    end
  end
`endif

`ifdef POPS
  always @(*) begin
    if (!init) begin
      // One per started word, with its address, within LAT clocks.
      if (consume) assert ((pc && addr == pca) || (!pc && wstart && addr == a));
      if (pc) assert (pc_age < LAT - 2);
    end
  end
`endif

`ifdef IDLE
  // MISO reads 0 once CS_N has been high for 4 clocks.
  always @(*) if (!init && csh_n >= 4) assert (!miso);
`endif

`ifdef MISO
  // MISO carries the word, MSB first, at every data bit.
  always @(*) if (!init && sample) assert (miso == exp_miso);
`endif

`ifdef COVER
  // Frames seen through the events they cause.
  reg wrote = 0, read1 = 0, popped = 0;
  always @(posedge clock) begin
    if (init) begin
      wrote <= 0; read1 <= 0; popped <= 0;
    end else begin
      if (wr) wrote <= 1;
      if (consume) popped <= 1;
      if (sample && wb == 31) read1 <= 1;
    end
  end
  always @(*) begin
    if (!init) begin
      // A full write frame: one word written, then CS_N high.
      cover (wrote && csh_n >= 4);
      // A full read frame: one word on MISO and popped, then CS_N high.
      cover (read1 && popped && csh_n >= 4);
      // A write of a word that is not all zero.
      cover (wr && wdata[31] && wdata[0] && addr == 16'h1102);
      // A frame aborted inside the address, and an unknown command byte.
      cover (cs_n && !cs_q && n > 8 && n < 24);
      cover (n == 24 && cmd == 8'h03);
    end
  end
`endif
endmodule
