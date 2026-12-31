// =============================================================================
// sdram_ctrl — контроллер SDRAM-подобного чипа (sdram_chip).
//   * открытая страница: ACT -> RD/WR; конфликт строки: PRE -> ACT;
//   * тайминги из CSR: tRP (PRE), tRCD (ACT->RD/WR), CL (чтение), tRFC (REF);
//   * периодическое обновление: каждые t_refi тактов, всем банкам сразу (PRE all, REF);
//   * протокол шины: req удерживается до ack; ack — однотактный импульс.
// Все интервалы выдерживаются "не менее" заданного (на 1 такт консервативнее).
// =============================================================================
module sdram_ctrl (
  input  logic        clk,
  input  logic        rst_n,
  // шина (req удерживается до ack)
  input  logic        req,
  input  logic        we,
  input  logic [12:0] idx,        // индекс 64-битного слова: {банк[1:0], строка[7:0], столбец[2:0]}
  input  logic [63:0] wdata,
  input  logic [7:0]  be,
  output logic        ack,
  output logic [63:0] rdata,
  // параметры (CSR)
  input  logic        refresh_en,
  input  logic [15:0] t_refi,
  input  logic [7:0]  t_rcd,
  input  logic [7:0]  t_rp,
  input  logic [7:0]  t_rfc,
  input  logic [1:0]  cl,
  // выводы чипа
  output logic [2:0]  cmd,
  output logic [1:0]  ba,
  output logic [12:0] a,
  output logic [63:0] dq_wr,
  output logic [7:0]  dqm,
  input  logic [63:0] dq_rd,
  // статистика
  output logic        busy,
  output logic [31:0] n_acc,
  output logic [31:0] n_ref
);
  localparam logic [3:0] S_IDLE = 4'd0;
  localparam logic [3:0] S_PRE  = 4'd1;
  localparam logic [3:0] S_WPRE = 4'd2;
  localparam logic [3:0] S_ACT  = 4'd3;
  localparam logic [3:0] S_WRCD = 4'd4;
  localparam logic [3:0] S_RW   = 4'd5;
  localparam logic [3:0] S_WCL  = 4'd6;
  localparam logic [3:0] S_ACK  = 4'd7;
  localparam logic [3:0] S_RPRE = 4'd8;
  localparam logic [3:0] S_WRPRE= 4'd9;
  localparam logic [3:0] S_REF  = 4'd10;
  localparam logic [3:0] S_WRFC = 4'd11;

  logic [3:0]  st;
  logic [7:0]  wcnt;
  logic [15:0] rtimer;
  logic        ref_pend;
  logic        l_we;
  logic [12:0] l_idx;
  logic [63:0] l_wd;
  logic [7:0]  l_be;
  logic [3:0]  open_v;
  logic [7:0]  open_row [0:3];
  logic [63:0] rdata_q;
  logic        ack_q;

  wire [1:0] l_bank = l_idx[12:11];
  wire [7:0] l_row  = l_idx[10:3];
  wire [2:0] l_col  = l_idx[2:0];

  // выводы чипа: комбинационно из состояния
  always_comb begin
    cmd   = 3'd0;
    ba    = l_bank;
    a     = '0;
    dq_wr = l_wd;
    dqm   = 8'h00;
    case (st)
      S_PRE: begin
        cmd = 3'd4;                       // PRE одного банка
      end
      S_RPRE: begin
        cmd = 3'd4; a = 13'h0400; ba = 2'd0;   // PRE всех банков (A10 = 1)
      end
      S_ACT: begin
        cmd = 3'd1; a = {5'd0, l_row};
      end
      S_RW: begin
        a = {10'd0, l_col};
        if (l_we) begin
          cmd = 3'd3;
          dqm = ~l_be;                    // 1 = байт не записывается
        end else begin
          cmd = 3'd2;
        end
      end
      S_REF: begin
        cmd = 3'd5;
      end
      default: cmd = 3'd0;
    endcase
  end

  assign busy = (st != S_IDLE);
  assign ack  = ack_q;
  assign rdata = rdata_q;

  integer oi;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st       <= S_IDLE;
      wcnt     <= '0;
      rtimer   <= '0;
      ref_pend <= 1'b0;
      l_we     <= 1'b0;
      l_idx    <= '0;
      l_wd     <= '0;
      l_be     <= '0;
      open_v   <= '0;
      for (oi = 0; oi < 4; oi++) open_row[oi] <= '0;
      rdata_q  <= '0;
      ack_q    <= 1'b0;
      n_acc    <= '0;
      n_ref    <= '0;
    end else begin
      ack_q <= 1'b0;

      // таймер обновления: по истечении t_refi запрос обновления ставится в очередь
      if (refresh_en) begin
        if (rtimer == 16'd0) begin
          ref_pend <= 1'b1;
          rtimer   <= t_refi;
        end else begin
          rtimer <= rtimer - 16'd1;
        end
      end

      case (st)
        S_IDLE: begin
          if (refresh_en && ref_pend) begin
            st <= S_RPRE;
          end else if (req) begin
            l_we  <= we;
            l_idx <= idx;
            l_wd  <= wdata;
            l_be  <= be;
            n_acc <= n_acc + 32'd1;
            if (open_v[idx[12:11]] && (open_row[idx[12:11]] == idx[10:3])) begin
              st <= S_RW;                 // попадание в открытую строку
            end else if (open_v[idx[12:11]]) begin
              st <= S_PRE;                // конфликт строк: закрыть и открыть новую
            end else begin
              st <= S_ACT;                // банк закрыт
            end
          end
        end

        S_PRE: begin
          open_v[l_bank] <= 1'b0;
          st   <= S_WPRE;
          wcnt <= (t_rp == 8'd0) ? 8'd0 : t_rp - 8'd1;
        end

        S_WPRE: begin
          if (wcnt == 8'd0) st <= S_ACT;
          else              wcnt <= wcnt - 8'd1;
        end

        S_ACT: begin
          open_v[l_bank]   <= 1'b1;
          open_row[l_bank] <= l_row;
          st   <= S_WRCD;
          wcnt <= (t_rcd == 8'd0) ? 8'd0 : t_rcd - 8'd1;
        end

        S_WRCD: begin
          if (wcnt == 8'd0) st <= S_RW;
          else              wcnt <= wcnt - 8'd1;
        end

        S_RW: begin
          if (l_we) begin
            ack_q <= 1'b1;
            st    <= S_ACK;
          end else begin
            st   <= S_WCL;
            wcnt <= (cl == 2'd3) ? 8'd2 : 8'd1;   // CL - 1 ожиданий, затем выборка
          end
        end

        S_WCL: begin
          if (wcnt == 8'd0) begin
            rdata_q <= dq_rd;
            ack_q   <= 1'b1;
            st      <= S_ACK;
          end else begin
            wcnt <= wcnt - 8'd1;
          end
        end

        S_ACK: begin
          st <= S_IDLE;
        end

        S_RPRE: begin
          open_v <= 4'd0;
          st     <= S_WRPRE;
          wcnt   <= (t_rp == 8'd0) ? 8'd0 : t_rp - 8'd1;
        end

        S_WRPRE: begin
          if (wcnt == 8'd0) st <= S_REF;
          else              wcnt <= wcnt - 8'd1;
        end

        S_REF: begin
          n_ref <= n_ref + 32'd1;
          st    <= S_WRFC;
          wcnt  <= (t_rfc == 8'd0) ? 8'd0 : t_rfc - 8'd1;
        end

        S_WRFC: begin
          if (wcnt == 8'd0) begin
            st       <= S_IDLE;
            ref_pend <= 1'b0;
          end else begin
            wcnt <= wcnt - 8'd1;
          end
        end

        default: st <= S_IDLE;
      endcase
    end
  end

endmodule
