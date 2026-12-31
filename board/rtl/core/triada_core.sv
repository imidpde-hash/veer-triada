// =============================================================================
// triada_core — последовательное ядро кольцевой машины Triada.
// Исполняет систему команд эталона Ф0 (triada/isa.py):
//   LDA STO ADD NEG ROT TST JMP CTZ FOLD NFOLD STP
// Слово Ring(32): обратный код, кольцевой перенос, "-0" гасится при canon=1.
// Счёт шагов и условия остановов совпадают с Machine.run эталона:
//   * шаг = одна выполненная команда (включая STP); пропущенная TST не считается;
//   * предел шагов проверяется до выборки команды (статус hang);
//   * конец программы: pc >= limit (ошибка "вышло за конец");
//   * чтение неинициализированной ячейки: ошибка (HALT_UNINIT) при strict_uninit.
// Дополнительно (не в Ф0): окно в системную шину (ADD/LDA/STO к адресам 0x8000.. и
// 0xFF00..), внесение ошибок по физике, ECC-контроль памяти, пошаговый режим.
// Тактовая схема: FETCH -> EXEC -> [MEMW | FOLDW | BUSW | ANSW] -> [PACE] -> FETCH.
// =============================================================================
module triada_core
  import triada_pkg::*;
  import ecc_pkg::*;
