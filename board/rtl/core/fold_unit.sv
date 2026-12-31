// =============================================================================
// fold_unit — последовательный блок свёрток для команд FOLD k и NFOLD k
//   FOLD : x mod (2^k - 1) — сумма k-битных кусков с кольцевым переносом
//   NFOLD: x mod (2^k + 1) — знакопеременная сумма кусков ("вторая петля восьмёрки")
// Один кусок за такт, затем нормализация (до нескольких тактов). Задержка
// зависит от k и от числа значащих битов x — как у настоящего блока.
// Эталон: ring.fold / ring.nfold (Triada Ф0). Для k >= 32 ответ готов сразу.
// =============================================================================
module fold_unit
  import triada_pkg::*;
(
  input  logic       clk,
  input  logic       rst_n,
  input  logic       start_i,
  input  logic       neg_i,     // 0: FOLD, 1: NFOLD
  input  word_t      x_i,
  input  logic [7:0] k_i,       // 1..255 (k = 0 отсекается декодером ядра)
  output logic       busy_o,
  output logic       done_o,    // однотактный импульс, результат в r_o
  output word_t      r_o,
  output logic [7:0] lat_o      // сколько тактов заняла последняя операция
);
  typedef enum logic [1:0] { F_IDLE, F_ACC, F_NORM, F_DONE } fst_e;
  fst_e st;

  logic [4:0]          k;      // 1..31 в рабочих состояниях
  logic                neg;
  word_t               xr;     // ещё не сложенные куски
  logic [39:0]         s;      // циклическая сумма
  logic signed [41:0]  ss;     // знакопеременная сумма
  logic                minus;  // знак следующего куска для NFOLD
  logic [7:0]          lat;

  logic [39:0]        m;       // 2^k - 1
  logic signed [41:0] mm;      // 2^k + 1
  word_t              chunk;
  assign m     = (40'd1 << k) - 40'd1;
  assign mm    = $signed((42'd1 << k) + 42'd1);
  assign chunk = xr & m[31:0];

  assign busy_o = (st != F_IDLE);
  assign lat_o  = lat;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st     <= F_IDLE;
      k      <= 5'd1;
      neg    <= 1'b0;
      xr     <= '0;
      s      <= '0;
      ss     <= '0;
      minus  <= 1'b0;
      done_o <= 1'b0;
      r_o    <= '0;
      lat    <= '0;
    end else begin
      done_o <= 1'b0;
      case (st)
        F_IDLE: begin
          if (start_i) begin
            neg   <= neg_i;
            xr    <= x_i;
            s     <= '0;
            ss    <= '0;
            minus <= 1'b0;
            lat   <= 8'd1;
            if (k_i >= 8'd32) begin
              // модуль больше любого 32-битного слова: x mod m = x,
              // кроме FOLD 32 от "всех единиц" (= модуль) -> 0
              r_o <= (!neg_i && k_i == 8'd32 && (&x_i)) ? '0 : x_i;
              st  <= F_DONE;
            end else begin
              k  <= k_i[4:0];
              st <= F_ACC;
            end
          end
        end
        F_ACC: begin
          lat <= lat + 8'd1;
          if (xr == '0) begin
            st <= F_NORM;
          end else begin
            if (!neg) s <= s + 40'(chunk);
            else if (minus) ss <= ss - $signed(42'(chunk));
            else ss <= ss + $signed(42'(chunk));
            minus <= ~minus;
            xr    <= xr >> k;
          end
        end
        F_NORM: begin
          lat <= lat + 8'd1;
          if (!neg) begin
            if (s > m) begin
              s <= (s & m) + (s >> k);
            end else begin
              r_o <= (s == m) ? '0 : s[31:0];
              st  <= F_DONE;
            end
          end else begin
            if (ss < 0) ss <= ss + mm;
            else if (ss >= mm) ss <= ss - mm;
            else begin
              r_o <= ss[31:0];
              st  <= F_DONE;
            end
          end
        end
        F_DONE: begin
          done_o <= 1'b1;
          st     <= F_IDLE;
        end
        default: st <= F_IDLE;
      endcase
    end
  end
endmodule
