// =============================================================================
// pixel_engine — пиксельный движок (DMA-мастер шины): вычисляет кадр 64x36 и пишет
// RGBA32 в видеопамять по адресам 0x9000_0000 + 4*индекс.
// Ядра — те же формулы, что в прототипе triada_systemverilog_verilator_digital_twin.tsx
// (функция executeDpiCKernel):
//   0 hash     — 64-битный LCG-миксер + байтовая проекция в цвет
//   1 wave     — квантовая интерференция: фаза от расстояния до центра (32,18)
//   2 sbox     — лавинное перемешивание SplitMix64 с полным 64-битным результатом
// Отличия от прототипа: вход payload XOR номер кадра (в прототипе — ещё байт RAM);
// счётчик такта увеличивается на кадр (в прототипе — на шаг), это задокументировано.
// Протокол шины: m_req удерживается до m_ack.
// =============================================================================
module pixel_engine
  import triada_pkg::*;
(
  input  logic        clk,
  input  logic        rst_n,
  input  logic        start,          // импульс: начать кадр
  input  logic        continuous,     // 1: повторять кадры
  input  logic [1:0]  kernel,
  input  logic [63:0] payload,
  input  logic [63:0] mult,
  output logic        busy,
  output logic [31:0] frames,
  output logic [31:0] kcyc,
  output logic [11:0] pix_idx,
  output logic        m_req,
  output logic        m_we,
  output logic [31:0] m_addr,
  output logic [63:0] m_wdata,
  output logic [7:0]  m_be,
  input  logic        m_ack,
  input  logic        m_err,
  output logic [31:0] errs
);
  localparam logic [1:0] P_IDLE = 2'd0;
  localparam logic [1:0] P_CALC = 2'd1;
  localparam logic [1:0] P_REQ  = 2'd2;
  localparam logic [1:0] P_NEXT = 2'd3;
  localparam logic [11:0] LAST_PIX = 12'd2303;   // 64 * 36 - 1

  logic [1:0]  st;
  logic [11:0] idx;
  logic [31:0] rgba_q;

  // ядро: цвет одного пикселя по входу raw, множителю mul, такту cyc и координатам
  function automatic logic [31:0] kernel_rgba(
      input logic [1:0]  sel,
      input logic [63:0] raw,
      input logic [63:0] mul,
      input logic [31:0] cyc,
      input logic [5:0]  x,
      input logic [5:0]  y
  );
    logic [63:0] s64, z, seed, pidx;
    logic [7:0]  r, g, b;
    logic [31:0] dx, dy, dsq, phase;
    begin
      case (sel)
        2'd0: begin
          s64 = raw * mul + 64'h1405_7B7E_F767_814F;
          s64 = s64 ^ ({32'd0, cyc} << 16) ^ ({58'd0, x} << 8) ^ {58'd0, y};
          r = s64[31:24] ^ ({2'b00, x} << 2);
          g = s64[23:16] ^ ({2'b00, y} * 8'd7);
          b = s64[15:8] + 8'(cyc * 32'd3);
          kernel_rgba = {r, g, b, 8'hFF};
        end
        2'd1: begin
          dx    = {26'd0, x} - 32'd32;
          dy    = {26'd0, y} - 32'd18;
          dsq   = dx * dx + dy * dy;
          phase = dsq * 32'd4 - cyc * 32'd9 + {24'd0, raw[7:0]};
          r = phase[7:0] ^ ({2'b00, x} * 8'd3);
          g = phase[9:2] ^ dsq[7:0];
          b = ~phase[7:0];
          kernel_rgba = {r, g, b, 8'hFF};
        end
        default: begin
          pidx = {52'd0, y, x};          // x + 64*y
          seed = raw ^ (pidx * mul) ^ {32'd0, cyc};
          z = seed + 64'h9E37_79B9_7F4A_7C15;
          z = (z ^ (z >> 30)) * 64'hBF58_476D_1CE4_E5B9;
          z = (z ^ (z >> 27)) * 64'h94D0_49BB_1331_11EB;
          z = z ^ (z >> 31);
          kernel_rgba = {z[31:8], 8'hFF};
        end
      endcase
    end
  endfunction

  logic [31:0] kin;
  assign kin = kcyc;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st      <= P_IDLE;
      idx     <= '0;
      rgba_q  <= '0;
      frames  <= '0;
      kcyc    <= '0;
      errs    <= '0;
    end else begin
      case (st)
        P_IDLE: begin
          if (start) begin
            idx <= '0;
            st  <= P_CALC;
          end
        end

        P_CALC: begin
          rgba_q <= kernel_rgba(kernel, payload ^ {32'd0, kin}, mult, kin,
                                idx[5:0], idx[11:6]);
          st     <= P_REQ;
        end

        P_REQ: begin
          if (m_ack) begin
            if (m_err) errs <= errs + 32'd1;
            st <= P_NEXT;
          end
        end

        P_NEXT: begin
          if (idx == LAST_PIX) begin
            frames <= frames + 32'd1;
            kcyc   <= kcyc + 32'd1;
            if (continuous) begin
              idx <= '0;
              st  <= P_CALC;
            end else begin
              st  <= P_IDLE;
            end
          end else begin
            idx <= idx + 12'd1;
            st  <= P_CALC;
          end
        end

        default: st <= P_IDLE;
      endcase
    end
  end

  assign busy     = (st != P_IDLE);
  assign pix_idx  = idx;
  assign m_req    = (st == P_REQ);
  assign m_we     = 1'b1;
  assign m_addr   = MAP_VRAM_BASE + {18'd0, idx, 2'b00};
  assign m_wdata  = {rgba_q, rgba_q};
  assign m_be     = m_addr[2] ? 8'hF0 : 8'h0F;

endmodule
