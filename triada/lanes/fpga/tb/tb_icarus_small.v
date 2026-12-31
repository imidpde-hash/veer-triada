// Small Icarus testbench for the synthesized netlist: K lanes, known data, compare with expected sum.
`timescale 1ns/1ps
module tb;
  localparam K = 16, AW = 9;
  reg clk = 0, rst = 1, wr_en = 0, start = 0;
  reg [3:0] wr_lane = 0; reg [AW-1:0] wr_addr = 0; reg [31:0] wr_data = 0; reg [AW:0] len = 0;
  wire busy, done, check_ok; wire [31:0] result;
  fpga_top dut(.clk(clk), .rst(rst), .wr_en(wr_en), .wr_lane(wr_lane), .wr_addr(wr_addr), .wr_data(wr_data),
               .start(start), .len(len), .busy(busy), .done(done), .result(result), .check_ok(check_ok));
  always #5 clk = ~clk;
  integer lane, a, t, errors; reg [63:0] exact; reg [31:0] v; reg [31:0] exp_v;
  initial begin
    errors = 0;
    repeat (6) @(posedge clk); rst = 0;
    for (t = 0; t < 3; t = t + 1) begin
      exact = 0;
      len = (t == 0) ? 2 : (t == 1) ? 5 : 9;
      for (lane = 0; lane < K; lane = lane + 1)
        for (a = 0; a < len + 1; a = a + 1) begin
          v = (t == 1) ? 32'hFFFFFFFF : (32'h9E3779B9 * (lane * 37 + a + 1 + t * 1000));
          @(negedge clk); wr_en = 1; wr_lane = lane; wr_addr = a; wr_data = v;
          if (a < len) exact = exact + v;
        end
      @(negedge clk); wr_en = 0;
      exp_v = exact % 64'hFFFFFFFF;
      @(negedge clk); start = 1; @(negedge clk); start = 0;
      wait (done == 1);
      @(negedge clk);
      $display("test %0d len=%0d exp_v=%08h got=%08h check_ok=%0d %s", t, len, exp_v, result, check_ok,
               (result == exp_v && check_ok) ? "PASS" : "FAIL");
      if (!(result == exp_v && check_ok)) errors = errors + 1;
    end
    $display("ICARUS GATE-LEVEL ecp5 K=16: %0d errors", errors);
    $finish;
  end
endmodule
