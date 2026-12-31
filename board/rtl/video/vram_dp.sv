// =============================================================================
// vram_dp — видеопамять: истинно двухпортовая, два независимых такта.
//   Порт A (clk_a, такт ядра/шины): запись с байтовыми масками, чтение за 1 такт.
//   Порт B (clk_b, пиксельный такт): чтение за 1 такт.
// Чтение и запись разными тактами дают реальный эффект разрыва кадра (tearing):
// развёртка может показать смесь старого и нового кадра, как на настоящей плате.
// =============================================================================
module vram_dp #(
  parameter int unsigned AW = 11
) (
  input  logic          clk_a,
  input  logic          we_a,
  input  logic [AW-1:0] addr_a,
  input  logic [63:0]   wdata_a,
  input  logic [7:0]    be_a,
  output logic [63:0]   rdata_a,
  input  logic          clk_b,
  input  logic [AW-1:0] addr_b,
  output logic [63:0]   rdata_b
);
  logic [63:0] mem [0:(1 << AW) - 1];

  always_ff @(posedge clk_a) begin
    if (we_a) begin
      for (int i = 0; i < 8; i++) begin
        if (be_a[i]) mem[addr_a][8*i +: 8] <= wdata_a[8*i +: 8];
      end
    end
    rdata_a <= mem[addr_a];
  end

  always_ff @(posedge clk_b) begin
    rdata_b <= mem[addr_b];
  end

endmodule
