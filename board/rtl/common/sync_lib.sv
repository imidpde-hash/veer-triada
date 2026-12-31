// =============================================================================
// sync_lib — базовые блоки синхронизации и антидребезга
//   sync_2ff    — двухтриггерный синхронизатор входа (ASYNC_REG)
//   reset_sync  — сброс: асинхронная установка, синхронное снятие
//   debounce    — антидребезг: вход считается сменившимся, если держится limit тактов
// =============================================================================

module sync_2ff #(
  parameter int unsigned WIDTH     = 1,
  parameter logic [WIDTH-1:0] RESET_VAL = '0
) (
  input  logic             clk,
  input  logic             rst_n,
  input  logic [WIDTH-1:0] d,
  output logic [WIDTH-1:0] q
);
  (* ASYNC_REG = "TRUE" *) logic [WIDTH-1:0] s1;
  (* ASYNC_REG = "TRUE" *) logic [WIDTH-1:0] s2;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      s1 <= RESET_VAL;
      s2 <= RESET_VAL;
    end else begin
      s1 <= d;
      s2 <= s1;
    end
  end
  assign q = s2;
endmodule


module reset_sync (
  input  logic clk,
  input  logic arst_n,
  output logic rst_n
);
  (* ASYNC_REG = "TRUE" *) logic r1;
  (* ASYNC_REG = "TRUE" *) logic r2;
  always_ff @(posedge clk or negedge arst_n) begin
    if (!arst_n) begin
      r1 <= 1'b0;
      r2 <= 1'b0;
    end else begin
      r1 <= 1'b1;
      r2 <= r1;
    end
  end
  assign rst_n = r2;
endmodule


module debounce #(
  parameter int unsigned CW = 24
) (
  input  logic          clk,
  input  logic          rst_n,
  input  logic          raw,
  input  logic [CW-1:0] limit,
  output logic          level,
  output logic          rise,
  output logic          fall
);
  logic          s;
  logic [CW-1:0] cnt;

  sync_2ff #(.WIDTH(1), .RESET_VAL(1'b0)) u_sync (
    .clk(clk), .rst_n(rst_n), .d(raw), .q(s)
  );

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      level <= 1'b0;
      cnt   <= '0;
      rise  <= 1'b0;
      fall  <= 1'b0;
    end else begin
      rise <= 1'b0;
      fall <= 1'b0;
      if (s == level) begin
        cnt <= '0;
      end else if (cnt >= limit) begin
        level <= s;
        cnt   <= '0;
        rise  <= s;
        fall  <= ~s;
      end else begin
        cnt <= cnt + 1'b1;
      end
    end
  end
endmodule
