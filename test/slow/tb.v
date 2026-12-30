`default_nettype none
`timescale 1ns / 1ps

/* The chip tests with slow wires. Same ports as ../tb.v, so every chip test runs in it unchanged.

   A line with a pull-up falls at once and rises slowly: it crosses the threshold of an input a set time after the
   last device let it go. The tests join the two sides of a line in Python, without any delay. This adds the delay
   on both sides of the chip:

     in[i]   the chip sees input i go high in[i] clocks after the line of the test went high,
     out[d]  the test sees driver d let go out[d] clocks after the chip did.

   With both on one line, a rise that follows from the chip's own release has had its delay on the way out, and gets
   none on the way in (`paid`). A line that somebody drives high rises at once: the chip on its own outputs, and a
   device of the test only if its wire is not in the file of delays.

   Inputs are 0 to 7 for ui_in and 8 to 15 for uio_in. Drivers are 0 to 7 for uo_out (a transistor on it pulls the
   line low while the pin is `pull`), and 8 to 15 for uio. The file +slow=FILE has 48 hex words: in[16], out[16], and
   for each driver the mask of the inputs on its line, with bit 16 for `pull`.

   +noise=N adds noise with a sigma of N thousandths of the supply, new in each clock, while a late line rises for the
   chip. The rise is that of a resistor and a capacitor, and it is at the threshold of 70 % after in[i] clocks. After a
   release by the chip itself the line starts at the threshold, so the first half of that noise is missing.
   Without +noise nothing changes. +seed=N chooses the noise.

   +falls=FILE writes the clock of each falling edge of each input, to measure the rate of a bus.
   +watch=FILE writes which driver and input look like one line in this test: see the end. */