#(
  parameter int unsigned DAW = 12,
  parameter int unsigned IAW = 12
) (
  input  logic              clk,
  input  logic              rst_n,
  // команды управления (однотактные импульсы)
  input  logic              cmd_run,
  input  logic              cmd_step,
  input  logic              cmd_halt,
  input  logic              cmd_reset,
  // конфигурация
  input  logic              cfg_canon,
  input  logic              cfg_strict_uninit,
  input  logic              cfg_strict_addr,
  input  logic              cfg_ecc_en,
  input  logic [15:0]       cfg_beat,
  input  logic [15:0]       cfg_limit,
  input  logic [31:0]       cfg_maxsteps,
  input  logic [15:0]       cfg_ansaddr,
  // состояние
  output logic              st_running,
  output logic [3:0]        st_halt,
  output logic [15:0]       st_pc,
  output word_t             st_acc,
  output word_t             st_ir,
  output logic [31:0]       st_steps,
  output logic [63:0]       st_cycles,
  output word_t             st_ans,
  output logic              st_ans_valid,
  output logic              st_fold_busy,
  output logic [7:0]        st_last_fold,
  // порт команд
  output logic [IAW-1:0]    im_addr,
  output logic              im_re,
  input  word_t             im_rdata,
  input  logic              im_ded,
  // порт данных
  output logic [DAW-1:0]    dm_addr,
  output logic              dm_re,
  output logic              dm_we,
  output word_t             dm_wdata,
  input  word_t             dm_rdata,
  input  logic              dm_valid,
  input  logic              dm_ded,
  // окно в системную шину (запрос удерживается до bw_ack)
  output logic              bw_req,
  output logic              bw_we,
  output logic [15:0]       bw_addr,
  output word_t             bw_wdata,
  input  logic              bw_ack,
  input  word_t             bw_rdata,
  input  logic              bw_err,
  // внесение ошибок
  input  logic              inj_alu_en,
  input  word_t             inj_alu_xor,
  input  logic              inj_ir_en,
  input  word_t             inj_ir_xor,
  input  logic              seu_en,
  input  word_t             seu_acc_xor,
  input  logic [15:0]       seu_pc_xor
);
  localparam logic [3:0] C_HALTED = 4'd0;
  localparam logic [3:0] C_FETCH  = 4'd1;
  localparam logic [3:0] C_EXEC   = 4'd2;
  localparam logic [3:0] C_MEMW   = 4'd3;
  localparam logic [3:0] C_FOLDW  = 4'd4;
  localparam logic [3:0] C_BUSW   = 4'd5;
  localparam logic [3:0] C_ANSW   = 4'd6;
  localparam logic [3:0] C_PACE   = 4'd7;

  logic [3:0]  state, nstate;
  logic [15:0] pc;
  word_t       acc, ir;
  logic [31:0] steps;
  logic [63:0] cycles;
  logic [3:0]  halt;
  logic        running, single, halt_req;
  logic [15:0] pace_cnt;
  word_t       ans;
  logic        ans_valid;
  logic [7:0]  fold_lat, last_fold;
  logic        bw_we_r;
  logic [15:0] bw_addr_r;
  word_t       bw_wdata_r;

  // ---- декодирование текущей команды ----
  word_t       ir_eff, ir_cur;
  logic [3:0]  op;
  logic [15:0] opr;
  logic        rsv_ok, in_dm, in_bus, tst_ok, tst_hit;

  assign ir_eff = im_rdata ^ (inj_ir_en ? inj_ir_xor : '0);
  assign ir_cur = (state == C_EXEC) ? ir_eff : ir;
  assign op     = ir_cur[31:28];
  assign opr    = ir_cur[15:0];
  assign rsv_ok = (ir_cur[27:16] == 12'd0);
  assign in_dm  = ({16'd0, opr} < (32'd1 << DAW));
  assign in_bus = ((opr >= CORE_RAM_LO) && (opr <= CORE_RAM_HI)) || (opr >= CORE_IO_LO);
  assign tst_ok = (opr[15:2] == 14'd0) && (opr[1:0] != 2'd3);

  always_comb begin
    case (opr[1:0])
      COND_Z:  tst_hit = (acc == '0);
      COND_N:  tst_hit = acc[W-1];
      COND_L:  tst_hit = acc[0];
      default: tst_hit = 1'b0;
    endcase
  end

  // ---- арифметика ----
  word_t       alu_neg, alu_rot, inj_mask;
  logic [5:0]  alu_ctz;
  assign alu_neg  = ring_neg(acc, cfg_canon);
  assign alu_rot  = ring_rot(acc, opr[4:0], cfg_canon);
  assign alu_ctz  = ring_ctz(acc);
  assign inj_mask = inj_alu_en ? inj_alu_xor : '0;

  // ---- блок свёрток FOLD / NFOLD ----
  logic        fold_go, fold_neg, fold_busy, fold_done;
  word_t       fold_r;
  logic [7:0]  fold_lat_u;
  fold_unit u_fold (
    .clk(clk), .rst_n(rst_n),
    .start_i(fold_go), .neg_i(fold_neg), .x_i(acc), .k_i(opr[7:0]),
    .busy_o(fold_busy), .done_o(fold_done), .r_o(fold_r), .lat_o(fold_lat_u)
  );

  // ---- управление (комбинационно) ----
  logic        acc_we, pc_we, steps_inc, inst_done, ir_load;
  logic        dm_re_c, dm_we_c, im_re_c, ans_cap, bw_go, bw_go_we, pace_go;
  logic        halt_set;
  logic [3:0]  halt_code;
  word_t       acc_d, acc_n;
  logic [15:0] pc_d, pc_n;

  assign acc_n = (state != C_HALTED && acc_we) ? acc_d : acc;
  assign pc_n  = (state != C_HALTED && pc_we)  ? pc_d  : pc;

  always_comb begin
    nstate    = state;
    acc_we    = 1'b0;
    acc_d     = acc;
    pc_we     = 1'b0;
    pc_d      = pc;
    steps_inc = 1'b0;
    inst_done = 1'b0;
    fold_go   = 1'b0;
    fold_neg  = 1'b0;
    bw_go     = 1'b0;
    bw_go_we  = 1'b0;
    dm_re_c   = 1'b0;
    dm_we_c   = 1'b0;
    im_re_c   = 1'b0;
    ans_cap   = 1'b0;
    ir_load   = 1'b0;
    pace_go   = 1'b0;
    halt_set  = 1'b0;
    halt_code = HALT_NONE;

    case (state)
      C_HALTED: begin
        // запуск обрабатывается в последовательной части
      end

      C_FETCH: begin
        if (halt_req) begin
          halt_set = 1'b1; halt_code = HALT_USER; nstate = C_HALTED;
        end else if (steps >= cfg_maxsteps) begin
          halt_set = 1'b1; halt_code = HALT_STEPS; nstate = C_HALTED;
        end else if ({16'd0, pc} >= {16'd0, cfg_limit}) begin
          halt_set = 1'b1; halt_code = HALT_PC_END; nstate = C_HALTED;
        end else if ({16'd0, pc} >= (32'd1 << IAW)) begin
          halt_set = 1'b1; halt_code = HALT_BADADDR; nstate = C_HALTED;
        end else begin
          im_re_c = 1'b1;
          nstate  = C_EXEC;
        end
      end

      C_EXEC: begin
        ir_load = 1'b1;
        if (im_ded && cfg_ecc_en) begin
          halt_set = 1'b1; halt_code = HALT_PARITY; nstate = C_HALTED;
        end else if (!rsv_ok) begin
          halt_set = 1'b1; halt_code = HALT_ILLEGAL; nstate = C_HALTED;
        end else begin
          case (op)
            OP_LDA, OP_ADD: begin
              if (in_dm) begin
                dm_re_c = 1'b1;
                nstate  = C_MEMW;
              end else if (in_bus) begin
                bw_go    = 1'b1;
                bw_go_we = 1'b0;
                nstate   = C_BUSW;
              end else if (cfg_strict_addr) begin
                halt_set = 1'b1; halt_code = HALT_BADADDR; nstate = C_HALTED;
              end else begin
                // нестрогий режим: адрес вне карты читается как 0
                acc_we = 1'b1;
                acc_d  = (op == OP_LDA) ? '0 : acc;
                pc_we  = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
              end
            end

            OP_STO: begin
              if (in_dm) begin
                dm_we_c = 1'b1;
                pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
              end else if (in_bus) begin
                bw_go    = 1'b1;
                bw_go_we = 1'b1;
                nstate   = C_BUSW;
              end else if (cfg_strict_addr) begin
                halt_set = 1'b1; halt_code = HALT_BADADDR; nstate = C_HALTED;
              end else begin
                pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
              end
            end

            OP_NEG: begin
              acc_we = 1'b1; acc_d = alu_neg ^ inj_mask;
              pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
            end

            OP_ROT: begin
              acc_we = 1'b1; acc_d = alu_rot ^ inj_mask;
              pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
            end

            OP_CTZ: begin
              acc_we = 1'b1; acc_d = {26'd0, alu_ctz} ^ inj_mask;
              pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
            end

            OP_TST: begin
              if (!tst_ok) begin
                halt_set = 1'b1; halt_code = HALT_ILLEGAL; nstate = C_HALTED;
              end else begin
                pc_we = 1'b1; pc_d = pc + (tst_hit ? 16'd2 : 16'd1);
                steps_inc = 1'b1; inst_done = 1'b1;
              end
            end

            OP_JMP: begin
              pc_we = 1'b1; pc_d = opr; steps_inc = 1'b1; inst_done = 1'b1;
            end

            OP_FOLD, OP_NFOLD: begin
              if (opr[15:8] != 8'd0 || opr[7:0] == 8'd0) begin
                halt_set = 1'b1; halt_code = HALT_ILLEGAL; nstate = C_HALTED;
              end else begin
                fold_go  = 1'b1;
                fold_neg = (op == OP_NFOLD);
                nstate   = C_FOLDW;
              end
            end

            OP_STP: begin
              steps_inc = 1'b1;
              dm_re_c   = ({16'd0, cfg_ansaddr} < (32'd1 << DAW));
              nstate    = C_ANSW;
            end

            default: begin
              halt_set = 1'b1; halt_code = HALT_ILLEGAL; nstate = C_HALTED;
            end
          endcase
        end
      end

      C_MEMW: begin
        if (dm_ded && cfg_ecc_en) begin
          halt_set = 1'b1; halt_code = HALT_PARITY; nstate = C_HALTED;
        end else if (!dm_valid && cfg_strict_uninit) begin
          halt_set = 1'b1; halt_code = HALT_UNINIT; nstate = C_HALTED;
        end else begin
          acc_we = 1'b1;
          acc_d  = ((op == OP_LDA) ? dm_rdata : ring_add(acc, dm_rdata, cfg_canon)) ^ inj_mask;
          pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
        end
      end

      C_BUSW: begin
        if (bw_ack) begin
          if (bw_err) begin
            halt_set = 1'b1; halt_code = HALT_BUSERR; nstate = C_HALTED;
          end else begin
            if (op == OP_LDA) begin
              acc_we = 1'b1; acc_d = bw_rdata ^ inj_mask;
            end else if (op == OP_ADD) begin
              acc_we = 1'b1; acc_d = ring_add(acc, bw_rdata, cfg_canon) ^ inj_mask;
            end
            pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
          end
        end
      end

      C_FOLDW: begin
        if (fold_done) begin
          acc_we = 1'b1; acc_d = fold_r ^ inj_mask;
          pc_we = 1'b1; pc_d = pc + 16'd1; steps_inc = 1'b1; inst_done = 1'b1;
        end
      end

      C_ANSW: begin
        if (dm_ded && cfg_ecc_en) begin
          halt_set = 1'b1; halt_code = HALT_PARITY; nstate = C_HALTED;
        end else begin
          ans_cap  = 1'b1;
          halt_set = 1'b1; halt_code = HALT_STP; nstate = C_HALTED;
        end
      end

      C_PACE: begin
        if (pace_cnt <= 16'd1) nstate = C_FETCH;
      end

      default: nstate = C_HALTED;
    endcase

    // завершённая команда: пошаговый режим, запрос останова или пауза между командами
    if (inst_done) begin
      if (single || halt_req) begin
        halt_set = 1'b1; halt_code = HALT_USER; nstate = C_HALTED;
      end else if (cfg_beat != 16'd0) begin
        pace_go = 1'b1; nstate = C_PACE;
      end else begin
        nstate = C_FETCH;
      end
    end
  end

  // ---- порты памяти ----
  assign im_addr  = pc[IAW-1:0];
  assign im_re    = im_re_c;
  assign dm_addr  = (state == C_EXEC && op == OP_STP) ? cfg_ansaddr[DAW-1:0] : opr[DAW-1:0];
  assign dm_re    = dm_re_c;
  assign dm_we    = dm_we_c;
  assign dm_wdata = acc;

  // ---- окно в шину ----
  assign bw_req   = (state == C_BUSW);
  assign bw_we    = bw_we_r;
  assign bw_addr  = bw_addr_r;
  assign bw_wdata = bw_wdata_r;

  // ---- последовательная часть ----
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state     <= C_HALTED;
      pc        <= '0;
      acc       <= '0;
      ir        <= '0;
      steps     <= '0;
      cycles    <= '0;
      halt      <= HALT_NONE;
      running   <= 1'b0;
      single    <= 1'b0;
      halt_req  <= 1'b0;
      pace_cnt  <= '0;
      ans       <= '0;
      ans_valid <= 1'b0;
      fold_lat  <= '0;
      last_fold <= '0;
      bw_we_r   <= 1'b0;
      bw_addr_r <= '0;
      bw_wdata_r <= '0;
    end else if (cmd_reset) begin
      state     <= C_HALTED;
      pc        <= '0;
      acc       <= '0;
      steps     <= '0;
      cycles    <= '0;
      halt      <= HALT_NONE;
      running   <= 1'b0;
      single    <= 1'b0;
      halt_req  <= 1'b0;
      ans_valid <= 1'b0;
      ans       <= '0;
    end else begin
      if (bw_go) begin
        bw_we_r    <= bw_go_we;
        bw_addr_r  <= opr;
        bw_wdata_r <= acc;
      end
      if (running) cycles <= cycles + 64'd1;

      if (fold_go) fold_lat <= 8'd1;
      else if (state == C_FOLDW && fold_lat != 8'hFF) fold_lat <= fold_lat + 8'd1;
      if (state == C_FOLDW && fold_done) last_fold <= fold_lat;

      if (state == C_HALTED) begin
        if (cmd_run || cmd_step) begin
          state    <= C_FETCH;
          running  <= 1'b1;
          halt     <= HALT_NONE;
          single   <= cmd_step && !cmd_run;
          halt_req <= 1'b0;
        end
      end else begin
        state <= nstate;
        if (ir_load) ir <= ir_eff;
        if (steps_inc) steps <= steps + 32'd1;
        if (pace_go) pace_cnt <= cfg_beat;
        else if (state == C_PACE && pace_cnt != 16'd0) pace_cnt <= pace_cnt - 16'd1;
        if (cmd_halt && running) halt_req <= 1'b1;
        if (halt_set) begin
          halt     <= halt_code;
          running  <= 1'b0;
          halt_req <= 1'b0;
          single   <= 1'b0;
        end
        if (ans_cap) begin
          ans       <= dm_rdata;
          ans_valid <= dm_valid && ({16'd0, cfg_ansaddr} < (32'd1 << DAW));
        end
      end

      // регистры данных: значение меняется по командам, затем накладывается SEU
      acc <= acc_n ^ (seu_en ? seu_acc_xor : '0);
      pc  <= pc_n  ^ (seu_en ? seu_pc_xor  : 16'd0);
    end
  end

  assign st_running   = running;
  assign st_halt      = halt;
  assign st_pc        = pc;
  assign st_acc       = acc;
  assign st_ir        = ir;
  assign st_steps     = steps;
  assign st_cycles    = cycles;
  assign st_ans       = ans;
  assign st_ans_valid = ans_valid;
  assign st_fold_busy = fold_busy;
  assign st_last_fold = last_fold;

  logic unused_core;
  assign unused_core = ^{fold_lat_u, cmd_step, im_ded};

endmodule
