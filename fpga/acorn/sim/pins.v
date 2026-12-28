// A second top beside test/tb.v: writes all pins of the chip to $PIN_TRACE.txt while the chip tests run,
// one line a change: for how many clocks, then rst_n, uio_in, ui_in, uio_oe, uio_out and uo_out in binary.
// The values are those just before the clock edge. record.py uses it, and test/ stays as it is.
module pins;
  integer f, n = 0;
  string name;
  reg [40:0] now, old;
  initial begin
    if (!$value$plusargs("pins=%s", name)) name = "pins.txt";
    f = $fopen(name, "w");
  end
  always @(posedge tb.clk) begin
    now = {tb.rst_n, tb.uio_in, tb.ui_in, tb.uio_oe, tb.uio_out, tb.uo_out};
    if (n != 0 && now === old) n = n + 1;
    else begin
      if (n != 0) $fwrite(f, "%0d %b\n", n, old);
      old = now;
      n = 1;
    end
  end
  final begin
    if (n != 0) $fwrite(f, "%0d %b\n", n, old);
    $fclose(f);
  end
endmodule
