// =============================================================================
// core_complex — ядро Triada + память DMEM/IMEM с ECC + регистры ядра.
// Доступ с системной шины (локальный порт la_*) идёт через конечный автомат
// L_IDLE -> L_EXEC -> L_RESP. Запрос удерживается шиной до la_done.
// Карта локальных адресов (относительно 0x1000_0000):
//   0x000000 + 8*i   DMEM[i], 32-битное слово (старшие 32 бита записи игнорируются)
//   0x100000 + 8*i   IMEM[i], команда в [31:0]
//   0x200000 + CR_*  регистры ядра (triada_pkg)
// =============================================================================
module core_complex
  import triada_pkg::*;
  import ecc_pkg::*;
#(
  parameter int unsigned DAW = 12,
  parameter int unsigned IAW = 12
) (
  input  logic        clk,
  input  logic        rst_n,
  // локальный доступ с шины
  input  logic        la_req,
  input  logic        la_we,
  input  logic [23:0] la_addr,
  input  logic [63:0] la_wdata,
  input  logic [7:0]  la_strb,
  output logic        la_done,
  output logic [63:0] la_rdata,
  output logic        la_err,
  // окно ядра в системную шину
  output logic        bw_req,
  output logic        bw_we,
  output logic [15:0] bw_addr,
  output word_t       bw_wdata,
  input  logic        bw_ack,
  input  word_t       bw_rdata,
  input  logic        bw_err,
  // внешние команды (кнопки платы)
  input  logic        ext_run,
  input  logic        ext_step,
  // внесение ошибок
  input  logic        mem_seu_en,
  input  logic [1:0]  mem_seu_sel,
  input  logic [15:0] mem_seu_idx,
  input  logic [5:0]  mem_seu_bit,
  input  logic        reg_seu_en,
  input  word_t       reg_seu_acc,
  input  logic [15:0] reg_seu_pc,
  input  logic        alu_inj_en,
  input  word_t       alu_inj_xor,
  input  logic        ir_inj_en,
  input  word_t       ir_inj_xor,
  // наружу
  output logic        o_running,
  output logic [3:0]  o_halt,
  output logic [15:0] o_pc,
  output word_t       o_acc,
  output logic [31:0] o_steps,
  output logic [63:0] o_cycles,
  output logic        o_ecc_sec_evt,
  output logic        o_ecc_ded_evt,
  output logic        o_fold_busy,
  output logic        o_ans_valid,
  output word_t       o_ans,
  output logic [15:0] o_sec_cnt,
  output logic [15:0] o_ded_cnt
);
  // ---- регистры конфигурации и импульсы команд ----
  logic        cfg_canon, cfg_strict_uninit, cfg_strict_addr, cfg_ecc_en, cfg_scrub;
  logic [15:0] cfg_beat, cfg_limit, cfg_ansaddr;
  logic [31:0] cfg_maxsteps;
  logic        p_run, p_step, p_halt, p_reset, p_clr_valid, p_clr_counts;

  // ---- связи ядра и памяти ----
  logic [IAW-1:0] im_addr;
  logic           im_re, im_ded;
  word_t          im_rdata;
  logic [DAW-1:0] dm_addr;
  logic           dm_re, dm_we, dm_valid, dm_ded;
  word_t          dm_wdata, dm_rdata;

  logic        st_running, st_ans_valid, st_fold_busy;
  logic [3:0]  st_halt;
  logic [15:0] st_pc;
  word_t       st_acc, st_ir, st_ans;
  logic [31:0] st_steps;
  logic [63:0] st_cycles;
  logic [7:0]  st_last_fold;

  triada_core #(.DAW(DAW), .IAW(IAW)) u_core (
    .clk(clk), .rst_n(rst_n),
    .cmd_run(p_run | ext_run), .cmd_step(p_step | ext_step), .cmd_halt(p_halt),
    .cmd_reset(p_reset),
    .cfg_canon(cfg_canon), .cfg_strict_uninit(cfg_strict_uninit),
    .cfg_strict_addr(cfg_strict_addr), .cfg_ecc_en(cfg_ecc_en),
    .cfg_beat(cfg_beat), .cfg_limit(cfg_limit), .cfg_maxsteps(cfg_maxsteps),
    .cfg_ansaddr(cfg_ansaddr),
    .st_running(st_running), .st_halt(st_halt), .st_pc(st_pc), .st_acc(st_acc),
    .st_ir(st_ir), .st_steps(st_steps), .st_cycles(st_cycles), .st_ans(st_ans),
    .st_ans_valid(st_ans_valid), .st_fold_busy(st_fold_busy),
    .st_last_fold(st_last_fold),
    .im_addr(im_addr), .im_re(im_re), .im_rdata(im_rdata), .im_ded(im_ded),
    .dm_addr(dm_addr), .dm_re(dm_re), .dm_we(dm_we), .dm_wdata(dm_wdata),
    .dm_rdata(dm_rdata), .dm_valid(dm_valid), .dm_ded(dm_ded),
    .bw_req(bw_req), .bw_we(bw_we), .bw_addr(bw_addr), .bw_wdata(bw_wdata),
    .bw_ack(bw_ack), .bw_rdata(bw_rdata), .bw_err(bw_err),
    .inj_alu_en(alu_inj_en), .inj_alu_xor(alu_inj_xor),
    .inj_ir_en(ir_inj_en), .inj_ir_xor(ir_inj_xor),
    .seu_en(reg_seu_en), .seu_acc_xor(reg_seu_acc), .seu_pc_xor(reg_seu_pc)
  );

  // ---- память ----
  logic        hb_im, hb_re, hb_we;
  logic [15:0] hb_idx;
  word_t       hb_wdata;
  logic [34:0] hb_rdata;
  logic [15:0] sec_cnt, ded_cnt;
  logic        evt_sec, evt_ded;

  core_mem #(.DAW(DAW), .IAW(IAW)) u_mem (
    .clk(clk), .rst_n(rst_n), .ecc_en(cfg_ecc_en), .scrub_en(cfg_scrub),
    .clr_valid(p_clr_valid), .clr_counts(p_clr_counts),
    .da_addr(dm_addr), .da_re(dm_re), .da_we(dm_we), .da_wdata(dm_wdata),
    .da_rdata(dm_rdata), .da_valid(dm_valid), .da_ded(dm_ded),
    .ia_addr(im_addr), .ia_re(im_re), .ia_rdata(im_rdata), .ia_ded(im_ded),
    .hb_im(hb_im), .hb_idx(hb_idx), .hb_re(hb_re), .hb_we(hb_we),
    .hb_wdata(hb_wdata[31:0]), .hb_rdata(hb_rdata),
    .seu_en(mem_seu_en), .seu_sel(mem_seu_sel), .seu_idx(mem_seu_idx),
    .seu_bit(mem_seu_bit),
    .sec_cnt(sec_cnt), .ded_cnt(ded_cnt), .evt_sec(evt_sec), .evt_ded(evt_ded)
  );

  // ---- локальный доступ с шины ----
  localparam logic [1:0] L_IDLE = 2'd0;
  localparam logic [1:0] L_EXEC = 2'd1;
  localparam logic [1:0] L_RESP = 2'd2;

  logic [1:0]  lst;
  logic        l_we, l_err_q;
  logic [23:0] l_addr;
  logic [63:0] l_wdata, l_rdata_q;

  logic is_dm, is_im, is_rg, l_bad;
  assign is_dm = (l_addr[23:15] == 9'd0)  && (l_addr[2:0] == 3'd0);
  assign is_im = (l_addr[23:15] == 9'h020) && (l_addr[2:0] == 3'd0);
  assign is_rg = (l_addr[23:12] == 12'h200) && (l_addr[11:8] == 4'd0) && (l_addr[2:0] == 3'd0);
  assign l_bad = !(is_dm || is_im || is_rg);

  assign hb_im    = is_im;
  assign hb_idx   = {4'd0, l_addr[14:3]};
  assign hb_re    = (lst == L_EXEC) && !l_we && (is_dm || is_im);
  assign hb_we    = (lst == L_EXEC) &&  l_we && (is_dm || is_im);
  assign hb_wdata = l_wdata[31:0];

  // чтение регистров ядра
  logic [63:0] reg_rd;
  always_comb begin
    case (l_addr[7:0])
      CR_CTRL:     reg_rd = {59'd0, st_running, st_halt};
      CR_CFG:      reg_rd = {59'd0, cfg_scrub, cfg_ecc_en, cfg_strict_addr, cfg_strict_uninit, cfg_canon};
      CR_BEAT:     reg_rd = {48'd0, cfg_beat};
      CR_LIMIT:    reg_rd = {48'd0, cfg_limit};
      CR_MAXSTEPS: reg_rd = {32'd0, cfg_maxsteps};
      CR_STATUS:   reg_rd = {55'd0, (ded_cnt != 16'd0), (sec_cnt != 16'd0), st_fold_busy,
                             st_ans_valid, st_halt, st_running};
      CR_ACC:      reg_rd = {32'd0, st_acc};
      CR_PC:       reg_rd = {48'd0, st_pc};
      CR_IR:       reg_rd = {32'd0, st_ir};
      CR_STEPS:    reg_rd = {32'd0, st_steps};
      CR_CYCLES:   reg_rd = st_cycles;
      CR_ANS:      reg_rd = {32'd0, st_ans};
      CR_ECC:      reg_rd = {32'd0, ded_cnt, sec_cnt};
      CR_ANSADDR:  reg_rd = {48'd0, cfg_ansaddr};
      CR_LASTFOLD: reg_rd = {56'd0, st_last_fold};
      default:     reg_rd = '0;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      lst        <= L_IDLE;
      l_we       <= 1'b0;
      l_addr     <= '0;
      l_wdata    <= '0;
      l_rdata_q  <= '0;
      l_err_q    <= 1'b0;
      cfg_canon         <= 1'b1;
      cfg_strict_uninit <= 1'b1;
      cfg_strict_addr   <= 1'b1;
      cfg_ecc_en        <= 1'b1;
      cfg_scrub         <= 1'b1;
      cfg_beat          <= 16'd0;
      cfg_limit         <= 16'd0;
      cfg_maxsteps      <= 32'd50_000_000;
      cfg_ansaddr       <= 16'hFFFF;
      p_run       <= 1'b0;
      p_step      <= 1'b0;
      p_halt      <= 1'b0;
      p_reset     <= 1'b0;
      p_clr_valid <= 1'b0;
      p_clr_counts <= 1'b0;
    end else begin
      p_run        <= 1'b0;
      p_step       <= 1'b0;
      p_halt       <= 1'b0;
      p_reset      <= 1'b0;
      p_clr_valid  <= 1'b0;
      p_clr_counts <= 1'b0;
      case (lst)
        L_IDLE: begin
          if (la_req) begin
            l_we    <= la_we;
            l_addr  <= la_addr;
            l_wdata <= la_wdata;
            lst     <= L_EXEC;
          end
        end

        L_EXEC: begin
          l_err_q <= l_bad;
          if (is_rg) begin
            if (l_we) begin
              l_rdata_q <= '0;
              case (l_addr[7:0])
                CR_CTRL: begin
                  p_run        <= l_wdata[0];
                  p_step       <= l_wdata[1];
                  p_halt       <= l_wdata[2];
                  p_reset      <= l_wdata[3];
                  p_clr_valid  <= l_wdata[4];
                  p_clr_counts <= l_wdata[5];
                end
                CR_CFG: begin
                  cfg_canon         <= l_wdata[0];
                  cfg_strict_uninit <= l_wdata[1];
                  cfg_strict_addr   <= l_wdata[2];
                  cfg_ecc_en        <= l_wdata[3];
                  cfg_scrub         <= l_wdata[4];
                end
                CR_BEAT:     cfg_beat     <= l_wdata[15:0];
                CR_LIMIT:    cfg_limit    <= l_wdata[15:0];
                CR_MAXSTEPS: cfg_maxsteps <= l_wdata[31:0];
                CR_ANSADDR:  cfg_ansaddr  <= l_wdata[15:0];
                default: ;
              endcase
            end else begin
              l_rdata_q <= reg_rd;
            end
          end
          lst <= L_RESP;
        end

        L_RESP: begin
          lst <= L_IDLE;
        end

        default: lst <= L_IDLE;
      endcase
    end
  end

  assign la_done  = (lst == L_RESP);
  assign la_err   = l_err_q;
  assign la_rdata = is_rg ? l_rdata_q : {29'd0, hb_rdata};

  // ---- наружу ----
  assign o_running     = st_running;
  assign o_halt        = st_halt;
  assign o_pc          = st_pc;
  assign o_acc         = st_acc;
  assign o_steps       = st_steps;
  assign o_cycles      = st_cycles;
  assign o_ecc_sec_evt = evt_sec;
  assign o_ecc_ded_evt = evt_ded;
  assign o_fold_busy   = st_fold_busy;
  assign o_ans_valid   = st_ans_valid;
  assign o_ans         = st_ans;
  assign o_sec_cnt     = sec_cnt;
  assign o_ded_cnt     = ded_cnt;

  // la_strb: байтовые маски локального доступа не нужны (слово ядра 32 бита)
  logic unused_cc;
  assign unused_cc = ^{la_strb, dm_ded};

endmodule
