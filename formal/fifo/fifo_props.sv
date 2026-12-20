// Formal properties of one engine FIFO (PLAN section 7, property list v0:
// "FIFOs never overflow or underflow, preserve order, and report levels
// correctly"). The design is the generated chameleon_engine_fifo.
//
// A shadow queue built from the spec (architecture.md 3.1, D-20, R18) runs
// beside the design: 2 entries of 32 bits; a push when full and a pop when
// empty are ignored, judged at the start of the clock; a push and a pop in
// the same clock both happen; flush empties the FIFO and wins over a push.
// Every clock the design's empty, full, level and head must match it.

module fifo_props (
    input clock,
    input clear,
    input flush,
    input push,
    input pop,
    input [31:0] push_data
);
  wire empty, full;
  wire [1:0] level;
  wire [31:0] head;

  chameleon_engine_fifo dut (
      .clock(clock), .clear(clear), .flush(flush), .push(push),
      .push_data(push_data), .pop(pop),
      .empty(empty), .full(full), .level(level), .head(head));

  // Start from reset: flops do not power up at 0 (CLAUDE.md, silicon).
  reg init = 1'b1;
  always @(posedge clock) init <= 1'b0;
  always @(*) if (init) assume (clear);

  // Shadow queue: q0 is the oldest entry.
  reg [31:0] q0, q1;
  reg [1:0] n;
  wire do_push = push && n != 2'd2;
  wire do_pop = pop && n != 2'd0;

  // The design's reset is asynchronous, so the queue's is too.
  always @(posedge clock or posedge clear) begin
    if (clear) begin
      n <= 2'd0;
    end else if (flush) begin
      n <= 2'd0;
    end else begin
      n <= n + do_push - do_pop;
      if (do_pop) q0 <= q1;
      if (do_push) begin
        case (n - do_pop)
          2'd0: q0 <= push_data;
          default: q1 <= push_data;
        endcase
      end
    end
  end

  always @(posedge clock) begin
    if (!init) begin
      assert (n <= 2'd2);
      assert (level == n);
      assert (empty == (n == 2'd0));
      assert (full == (n == 2'd2));
      if (n != 2'd0) assert (head == q0);
    end
  end

  // Reachability: the interesting cases are not vacuous.
  always @(posedge clock) begin
    if (!init) begin
      cover (full);
      cover (full && push && !pop && !flush);         // ignored push
      cover (empty && pop && !push && !flush);        // ignored pop
      cover (n == 2'd1 && push && pop && !flush);     // push and pop together
      cover (full && flush && push);                  // flush beats push
    end
  end
endmodule
