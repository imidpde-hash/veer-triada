// =============================================================================
// core_mem — память ядра Triada: DMEM (данные) и IMEM (команды), 32-битные слова
//   * каждое слово хранится как 32 бита данных + 7 бит ECC SECDED (ecc_pkg)
//   * синхронное чтение (данные готовы на следующем такте), как блочная память ПЛИС
//   * признак valid по каждой ячейке DMEM: 0 = ячейку не записывали
//   * чистка (scrub): исправленное при чтении слово записывается обратно
//   * внесение сбоев (SEU): переворот одного бита хранимого слова на одном такте
// Все записи в память — в одном always_ff (один драйвер на массив).
// =============================================================================
module core_mem
  import triada_pkg::*;
  import ecc_pkg::*;
#(
  parameter int unsigned DAW = 12,
  parameter int unsigned IAW = 12
) (
  input  logic              clk,
  input  logic              rst_n,
  input  logic              ecc_en,
  input  logic              scrub_en,
  input  logic              clr_valid,
  input  logic              clr_counts,
  // порт данных ядра
  input  logic [DAW-1:0]    da_addr,
  input  logic              da_re,
  input  logic              da_we,
  input  word_t             da_wdata,
  output word_t             da_rdata,
  output logic              da_valid,
  output logic              da_ded,
  // порт команд ядра
  input  logic [IAW-1:0]    ia_addr,
  input  logic              ia_re,
  output word_t             ia_rdata,
  output logic              ia_ded,
  // локальный порт хоста (из шины)
  input  logic              hb_im,          // 1: IMEM, 0: DMEM
  input  logic [15:0]       hb_idx,
  input  logic              hb_re,
  input  logic              hb_we,
  input  word_t             hb_wdata,
  output logic [34:0]       hb_rdata,       // {ded, sec, valid, data[31:0]}, valid — через такт
  // внесение сбоев
  input  logic              seu_en,
  input  logic [1:0]        seu_sel,        // 0 DMEM, 1 IMEM, 2 признак valid DMEM
  input  logic [15:0]       seu_idx,
  input  logic [5:0]        seu_bit,        // 0..31 данные, 32..38 ECC
  // счётчики ECC
  output logic [15:0]       sec_cnt,
  output logic [15:0]       ded_cnt,
  output logic              evt_sec,
  output logic              evt_ded
);
  localparam int unsigned DN = 1 << DAW;
  localparam int unsigned IN = 1 << IAW;

  logic [38:0]    dmem [0:DN-1];
  logic [38:0]    imem [0:IN-1];
  logic [DN-1:0]  dvld;

  // регистры чтения (без сброса: данные значимы только при re)
  logic [38:0]    da_q, ia_q, hb_q;
  logic           dv_q, hv_q;
  logic           da_re_q, ia_re_q;
  logic [DAW-1:0] da_addr_q;

  // чистка DMEM (IMEM не чистится: программа в IMEM читается только)
  logic           scr_d_we;
  logic [DAW-1:0] scr_d_addr;
  logic [38:0]    scr_d_word;

  ecc_dec_t dd, di, dh;
  assign dd = ecc_dec(da_q[31:0], da_q[38:32]);
  assign di = ecc_dec(ia_q[31:0], ia_q[38:32]);
  assign dh = ecc_dec(hb_q[31:0], hb_q[38:32]);

  // ---- запись: единственный always_ff для всех изменений DMEM/IMEM/valid ----
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      dvld     <= '0;
      scr_d_we <= 1'b0;
    end else begin
      scr_d_we <= 1'b0;
      if (clr_valid) dvld <= '0;

      if (hb_we && !hb_im) begin
        dmem[hb_idx[DAW-1:0]] <= {ecc_enc(hb_wdata), hb_wdata};
        dvld[hb_idx[DAW-1:0]] <= 1'b1;
      end
      if (hb_we && hb_im) begin
        imem[hb_idx[IAW-1:0]] <= {ecc_enc(hb_wdata), hb_wdata};
      end
      if (da_we) begin
        dmem[da_addr] <= {ecc_enc(da_wdata), da_wdata};
        dvld[da_addr] <= 1'b1;
      end

      // чистка: записываем исправленное слово (через такт после чтения)
      if (scr_d_we) dmem[scr_d_addr] <= scr_d_word;
      if (da_re_q && dd.sec && ecc_en && scrub_en) begin
        scr_d_we   <= 1'b1;
        scr_d_addr <= da_addr_q;
        scr_d_word <= {ecc_enc(dd.data), dd.data};
      end

      // внесение сбоев (после записей: при совпадении побеждает сбой)
      if (seu_en) begin
        case (seu_sel)
          2'd0:    dmem[seu_idx[DAW-1:0]] <= dmem[seu_idx[DAW-1:0]] ^ (39'd1 << seu_bit);
          2'd1:    imem[seu_idx[IAW-1:0]] <= imem[seu_idx[IAW-1:0]] ^ (39'd1 << seu_bit);
          default: dvld[seu_idx[DAW-1:0]] <= ~dvld[seu_idx[DAW-1:0]];
        endcase
      end
    end
  end

  // ---- чтение: регистры выходного такта ----
  always_ff @(posedge clk) begin
    da_re_q   <= da_re;
    da_addr_q <= da_addr;
    ia_re_q   <= ia_re;
    if (da_re) begin
      da_q <= dmem[da_addr];
      dv_q <= dvld[da_addr];
    end
    if (ia_re) begin
      ia_q <= imem[ia_addr];
    end
    if (hb_re) begin
      hb_q <= hb_im ? imem[hb_idx[IAW-1:0]] : dmem[hb_idx[DAW-1:0]];
      hv_q <= hb_im | dvld[hb_idx[DAW-1:0]];
    end
  end

  assign da_rdata = ecc_en ? dd.data : da_q[31:0];
  assign da_valid = dv_q;
  assign da_ded   = ecc_en & dd.ded;

  assign ia_rdata = ecc_en ? di.data : ia_q[31:0];
  assign ia_ded   = ecc_en & di.ded;

  assign hb_rdata = {ecc_en & dh.ded, ecc_en & dh.sec, hv_q, ecc_en ? dh.data : hb_q[31:0]};

  assign evt_sec = ecc_en & ((da_re_q & dd.sec) | (ia_re_q & di.sec));
  assign evt_ded = ecc_en & ((da_re_q & dd.ded) | (ia_re_q & di.ded));

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sec_cnt <= '0;
      ded_cnt <= '0;
    end else if (clr_counts) begin
      sec_cnt <= '0;
      ded_cnt <= '0;
    end else begin
      if (evt_sec && sec_cnt != 16'hFFFF) sec_cnt <= sec_cnt + 16'd1;
      if (evt_ded && ded_cnt != 16'hFFFF) ded_cnt <= ded_cnt + 16'd1;
    end
  end

endmodule