module tb ();
  reg clk;
  reg rst_n;
  reg ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  reg [31:0] file [0:47];
  reg [4095:0] name;                    // 512 characters. A longer one is cut, and then the file is not found
  integer there;
  integer n, noise = 0, seed = 1;
  initial begin
    for (n = 0; n < 48; n = n + 1) file[n] = 0;
    if ($value$plusargs("slow=%s", name)) begin
      there = $fopen(name, "r");
      if (there == 0) $fatal(1, "no file with the delays: %0s", name);
      $fclose(there);
      $readmemh(name, file);
    end
    if (!$value$plusargs("noise=%d", noise)) noise = 0;
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
  end

  wire [15:0] line = {uio_in, ui_in};
  wire [7:0] uo_core, uio_core, oe_core;
  wire [15:0] seen;                       // what the chip reads
  wire [15:0] ended;                      // driver d lets go now, as the test sees it
  reg [15:0] paid [0:2];                  // inputs whose next rise had its delay already

  genvar i, d;
  generate
    for (i = 0; i < 16; i = i + 1) begin : input_side
      reg [31:0] since = 32'hffff_ffff;
      wire free = paid[0][i] | paid[1][i] | paid[2][i];
      reg above = 0;                      // with noise: is the line over the threshold in this clock?
      real level;
      assign seen[i] = noise != 0 && file[i] != 0 ? (line[i] === 1'b1 ? above : line[i]) : line[i] === 1'b1 ? (file[i] == 0 || since >= file[i] || (since == 0 && free)) : line[i];
      always @(posedge clk)
        if (line[i] !== 1'b1) since <= 0;
        else if (since == 0 && free) since <= noise != 0 ? file[i] : 32'hffff_ffff;
        else if (since != 32'hffff_ffff) since <= since + 1;
      always @(posedge clk) if (noise != 0 && file[i] != 0) begin
        level = line[i] !== 1'b1 ? 0.0 : since == 0 && free ? 0.7 :
                since > 20 * file[i] ? 1.0 : 1.0 - $pow(0.3, (since + 1.0) / file[i]);
        above <= level * 1.0e6 + $dist_normal(seed, 0, noise * 1000) > 0.7e6;
      end
    end
    for (d = 0; d < 16; d = d + 1) begin : driver
      wire pull = d < 8 ? uo_core[d & 7] === file[32 + d][16] : oe_core[d & 7] === 1'b1 && uio_core[d & 7] === 1'b0;
      wire high = d >= 8 && oe_core[d & 7] === 1'b1 && uio_core[d & 7] === 1'b1;
      reg [31:0] hold = 0;
      wire late = hold != 0 && !high;
      always @(posedge clk) hold <= pull ? file[16 + d] : high || hold == 0 ? 0 : hold - 1;
      assign ended[d] = hold == 1 && !pull && !high;
      if (d < 8) assign uo_out[d] = late ? file[32 + d][16] : uo_core[d];
      else begin
        assign uio_oe[d - 8] = late | oe_core[d - 8];
        assign uio_out[d - 8] = late ? 1'b0 : uio_core[d - 8];
      end
    end
  endgenerate

  integer k;
  reg [15:0] now;
  always @(posedge clk) begin
    now = 0;
    for (k = 0; k < 16; k = k + 1) if (ended[k]) now = now | file[32 + k][15:0];
    paid[0] <= now;
    paid[1] <= paid[0];
    paid[2] <= paid[1];
  end
  initial begin paid[0] = 0; paid[1] = 0; paid[2] = 0; end

  tt_um_vignesh_nagarajan_vn_chameleon user_project (
      .ui_in  (seen[7:0]),
      .uo_out (uo_core),
      .uio_in (seen[15:8]),
      .uio_out(uio_core),
      .uio_oe (oe_core),
      .ena    (ena),
      .clk    (clk),
      .rst_n  (rst_n)
  );

  integer falls = 0, clock = 0, e;
  reg [15:0] prior = 0;
  initial if ($value$plusargs("falls=%s", name)) begin
    falls = $fopen(name, "w");
    if (falls == 0) $fatal(1, "cannot write %0s", name);
  end
  always @(posedge clk) begin
    clock <= clock + 1;
    if (falls != 0 && line !== prior) begin
      for (e = 0; e < 16; e = e + 1) if (prior[e] === 1'b1 && line[e] === 1'b0) $fdisplay(falls, "%0d %0d", e, clock);
      prior <= line;
    end
  end

  // Which driver and which input are one line? While the driver pulls, the input is low, two clocks later at the
  // latest. It is high at some other time. Drivers here: 0 to 7 uo low, 8 to 15 uio low, 16 to 23 uo high.
  // `alone`: at some time the input is low and the driver does not pull, so somebody else does.
  integer pulls [0:23], drives [0:23], w, v, f;
  reg [15:0] against [0:23], alone [0:23], highs, zero;
  reg [23:0] p, p1, p2, p3, all, none;
  reg [111:0] was;
  reg watching = 0;
  initial if ($value$plusargs("watch=%s", name)) begin
    watching = 1; p1 = 0; p2 = 0; p3 = 0; highs = 0; was = 0;
    for (w = 0; w < 24; w = w + 1) begin against[w] = 0; alone[w] = 0; pulls[w] = 0; drives[w] = 0; end
  end
  always @(posedge clk) if (watching && rst_n === 1'b1) begin
    p = {uo_core, oe_core & ~uio_core, ~uo_core};
    if ({p, p1, p2, p3, line} !== was) begin
      was = {p, p1, p2, p3, line};
      all = p & p1 & p2 & p3; none = ~(p | p1 | p2 | p3);
      for (v = 0; v < 16; v = v + 1) begin zero[v] = line[v] === 1'b0; if (line[v] === 1'b1) highs[v] = 1; end
      for (w = 0; w < 24; w = w + 1) begin
        if (p[w] === 1'b1 && p1[w] === 1'b0) pulls[w] = pulls[w] + 1;
        if (w >= 8 && w < 16 && (oe_core[w & 7] & uio_core[w & 7]) === 1'b1) drives[w] = drives[w] + 1;
        if (all[w] === 1'b1) against[w] = against[w] | ~zero;
        if (none[w] === 1'b1) alone[w] = alone[w] | zero;
      end
    end
    p3 = p2; p2 = p1; p1 = p;
  end
  final if (watching) begin
    f = $fopen(name, "a");
    for (w = 0; w < 24; w = w + 1) for (v = 0; v < 16; v = v + 1)
      if (pulls[w] > 1 && highs[v] && !against[w][v])
        $fdisplay(f, "%0d %0d pulls %0d alone %0d drives %0d", w, v, pulls[w], alone[w][v], drives[w]);
    $fclose(f);
  end
endmodule
