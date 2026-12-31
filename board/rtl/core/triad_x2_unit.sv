// =============================================================================
// triad_x2_unit — аппаратный сопроцессор второго поколения Triad-X2:
//   * 18 сбалансированных тритов RBCT-36 (по 2 бита (N, P): 00=0, 01=+1, 10=-1, 11=-0)
//   * SECDED-защита входных каналов A и B (Dual-Lockstep)
//   * Верифицированный клэмпинг запрещённого состояния «минус-ноль» (11 -> 00):
//     одиночная ошибка на паре 10->11 или 01->11 точно восстанавливается по SECDED,
//     а синфазная наводка 00->11 очищается только при обнулении синдрома SECDED
//   * Потритовый 18-тритовый сбалансированный сумматор S_next = S_healed + tau * Delta
//   * Упаковка в 48-битный аппаратный кадр [47:0]
// =============================================================================
module triad_x2_unit
  import ecc_pkg::*;
(
  input  logic [63:0] ctrl_i,
  input  logic [35:0] opa_i,
  input  logic [35:0] opb_i,
  input  logic [35:0] delta_i,
  input  logic [36:0] fault_i,
  output logic [35:0] res_o,
  output logic [63:0] status_o,
  output logic [47:0] frame48_o
);

  // ---- вспомогательные функции для пар (N, P) RBCT-36 ----
  function automatic logic has_minus_zero36(input logic [35:0] w);
    logic hit;
    hit = 1'b0;
    for (int i = 0; i < 18; i++) begin
      if (w[2*i +: 2] == 2'b11) hit = 1'b1;
    end
    return hit;
  endfunction

  function automatic logic [35:0] clamp_minus_zero36(input logic [35:0] w);
    logic [35:0] r;
    logic        p, n;
    r = '0;
    for (int i = 0; i < 18; i++) begin
      p = w[2*i];
      n = w[2*i + 1];
      r[2*i]     = p & (~n);
      r[2*i + 1] = n & (~p);
    end
    return r;
  endfunction

  function automatic logic [35:0] neg_rbct36(input logic [35:0] w);
    logic [35:0] r;
    logic [35:0] c;
    c = clamp_minus_zero36(w);
    r = '0;
    for (int i = 0; i < 18; i++) begin
      r[2*i]     = c[2*i + 1];
      r[2*i + 1] = c[2*i];
    end
    return r;
  endfunction

  function automatic logic [3:0] trit_full_add(
    input logic [1:0] pa,
    input logic [1:0] pb,
    input logic [1:0] pcin
  );
    // возвращает {cout[1:0], sum[1:0]}
    int va, vb, vc, s;
    logic [1:0] ca, cb, cc, sout, cout;
    ca = (pa   == 2'b11) ? 2'b00 : pa;
    cb = (pb   == 2'b11) ? 2'b00 : pb;
    cc = (pcin == 2'b11) ? 2'b00 : pcin;
    va = (ca == 2'b01) ? 1 : ((ca == 2'b10) ? -1 : 0);
    vb = (cb == 2'b01) ? 1 : ((cb == 2'b10) ? -1 : 0);
    vc = (cc == 2'b01) ? 1 : ((cc == 2'b10) ? -1 : 0);
    s  = va + vb + vc;
    if (s > 1) begin
      s = s - 3;
      cout = 2'b01;
    end else if (s < -1) begin
      s = s + 3;
      cout = 2'b10;
    end else begin
      cout = 2'b00;
    end
    sout = (s == 1) ? 2'b01 : ((s == -1) ? 2'b10 : 2'b00);
    return {cout, sout};
  endfunction

  // ---- эталонный ECC входных каналов и инжекция сбоев ----
  logic [6:0]  ecc_a_lo, ecc_a_hi, ecc_b_lo, ecc_b_hi;
  logic [35:0] cm_mask, rx_a, rx_b;

  always_comb begin
    ecc_a_lo = ecc_enc(opa_i[31:0]);
    ecc_a_hi = ecc_enc({28'd0, opa_i[35:32]});
    ecc_b_lo = ecc_enc(opb_i[31:0]);
    ecc_b_hi = ecc_enc({28'd0, opb_i[35:32]});

    // если fault_i[36] = 1, в первый нулевой трит (00) обоих каналов вносится синфазная наводка 11 (-0)
    cm_mask = '0;
    if (fault_i[36]) begin
      for (int i = 0; i < 18; i++) begin
        if (cm_mask == 36'd0 && opa_i[2*i +: 2] == 2'b00 && opb_i[2*i +: 2] == 2'b00) begin
          cm_mask[2*i +: 2] = 2'b11;
        end
      end
    end
    rx_a = (opa_i | cm_mask) ^ fault_i[35:0];
    rx_b = (opb_i | cm_mask);
  end

  // ---- декодирование SECDED + верифицированный клэмпинг -0 + Dual-Lockstep ----
  ecc_dec_t    dec_a_lo, dec_a_hi, dec_b_lo, dec_b_hi;
  ecc_dec_t    cdec_a_lo, cdec_a_hi, cdec_b_lo, cdec_b_hi;
  logic [35:0] cl_a, cl_b, ha, hb, healed_word;
  logic        sec_a, ded_a, sec_b, ded_b, clamp_a, clamp_b;
  logic        lockstep_ok, sec_healed, clamp_hit, ded_alert;
  logic [7:0]  syn_byte;

  always_comb begin
    dec_a_lo = ecc_dec(rx_a[31:0], ecc_a_lo);
    dec_a_hi = ecc_dec({28'd0, rx_a[35:32]}, ecc_a_hi);
    dec_b_lo = ecc_dec(rx_b[31:0], ecc_b_lo);
    dec_b_hi = ecc_dec({28'd0, rx_b[35:32]}, ecc_b_hi);

    ha    = {dec_a_hi.data[3:0], dec_a_lo.data};
    sec_a = dec_a_lo.sec | dec_a_hi.sec;
    ded_a = dec_a_lo.ded | dec_a_hi.ded;

    hb    = {dec_b_hi.data[3:0], dec_b_lo.data};
    sec_b = dec_b_lo.sec | dec_b_hi.sec;
    ded_b = dec_b_lo.ded | dec_b_hi.ded;

    // верифицированный клэмпинг синфазной помехи 11 -> 00
    cl_a      = clamp_minus_zero36(rx_a);
    cdec_a_lo = ecc_dec(cl_a[31:0], ecc_a_lo);
    cdec_a_hi = ecc_dec({28'd0, cl_a[35:32]}, ecc_a_hi);
    clamp_a   = 1'b0;
    if (ded_a && has_minus_zero36(rx_a) &&
        !cdec_a_lo.ded && !cdec_a_lo.sec && !cdec_a_hi.ded && !cdec_a_hi.sec) begin
      ha      = cl_a;
      ded_a   = 1'b0;
      sec_a   = 1'b0;
      clamp_a = 1'b1;
    end

    cl_b      = clamp_minus_zero36(rx_b);
    cdec_b_lo = ecc_dec(cl_b[31:0], ecc_b_lo);
    cdec_b_hi = ecc_dec({28'd0, cl_b[35:32]}, ecc_b_hi);
    clamp_b   = 1'b0;
    if (ded_b && has_minus_zero36(rx_b) &&
        !cdec_b_lo.ded && !cdec_b_lo.sec && !cdec_b_hi.ded && !cdec_b_hi.sec) begin
      hb      = cl_b;
      ded_b   = 1'b0;
      sec_b   = 1'b0;
      clamp_b = 1'b1;
    end

    // выбор Dual-Lockstep
    clamp_hit = clamp_a | clamp_b;
    if (!ded_a && !ded_b && (ha == hb)) begin
      healed_word = ha;
      lockstep_ok = 1'b1;
      sec_healed  = sec_a | sec_b;
      ded_alert   = 1'b0;
    end else if (!ded_a && ded_b) begin
      healed_word = ha;
      lockstep_ok = 1'b0;
      sec_healed  = 1'b1;
      ded_alert   = 1'b0;
    end else if (ded_a && !ded_b) begin
      healed_word = hb;
      lockstep_ok = 1'b0;
      sec_healed  = 1'b1;
      ded_alert   = 1'b0;
    end else begin
      healed_word = 36'd0;
      lockstep_ok = 1'b0;
      sec_healed  = 1'b0;
      ded_alert   = 1'b1;
    end

    syn_byte = {(ecc_enc({28'd0, rx_a[35:32]}) != ecc_a_hi),
                (ecc_enc(rx_a[31:0]) ^ ecc_a_lo)};
  end

  // ---- потритовый 18-тритовый сбалансированный сумматор S_next = S_healed + tau * Delta ----
  logic [35:0] eff_delta, alu_sum;
  logic [1:0]  carry_out;

  always_comb begin
    case (ctrl_i[1:0])
      2'b01:   eff_delta = clamp_minus_zero36(delta_i); // +1 COMMIT
      2'b10:   eff_delta = neg_rbct36(delta_i);         // -1 ROLLBACK
      default: eff_delta = 36'd0;                       //  0 HOLD
    endcase

    alu_sum   = 36'd0;
    carry_out = 2'b00;
    if (!ded_alert) begin
      for (int i = 0; i < 18; i++) begin
        logic [3:0] fa_res;
        fa_res = trit_full_add(healed_word[2*i +: 2], eff_delta[2*i +: 2], carry_out);
        alu_sum[2*i +: 2] = fa_res[1:0];
        carry_out         = fa_res[3:2];
      end
    end
  end

  assign res_o = alu_sum;
  assign status_o = {
    48'd0,
    syn_byte,
    2'b00,
    carry_out,
    ded_alert,
    clamp_hit,
    sec_healed,
    lockstep_ok
  };
  assign frame48_o = {
    ctrl_i[3:2],                         // [47:46] ring_id
    ctrl_i[7:4],                         // [45:42] harmonic_slot
    ctrl_i[10:8],                        // [41:39] node_route[2:0]
    clamp_hit,                           // [38] flag: clamp -0
    sec_healed,                          // [37] flag: sec healed
    (lockstep_ok & (~ded_alert)),        // [36] flag: lockstep_ok
    alu_sum                              // [35:0] RBCT-36 payload
  };

endmodule
