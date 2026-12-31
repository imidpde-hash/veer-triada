// =============================================================================
// ecc_pkg — код Хэмминга с общей чётностью (SECDED) для 32-битного слова.
// Кодовое слово 39 бит: 32 данных + 6 контрольных (позиции 1,2,4,8,16,32)
// + общая чётность. Исправляет одиночную ошибку, обнаруживает двойную.
// Тот же принцип применяется в ОЗУ с ECC и в блочной памяти ПЛИС.
// =============================================================================
`ifndef ECC_PKG_SV
`define ECC_PKG_SV

package ecc_pkg;

  typedef struct packed {
    logic [31:0] data;   // слово после исправления
    logic        sec;    // исправлена одиночная ошибка
    logic        ded;    // обнаружена неисправимая ошибка
  } ecc_dec_t;

  // позиция i-го информационного бита в кодовом слове (1..38, не степень двойки)
  function automatic logic [5:0] dpos_of(input int unsigned i);
    case (i)
      0: return 6'd3;   1: return 6'd5;   2: return 6'd6;   3: return 6'd7;
      4: return 6'd9;   5: return 6'd10;  6: return 6'd11;  7: return 6'd12;
      8: return 6'd13;  9: return 6'd14;  10: return 6'd15; 11: return 6'd17;
      12: return 6'd18; 13: return 6'd19; 14: return 6'd20; 15: return 6'd21;
      16: return 6'd22; 17: return 6'd23; 18: return 6'd24; 19: return 6'd25;
      20: return 6'd26; 21: return 6'd27; 22: return 6'd28; 23: return 6'd29;
      24: return 6'd30; 25: return 6'd31; 26: return 6'd33; 27: return 6'd34;
      28: return 6'd35; 29: return 6'd36; 30: return 6'd37; default: return 6'd38;
    endcase
  endfunction

  // 7 проверочных бит: [5:0] контрольные Хэмминга, [6] общая чётность
  function automatic logic [6:0] ecc_enc(input logic [31:0] d);
    logic [5:0] s;
    logic       par;
    s   = '0;
    par = 1'b0;
    for (int unsigned i = 0; i < 32; i++) begin
      if (d[i]) begin
        s   = s ^ dpos_of(i);
        par = ~par;
      end
    end
    return {par ^ (^s), s};
  endfunction

  function automatic ecc_dec_t ecc_dec(input logic [31:0] d, input logic [6:0] c);
    ecc_dec_t r;
    logic [6:0] e;
    logic [5:0] syn;
    logic       odd;
    e   = ecc_enc(d);
    syn = e[5:0] ^ c[5:0];
    odd = (^d) ^ (^c);
    r.data = d;
    r.sec  = 1'b0;
    r.ded  = 1'b0;
    if (odd) begin
      r.sec = 1'b1;                                   // одиночная ошибка (или нечётная)
      if (syn != 6'd0 && ((syn & (syn - 6'd1)) != 6'd0)) begin
        r.sec = 1'b0;
        r.ded = 1'b1;                                 // синдром не указывает на бит: неисправимо
        for (int unsigned i = 0; i < 32; i++) begin
          if (dpos_of(i) == syn) begin
            r.data[i] = ~d[i];                        // исправляем информационный бит
            r.ded     = 1'b0;
            r.sec     = 1'b1;
          end
        end
      end
    end else if (syn != 6'd0) begin
      r.ded = 1'b1;                                   // чётность сошлась, синдром нет: двойная ошибка
    end
    return r;
  endfunction

endpackage

`endif
