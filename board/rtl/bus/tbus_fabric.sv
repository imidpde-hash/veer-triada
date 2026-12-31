// =============================================================================
// tbus_fabric — системная шина платы: три мастера, четыре ведомых.
//   Мастера: 0 — хост (мост JTAG/AXI, наивысший приоритет), 1 — окно ядра Triada,
//            2 — пиксельный движок.
//   Ведомые: 0 — ядро (DMEM/IMEM/регистры ядра, 0x1000_0000),
//            1 — регистры платы (CSR, 0x4000_0000),
//            2 — память (SDRAM-подобная, 0x8000_0000, 64 КБ),
//            3 — видеопамять (0x9000_0000, 16 КБ).
//   Одна транзакция в обработке. Конечный автомат: IDLE -> ISSUE -> WAIT -> RESP.
//   Запрос ведомому удерживается с ISSUE до ack; ack мастеру — импульс в RESP.
//   Адрес вне карт — DECERR (err) без обращения к ведомым.
// =============================================================================
module tbus_fabric
  import triada_pkg::*;
(
  input  logic        clk,
  input  logic        rst_n,
  // мастер 0: хост
  input  logic        h_req,
  input  logic        h_we,
  input  logic [31:0] h_addr,
  input  logic [63:0] h_wdata,
  input  logic [7:0]  h_be,
  output logic        h_ack,
  output logic [63:0] h_rdata,
  output logic        h_err,
  // мастер 1: окно ядра (адрес — 16-битный операнд ядра)
  input  logic        c_req,
  input  logic        c_we,
  input  logic [15:0] c_addr,
  input  logic [31:0] c_wdata,
  output logic        c_ack,
  output logic [31:0] c_rdata,
  output logic        c_err,
  // мастер 2: пиксельный движок
  input  logic        p_req,
  input  logic        p_we,
  input  logic [31:0] p_addr,
  input  logic [63:0] p_wdata,
  input  logic [7:0]  p_be,
  output logic        p_ack,
  output logic        p_err,
  // ведомые
  output logic [3:0]  s_req,
  output logic        s_we,
  output logic [31:0] s_addr,
  output logic [63:0] s_wdata,
  output logic [7:0]  s_be,
  input  logic [3:0]  s_ack,
  input  logic [3:0]  s_err,
  input  logic [63:0] s_rd0,
  input  logic [63:0] s_rd1,
  input  logic [63:0] s_rd2,
  input  logic [63:0] s_rd3
);
  localparam logic [1:0] F_IDLE  = 2'd0;
  localparam logic [1:0] F_ISSUE = 2'd1;
  localparam logic [1:0] F_WAIT  = 2'd2;
  localparam logic [1:0] F_RESP  = 2'd3;

  logic [1:0]  fs;
  logic [1:0]  mst;
  logic        t_we;
  logic [31:0] t_addr;
  logic [63:0] t_wdata;
  logic [7:0]  t_be;
  logic [63:0] t_rdata;
  logic        t_err;

  // декодер адресов
  logic [1:0] dsel;
  logic       dok;
  always_comb begin
    dok  = 1'b1;
    dsel = 2'd0;
    if (t_addr[31:24] == 8'h10)            dsel = 2'd0;   // ядро: локальный адрес = t_addr[23:0]
    else if (t_addr[31:12] == 20'h40000)   dsel = 2'd1;   // CSR
    else if (t_addr[31:16] == 16'h8000)    dsel = 2'd2;   // память
    else if (t_addr[31:14] == 18'h24000)   dsel = 2'd3;   // видеопамять
    else                                   dok  = 1'b0;
  end

  // адрес ядра -> глобальный адрес шины
  function automatic logic [31:0] core_addr(input logic [15:0] a);
    if (a >= CORE_RAM_LO && a <= CORE_RAM_HI)
      return MAP_RAM_BASE + ({16'd0, a - CORE_RAM_LO} << 3);
    else if (a >= CORE_IO_LO)
      return MAP_CSR_BASE + ({16'd0, a - CORE_IO_LO} << 3);
    else
      return 32'hFFFF_FFFF;
  endfunction

  logic [63:0] rd_sel;
  logic        err_sel, ack_sel;
  always_comb begin
    case (dsel)
      2'd0: begin rd_sel = s_rd0; err_sel = s_err[0]; ack_sel = s_ack[0]; end
      2'd1: begin rd_sel = s_rd1; err_sel = s_err[1]; ack_sel = s_ack[1]; end
      2'd2: begin rd_sel = s_rd2; err_sel = s_err[2]; ack_sel = s_ack[2]; end
      default: begin rd_sel = s_rd3; err_sel = s_err[3]; ack_sel = s_ack[3]; end
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      fs      <= F_IDLE;
      mst     <= 2'd0;
      t_we    <= 1'b0;
      t_addr  <= '0;
      t_wdata <= '0;
      t_be    <= '0;
      t_rdata <= '0;
      t_err   <= 1'b0;
    end else begin
      case (fs)
        F_IDLE: begin
          if (h_req) begin
            mst     <= 2'd0;
            t_we    <= h_we;
            t_addr  <= h_addr;
            t_wdata <= h_wdata;
            t_be    <= h_be;
            fs      <= F_ISSUE;
          end else if (c_req) begin
            mst     <= 2'd1;
            t_we    <= c_we;
            t_addr  <= core_addr(c_addr);
            t_wdata <= {32'd0, c_wdata};
            t_be    <= 8'h0F;
            fs      <= F_ISSUE;
          end else if (p_req) begin
            mst     <= 2'd2;
            t_we    <= p_we;
            t_addr  <= p_addr;
            t_wdata <= p_wdata;
            t_be    <= p_be;
            fs      <= F_ISSUE;
          end
        end

        F_ISSUE: begin
          if (!dok) begin
            t_rdata <= '0;
            t_err   <= 1'b1;
            fs      <= F_RESP;
          end else begin
            fs <= F_WAIT;
          end
        end

        F_WAIT: begin
          if (ack_sel) begin
            t_rdata <= rd_sel;
            t_err   <= err_sel;
            fs      <= F_RESP;
          end
        end

        F_RESP: begin
          fs <= F_IDLE;
        end

        default: fs <= F_IDLE;
      endcase
    end
  end

  // ответы мастерам
  wire resp = (fs == F_RESP);
  assign h_ack   = resp && (mst == 2'd0);
  assign h_rdata = t_rdata;
  assign h_err   = t_err;
  assign c_ack   = resp && (mst == 2'd1);
  assign c_rdata = t_rdata[31:0];
  assign c_err   = t_err;
  assign p_ack   = resp && (mst == 2'd2);
  assign p_err   = t_err;

  // запросы ведомым
  wire issuing = (fs == F_ISSUE) || (fs == F_WAIT);
  assign s_req[0] = issuing && dok && (dsel == 2'd0);
  assign s_req[1] = issuing && dok && (dsel == 2'd1);
  assign s_req[2] = issuing && dok && (dsel == 2'd2);
  assign s_req[3] = issuing && dok && (dsel == 2'd3);
  assign s_we    = t_we;
  assign s_addr  = t_addr;
  assign s_wdata = t_wdata;
  assign s_be    = t_be;

endmodule
