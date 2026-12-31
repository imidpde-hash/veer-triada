// =============================================================================
// triada_board_top — верхний уровень виртуальной платы TRIADA Rev 5.
//   Два тактовых домена: clk_core (ядро, шина, память, периферия) и clk_pix (видеовыход).
//   Сброс: por_n = pwr_good & !кнопка (после антидребезга), снимается синхронно в каждом домене.
//   Выводы платы: светодиоды (ШИМ), семисегментный индикатор (общий катод/анод — активный низкий),
//   VGA 640x480 (RGB888 + синхро), UART TX, GPIO. Отладочные выходы — для симулятора.
// Физические входы (питание, температура, радиация, DIP, кнопки) задаёт симулятор (sim/),
// модель физики переводит их в сигналы этого модуля.
// =============================================================================
// pwr_good намеренно используется и как асинхронный сброс (провал питания), и как данные
// verilator lint_off SYNCASYNCNET
module triada_board_top
  import triada_pkg::*;
(
  input  logic        clk_core,
  input  logic        clk_pix,
  input  logic        pwr_good,
  input  logic        btn_rst,
  input  logic [2:0]  btn_in,          // [0] RUN, [1] STEP, [2] резерв
  input  logic [7:0]  dip_in,
  input  logic [11:0] adc_temp,
  input  logic [11:0] adc_vcc,
  input  logic [11:0] adc_vio,
  input  logic [15:0] gpio_pins_in,
  // хост (мост к шине)
  input  logic        h_req,
  input  logic        h_we,
  input  logic [31:0] h_addr,
  input  logic [63:0] h_wdata,
  input  logic [7:0]  h_be,
  output logic        h_ack,
  output logic [63:0] h_rdata,
  output logic        h_err,
  // физика -> инжекция ошибок
  input  logic        inj_alu_en,
  input  logic [31:0] inj_alu_xor,
  input  logic        inj_ir_en,
  input  logic [31:0] inj_ir_xor,
  input  logic        seu_mem_en,
  input  logic [1:0]  seu_mem_sel,
  input  logic [15:0] seu_mem_idx,
  input  logic [5:0]  seu_mem_bit,
  input  logic        seu_reg_en,
  input  logic [31:0] seu_reg_acc,
  input  logic [15:0] seu_reg_pc,
  input  logic        seu_ram_en,
  input  logic [12:0] seu_ram_idx,
  input  logic [5:0]  seu_ram_bit,
  // выходы платы
  output logic [7:0]  led,
  output logic [7:0]  seg_n,
  output logic [3:0]  dig_n,
  output logic        vga_hs_n,
  output logic        vga_vs_n,
  output logic        vga_de,
  output logic [7:0]  vga_r,
  output logic [7:0]  vga_g,
  output logic [7:0]  vga_b,
  output logic        uart_tx_o,
  output logic [15:0] gpio_out,
  // отладка
  output logic        dbg_running,
  output logic [3:0]  dbg_halt,
  output logic [15:0] dbg_pc,
  output logic [31:0] dbg_acc,
  output logic [31:0] dbg_steps,
  output logic [63:0] dbg_cycles,
  output logic        dbg_ans_valid,
  output logic [31:0] dbg_ans,
  output logic [15:0] dbg_sec,
  output logic [15:0] dbg_ded,
  output logic        dbg_fold_busy,
  output logic        dbg_ker_busy,
  output logic [31:0] dbg_ker_frames,
  output logic [31:0] dbg_vid_frames,
  output logic [31:0] dbg_mem_refs,
  output logic [31:0] dbg_mem_decay,
  output logic [31:0] dbg_mem_acc,
  output logic [7:0]  dbg_switches,
  output logic [2:0]  dbg_buttons
);
  // ---------------------------------------------------------------------------
  // сброс
  // ---------------------------------------------------------------------------
  logic rst_btn_db, por_n, rst_core_n, rst_pix_n;
  logic nc_rst_rise, nc_rst_fall;     // фронты кнопки сброса не используются
  debounce #(.CW(16)) u_rst_db (
    .clk(clk_core), .rst_n(pwr_good), .raw(btn_rst), .limit(16'd8192),
    .level(rst_btn_db), .rise(nc_rst_rise), .fall(nc_rst_fall)
  );
  assign por_n = pwr_good & ~rst_btn_db;
  reset_sync u_rs_core (.clk(clk_core), .arst_n(por_n), .rst_n(rst_core_n));
  reset_sync u_rs_pix  (.clk(clk_pix),  .arst_n(por_n), .rst_n(rst_pix_n));

  // ---------------------------------------------------------------------------
  // органы управления: антидребезг кнопок и DIP
  // ---------------------------------------------------------------------------
  logic [23:0] debounce_lim;
  logic [2:0]  btn_db, btn_rise, nc_btn_fall;
  logic [7:0]  sw_db, nc_sw_rise, nc_sw_fall;
  genvar gi;
  generate
    for (gi = 0; gi < 3; gi++) begin : g_btn
      debounce #(.CW(24)) u_db (
        .clk(clk_core), .rst_n(rst_core_n), .raw(btn_in[gi]), .limit(debounce_lim),
        .level(btn_db[gi]), .rise(btn_rise[gi]), .fall(nc_btn_fall[gi])
      );
    end
    for (gi = 0; gi < 8; gi++) begin : g_sw
      debounce #(.CW(24)) u_db (
        .clk(clk_core), .rst_n(rst_core_n), .raw(dip_in[gi]), .limit(debounce_lim),
        .level(sw_db[gi]), .rise(nc_sw_rise[gi]), .fall(nc_sw_fall[gi])
      );
    end
  endgenerate

  // ---------------------------------------------------------------------------
  // шина и мастера/ведомые
  // ---------------------------------------------------------------------------
  logic [3:0]  s_req, s_ack, s_err;
  logic        s_we;
  logic [31:0] s_addr;
  logic [63:0] s_wdata;
  logic [7:0]  s_be;
  logic [63:0] s_rd0, s_rd1, s_rd2, s_rd3;

  logic        c_req, c_we, c_ack, c_err;
  logic [15:0] c_addr;
  logic [31:0] c_wdata, c_rdata;

  logic        p_req, p_we, p_ack, p_err;
  logic [31:0] p_addr;
  logic [63:0] p_wdata;
  logic [7:0]  p_be;

  tbus_fabric u_fabric (
    .clk(clk_core), .rst_n(rst_core_n),
    .h_req(h_req), .h_we(h_we), .h_addr(h_addr), .h_wdata(h_wdata), .h_be(h_be),
    .h_ack(h_ack), .h_rdata(h_rdata), .h_err(h_err),
    .c_req(c_req), .c_we(c_we), .c_addr(c_addr), .c_wdata(c_wdata),
    .c_ack(c_ack), .c_rdata(c_rdata), .c_err(c_err),
    .p_req(p_req), .p_we(p_we), .p_addr(p_addr), .p_wdata(p_wdata), .p_be(p_be),
    .p_ack(p_ack), .p_err(p_err),
    .s_req(s_req), .s_we(s_we), .s_addr(s_addr), .s_wdata(s_wdata), .s_be(s_be),
    .s_ack(s_ack), .s_err(s_err),
    .s_rd0(s_rd0), .s_rd1(s_rd1), .s_rd2(s_rd2), .s_rd3(s_rd3)
  );

  // ---------------------------------------------------------------------------
  // ядро Triada + память ядра + регистры ядра (ведомый 0)
  // ---------------------------------------------------------------------------
  logic        core_run;
  logic [3:0]  core_halt;
  logic [15:0] core_pc;
  logic [31:0] core_steps;
  logic [63:0] core_cycles;
  word_t       core_acc, core_ans;
  logic        core_ans_valid, core_fold_busy, core_sec_evt, core_ded_evt;
  logic [15:0] core_sec, core_ded;
  logic        alu_inj_g, ir_inj_g;
  logic        fault_inj_en;

  assign alu_inj_g = inj_alu_en & fault_inj_en;
  assign ir_inj_g  = inj_ir_en  & fault_inj_en;

  core_complex u_core (
    .clk(clk_core), .rst_n(rst_core_n),
    .la_req(s_req[0]), .la_we(s_we), .la_addr(s_addr[23:0]), .la_wdata(s_wdata),
    .la_strb(s_be), .la_done(s_ack[0]), .la_rdata(s_rd0), .la_err(s_err[0]),
    .bw_req(c_req), .bw_we(c_we), .bw_addr(c_addr), .bw_wdata(c_wdata),
    .bw_ack(c_ack), .bw_rdata(c_rdata), .bw_err(c_err),
    .ext_run(btn_rise[0]), .ext_step(btn_rise[1]),
    .mem_seu_en(seu_mem_en), .mem_seu_sel(seu_mem_sel), .mem_seu_idx(seu_mem_idx),
    .mem_seu_bit(seu_mem_bit),
    .reg_seu_en(seu_reg_en), .reg_seu_acc(seu_reg_acc), .reg_seu_pc(seu_reg_pc),
    .alu_inj_en(alu_inj_g), .alu_inj_xor(inj_alu_xor),
    .ir_inj_en(ir_inj_g), .ir_inj_xor(inj_ir_xor),
    .o_running(core_run), .o_halt(core_halt), .o_pc(core_pc), .o_acc(core_acc),
    .o_steps(core_steps), .o_cycles(core_cycles), .o_ecc_sec_evt(core_sec_evt),
    .o_ecc_ded_evt(core_ded_evt), .o_fold_busy(core_fold_busy),
    .o_ans_valid(core_ans_valid), .o_ans(core_ans), .o_sec_cnt(core_sec),
    .o_ded_cnt(core_ded)
  );

  // ---------------------------------------------------------------------------
  // регистры платы (ведомый 1)
  // ---------------------------------------------------------------------------
  logic [7:0]  leds_csr;
  logic [63:0] led_pwm;
  logic [19:0] seg7_val;
  logic        seg7_en;
  logic [15:0] gpio_out_w;
  logic        uart_wr;
  logic [7:0]  uart_data;
  logic [15:0] uart_div, timer_div;
  logic        vid_en, ker_start, ker_cont;
  logic [1:0]  ker_sel;
  logic [63:0] ker_payload, ker_mult;
  logic        mem_refresh_en;
  logic [15:0] mem_trefi;
  logic [7:0]  mem_trcd, mem_trp, mem_trfc;
  logic [1:0]  mem_cl;
  logic [31:0] mem_tret;
  logic        uart_busy;
  logic        ker_busy;
  logic [11:0] ker_pix;
  logic [31:0] ker_frames, ker_kcyc, ker_errs;
  logic [31:0] vid_frames;
  logic [9:0]  vid_line;
  logic [31:0] mem_refs, mem_decay, mem_acc;

  csr_board u_csr (
    .clk(clk_core), .rst_n(rst_core_n),
    .s_req(s_req[1]), .s_we(s_we), .s_addr(s_addr[11:0]), .s_wdata(s_wdata), .s_be(s_be),
    .s_ack(s_ack[1]), .s_rdata(s_rd1), .s_err(s_err[1]),
    .st_pwr_good(pwr_good), .st_core_run(core_run), .st_cycles(core_cycles),
    .sw_db(sw_db), .btn_db(btn_db), .gpio_in(gpio_pins_in),
    .sysmon_temp(adc_temp), .sysmon_vcc(adc_vcc), .sysmon_vio(adc_vio),
    .uart_busy(uart_busy), .ker_busy(ker_busy), .ker_pix(ker_pix),
    .ker_frames(ker_frames), .ker_kcyc(ker_kcyc), .ker_errs(ker_errs),
    .vid_frames(vid_frames), .vid_line(vid_line),
    .mem_refs(mem_refs), .mem_decay(mem_decay), .mem_acc(mem_acc),
    .leds(leds_csr), .led_pwm(led_pwm), .seg7_val(seg7_val), .seg7_en(seg7_en),
    .gpio_out(gpio_out_w), .uart_wr(uart_wr), .uart_data(uart_data),
    .uart_div(uart_div), .timer_div(timer_div), .debounce_lim(debounce_lim),
    .fault_inj_en(fault_inj_en), .vid_en(vid_en), .ker_start(ker_start),
    .ker_cont(ker_cont), .ker_sel(ker_sel), .ker_payload(ker_payload),
    .ker_mult(ker_mult), .mem_refresh_en(mem_refresh_en), .mem_trefi(mem_trefi),
    .mem_trcd(mem_trcd), .mem_trp(mem_trp), .mem_trfc(mem_trfc), .mem_cl(mem_cl),
    .mem_tret(mem_tret)
  );

  uart_tx u_uart (
    .clk(clk_core), .rst_n(rst_core_n), .div(uart_div), .wr(uart_wr),
    .data(uart_data), .busy(uart_busy), .tx(uart_tx_o)
  );

  // ---------------------------------------------------------------------------
  // память: контроллер (ведомый 2) + модель чипа
  // ---------------------------------------------------------------------------
  logic [2:0]  ram_cmd;
  logic [1:0]  ram_ba;
  logic [12:0] ram_a;
  logic [63:0] ram_dqw, ram_dqr;
  logic [7:0]  ram_dqm;
  logic [31:0] chip_decay, chip_refs;
  logic [31:0] ctl_acc, ctl_ref;
  logic        ram_busy_nc;

  sdram_ctrl u_ramc (
    .clk(clk_core), .rst_n(rst_core_n),
    .req(s_req[2]), .we(s_we), .idx(s_addr[15:3]), .wdata(s_wdata), .be(s_be),
    .ack(s_ack[2]), .rdata(s_rd2),
    .refresh_en(mem_refresh_en), .t_refi(mem_trefi), .t_rcd(mem_trcd),
    .t_rp(mem_trp), .t_rfc(mem_trfc), .cl(mem_cl),
    .cmd(ram_cmd), .ba(ram_ba), .a(ram_a), .dq_wr(ram_dqw), .dqm(ram_dqm),
    .dq_rd(ram_dqr), .busy(ram_busy_nc), .n_acc(ctl_acc), .n_ref(ctl_ref)
  );
  assign s_err[2] = 1'b0;

  sdram_chip u_ramchip (
    .clk(clk_core), .rst_n(rst_core_n), .pwr_ok(pwr_good),
    .cmd(ram_cmd), .ba(ram_ba), .a(ram_a), .dq_wr(ram_dqw), .dqm(ram_dqm),
    .dq_rd(ram_dqr), .cl(mem_cl), .t_ret(mem_tret), .seed(32'h1F2E_3D4C),
    .seu_en(seu_ram_en), .seu_idx(seu_ram_idx), .seu_bit(seu_ram_bit),
    .n_decay(chip_decay), .n_refs(chip_refs)
  );
  assign mem_refs  = ctl_ref;
  assign mem_decay = chip_decay;
  assign mem_acc   = ctl_acc;

  // ---------------------------------------------------------------------------
  // видеопамять (ведомый 3): порт A — шина, порт B — развёртка
  // ---------------------------------------------------------------------------
  logic        vr_busy, vr_ack_q;
  logic [63:0] vr_rd;
  logic [10:0] fb_addr;
  logic [63:0] fb_data;
  logic        vr_we_a;

  assign vr_we_a = s_req[3] && !vr_busy && s_we;

  vram_dp #(.AW(11)) u_vram (
    .clk_a(clk_core), .we_a(vr_we_a), .addr_a(s_addr[13:3]), .wdata_a(s_wdata),
    .be_a(s_be), .rdata_a(vr_rd),
    .clk_b(clk_pix), .addr_b(fb_addr), .rdata_b(fb_data)
  );

  always_ff @(posedge clk_core or negedge rst_core_n) begin
    if (!rst_core_n) begin
      vr_busy  <= 1'b0;
      vr_ack_q <= 1'b0;
    end else begin
      vr_ack_q <= 1'b0;
      if (!vr_busy) begin
        if (s_req[3]) begin
          vr_busy  <= 1'b1;
          vr_ack_q <= 1'b1;
        end
      end else begin
        vr_busy <= 1'b0;
      end
    end
  end
  assign s_ack[3] = vr_ack_q;
  assign s_rd3    = vr_rd;
  assign s_err[3] = 1'b0;

  // ---------------------------------------------------------------------------
  // пиксельный движок (мастер 2) и развёртка VGA
  // ---------------------------------------------------------------------------
  logic        ker_busy_w;
  logic [31:0] ker_frames_w, ker_kcyc_w, ker_errs_w;
  logic [11:0] ker_pix_w;

  pixel_engine u_pix (
    .clk(clk_core), .rst_n(rst_core_n),
    .start(ker_start), .continuous(ker_cont), .kernel(ker_sel),
    .payload(ker_payload), .mult(ker_mult),
    .busy(ker_busy_w), .frames(ker_frames_w), .kcyc(ker_kcyc_w), .pix_idx(ker_pix_w),
    .m_req(p_req), .m_we(p_we), .m_addr(p_addr), .m_wdata(p_wdata), .m_be(p_be),
    .m_ack(p_ack), .m_err(p_err), .errs(ker_errs_w)
  );
  assign ker_busy   = ker_busy_w;
  assign ker_frames = ker_frames_w;
  assign ker_kcyc   = ker_kcyc_w;
  assign ker_errs   = ker_errs_w;
  assign ker_pix    = ker_pix_w;

  logic [9:0]  vid_hcnt_w, vid_vcnt_w;
  logic [31:0] vid_frames_w;

  vga_fb_scan u_vga (
    .clk(clk_pix), .rst_n(rst_pix_n), .enable(vid_en),
    .fb_addr(fb_addr), .fb_data(fb_data),
    .hs_n(vga_hs_n), .vs_n(vga_vs_n), .de(vga_de),
    .r(vga_r), .g(vga_g), .b(vga_b),
    .hcnt(vid_hcnt_w), .vcnt(vid_vcnt_w), .frames(vid_frames_w)
  );
  assign vid_frames = vid_frames_w;
  assign vid_line   = vid_vcnt_w;

  // ---------------------------------------------------------------------------
  // светодиоды (ШИМ 191 Гц при 200 МГц) и семисегментный индикатор (сканирование)
  // ---------------------------------------------------------------------------
  logic [11:0] pwm_pre;
  logic [7:0]  pwm_cnt;
  always_ff @(posedge clk_core or negedge rst_core_n) begin
    if (!rst_core_n) begin
      pwm_pre <= '0;
      pwm_cnt <= '0;
    end else begin
      pwm_pre <= pwm_pre + 12'd1;
      if (pwm_pre == 12'd0) pwm_cnt <= pwm_cnt + 8'd1;
    end
  end
  generate
    for (gi = 0; gi < 8; gi++) begin : g_led
      assign led[gi] = leds_csr[gi] & (pwm_cnt < led_pwm[8*gi +: 8]);
    end
  endgenerate

  logic [16:0] dcnt;
  logic [1:0]  dsel_seg;
  always_ff @(posedge clk_core or negedge rst_core_n) begin
    if (!rst_core_n) begin
      dcnt     <= '0;
      dsel_seg <= '0;
    end else begin
      dcnt <= dcnt + 17'd1;
      if (dcnt == 17'd0) dsel_seg <= dsel_seg + 2'd1;
    end
  end

  logic [3:0] nib;
  logic [6:0] segs;
  logic       dp_bit;
  assign nib    = seg7_val[4*dsel_seg +: 4];
  assign dp_bit = seg7_val[{3'b100, dsel_seg}];   // точки: биты 16..19
  always_comb begin
    case (nib)
      4'h0: segs = 7'h3F;  4'h1: segs = 7'h06;  4'h2: segs = 7'h5B;  4'h3: segs = 7'h4F;
      4'h4: segs = 7'h66;  4'h5: segs = 7'h6D;  4'h6: segs = 7'h7D;  4'h7: segs = 7'h07;
      4'h8: segs = 7'h7F;  4'h9: segs = 7'h6F;  4'hA: segs = 7'h77;  4'hB: segs = 7'h7C;
      4'hC: segs = 7'h39;  4'hD: segs = 7'h5E;  4'hE: segs = 7'h79;  default: segs = 7'h71;
    endcase
  end
  assign seg_n = ~{dp_bit, segs};
  assign dig_n = seg7_en ? ~(4'b0001 << dsel_seg) : 4'hF;

  assign gpio_out = gpio_out_w;

  // ---------------------------------------------------------------------------
  // отладка
  // ---------------------------------------------------------------------------
  assign dbg_running    = core_run;
  assign dbg_halt       = core_halt;
  assign dbg_pc         = core_pc;
  assign dbg_acc        = core_acc;
  assign dbg_steps      = core_steps;
  assign dbg_cycles     = core_cycles;
  assign dbg_ans_valid  = core_ans_valid;
  assign dbg_ans        = core_ans;
  assign dbg_sec        = core_sec;
  assign dbg_ded        = core_ded;
  assign dbg_fold_busy  = core_fold_busy;
  assign dbg_ker_busy   = ker_busy_w;
  assign dbg_ker_frames = ker_frames_w;
  assign dbg_vid_frames = vid_frames_w;
  assign dbg_mem_refs   = ctl_ref;
  assign dbg_mem_decay  = chip_decay;
  assign dbg_mem_acc    = ctl_acc;
  assign dbg_switches   = sw_db;
  assign dbg_buttons    = btn_db;

  // сигналы, которые намеренно не используются в этой версии (см. SPEC)
  logic unused_top;
  assign unused_top = ^{core_sec_evt, core_ded_evt, gpio_pins_in[0], ram_dqm[0],
                        chip_refs, ker_kcyc_w, ker_sel[1], ker_cont, timer_div, btn_rise[2],
                        vid_hcnt_w, mem_trp[0], vid_en, mem_cl[1], c_wdata[0], ker_payload[0],
                        dsel_seg[1], timer_div[0], ram_busy_nc, nc_rst_rise, nc_rst_fall,
                        nc_btn_fall, nc_sw_rise, nc_sw_fall, ram_dqr[0]};

endmodule

// verilator lint_on SYNCASYNCNET
