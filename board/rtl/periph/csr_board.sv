// =============================================================================
// csr_board — регистры платы (ведомый шины). Карта: triada_pkg (R_*).
//   Протокол: запрос s_req принимается, если блок свободен; ответ — ack-импульс
//   на следующем такте (блок занят этот такт). Запись с байтовыми масками.
//   Неизвестное смещение — s_err (DECERR). Запись в RO-регистр игнорируется.
// Страница ядра (операнды 0xFF00..) — те же смещения: ядро пишет в LED и т.д.
// =============================================================================
module csr_board
  import triada_pkg::*;
(
  input  logic        clk,
  input  logic        rst_n,
  // шина
  input  logic        s_req,
  input  logic        s_we,
  input  logic [11:0] s_addr,
  input  logic [63:0] s_wdata,
  input  logic [7:0]  s_be,
  output logic        s_ack,
  output logic [63:0] s_rdata,
  output logic        s_err,
  // состояние для чтения
  input  logic        st_pwr_good,
  input  logic        st_core_run,
  input  logic [63:0] st_cycles,
  input  logic [7:0]  sw_db,
  input  logic [2:0]  btn_db,
  input  logic [15:0] gpio_in,
  input  logic [11:0] sysmon_temp,
  input  logic [11:0] sysmon_vcc,
  input  logic [11:0] sysmon_vio,
  input  logic        uart_busy,
  input  logic        ker_busy,
  input  logic [11:0] ker_pix,
  input  logic [31:0] ker_frames,
  input  logic [31:0] ker_kcyc,
  input  logic [31:0] ker_errs,
  input  logic [31:0] vid_frames,
  input  logic [9:0]  vid_line,
  input  logic [31:0] mem_refs,
  input  logic [31:0] mem_decay,
  input  logic [31:0] mem_acc,
  // управляющие выходы
  output logic [7:0]  leds,
  output logic [63:0] led_pwm,
  output logic [19:0] seg7_val,
  output logic        seg7_en,
  output logic [15:0] gpio_out,
  output logic        uart_wr,
  output logic [7:0]  uart_data,
  output logic [15:0] uart_div,
  output logic [15:0] timer_div,
  output logic [23:0] debounce_lim,
  output logic        fault_inj_en,
  output logic        vid_en,
  output logic        ker_start,
  output logic        ker_cont,
  output logic [1:0]  ker_sel,
  output logic [63:0] ker_payload,
  output logic [63:0] ker_mult,
  output logic        mem_refresh_en,
  output logic [15:0] mem_trefi,
  output logic [7:0]  mem_trcd,
  output logic [7:0]  mem_trp,
  output logic [7:0]  mem_trfc,
  output logic [1:0]  mem_cl,
  output logic [31:0] mem_tret
);
  // ---- хранимые регистры ----
  logic [63:0] r_scratch, r_leds, r_led_pwm, r_seg7, r_seg7_en, r_gpio;
  logic [63:0] r_uart_div, r_timer_div, r_debounce, r_fault, r_vid_en;
  logic [63:0] r_ker_cont, r_ker_sel, r_ker_payload, r_ker_mult;
  logic [63:0] r_mem_ref, r_mem_trefi, r_mem_timing, r_mem_tret;
  logic [63:0] r_x2_ctrl, r_x2_opa, r_x2_opb, r_x2_delta, r_x2_fault;
  logic [35:0] x2_res;
  logic [63:0] x2_status;
  logic [47:0] x2_frame48;
  logic [63:0] r_timer_us;
  logic [15:0] tcnt;
  logic        busy;
  logic        ack_q;
  logic [63:0] rdata_q;
  logic        err_q;
  logic        uart_wr_q, ker_start_q;
  logic [7:0]  uart_data_q;

  // слияние с байтовыми масками
  function automatic logic [63:0] merge(input logic [63:0] o, input logic [63:0] n,
                                        input logic [7:0] be);
    logic [63:0] m;
    for (int i = 0; i < 8; i++) begin
      m[8*i +: 8] = {8{be[i]}};
    end
    return (o & ~m) | (n & m);
  endfunction

  // таблица адресов известных регистров
  function automatic logic is_known(input logic [11:0] a);
    case (a)
      R_SYS_ID, R_SYS_STATUS, R_SCRATCH, R_CYCLES, R_LEDS, R_LED_PWM, R_SEG7_VALUE,
      R_SEG7_CTRL, R_SWITCHES, R_GPIO_OUT, R_GPIO_IN, R_UART_DATA, R_UART_STATUS,
      R_UART_DIV, R_TIMER_US, R_TIMER_DIV, R_SYSMON_TEMP, R_SYSMON_VCC, R_SYSMON_VIO,
      R_DEBOUNCE, R_FAULT_CTRL, R_BUTTONS, R_VID_CTRL, R_VID_FRAMES, R_VID_LINE,
      R_KER_CTRL, R_KER_STATUS, R_KER_SEL, R_KER_PAYLOAD, R_KER_MULT, R_KER_FRAMES,
      R_KER_KCYC, R_KER_ERRS, R_MEM_CTRL, R_MEM_TREFI, R_MEM_TIMING, R_MEM_TRET,
      R_MEM_REFS, R_MEM_DECAY, R_MEM_ACC,
      R_X2_CTRL, R_X2_OPA, R_X2_OPB, R_X2_DELTA, R_X2_FAULT, R_X2_RES,
      R_X2_STATUS, R_X2_FRAME48: return 1'b1;
      default: return 1'b0;
    endcase
  endfunction

  // чтение регистра
  logic [63:0] rd_val;
  always_comb begin
    case (s_addr)
      R_SYS_ID:      rd_val = SYS_ID_VALUE;
      R_SYS_STATUS:  rd_val = {60'd0, r_vid_en[0], ker_busy, st_core_run, st_pwr_good};
      R_SCRATCH:     rd_val = r_scratch;
      R_CYCLES:      rd_val = st_cycles;
      R_LEDS:        rd_val = {56'd0, r_leds[7:0]};
      R_LED_PWM:     rd_val = r_led_pwm;
      R_SEG7_VALUE:  rd_val = r_seg7;
      R_SEG7_CTRL:   rd_val = r_seg7_en;
      R_SWITCHES:    rd_val = {56'd0, sw_db};
      R_GPIO_OUT:    rd_val = r_gpio;
      R_GPIO_IN:     rd_val = {48'd0, gpio_in};
      R_UART_STATUS: rd_val = {63'd0, uart_busy};
      R_UART_DIV:    rd_val = r_uart_div;
      R_TIMER_US:    rd_val = r_timer_us;
      R_TIMER_DIV:   rd_val = r_timer_div;
      R_SYSMON_TEMP: rd_val = {52'd0, sysmon_temp};
      R_SYSMON_VCC:  rd_val = {52'd0, sysmon_vcc};
      R_SYSMON_VIO:  rd_val = {52'd0, sysmon_vio};
      R_DEBOUNCE:    rd_val = r_debounce;
      R_FAULT_CTRL:  rd_val = r_fault;
      R_BUTTONS:     rd_val = {61'd0, btn_db};
      R_VID_CTRL:    rd_val = r_vid_en;
      R_VID_FRAMES:  rd_val = {32'd0, vid_frames};
      R_VID_LINE:    rd_val = {54'd0, vid_line};
      R_KER_CTRL:    rd_val = {62'd0, r_ker_cont[0], ker_busy};
      R_KER_STATUS:  rd_val = {32'd0, 4'd0, ker_pix, 15'd0, ker_busy};
      R_KER_SEL:     rd_val = r_ker_sel;
      R_KER_PAYLOAD: rd_val = r_ker_payload;
      R_KER_MULT:    rd_val = r_ker_mult;
      R_KER_FRAMES:  rd_val = {32'd0, ker_frames};
      R_KER_KCYC:    rd_val = {32'd0, ker_kcyc};
      R_KER_ERRS:    rd_val = {32'd0, ker_errs};
      R_MEM_CTRL:    rd_val = r_mem_ref;
      R_MEM_TREFI:   rd_val = r_mem_trefi;
      R_MEM_TIMING:  rd_val = r_mem_timing;
      R_MEM_TRET:    rd_val = r_mem_tret;
      R_MEM_REFS:    rd_val = {32'd0, mem_refs};
      R_MEM_DECAY:   rd_val = {32'd0, mem_decay};
      R_MEM_ACC:     rd_val = {32'd0, mem_acc};
      R_X2_CTRL:     rd_val = r_x2_ctrl;
      R_X2_OPA:      rd_val = r_x2_opa;
      R_X2_OPB:      rd_val = r_x2_opb;
      R_X2_DELTA:    rd_val = r_x2_delta;
      R_X2_FAULT:    rd_val = r_x2_fault;
      R_X2_RES:      rd_val = {28'd0, x2_res};
      R_X2_STATUS:   rd_val = x2_status;
      R_X2_FRAME48:  rd_val = {16'd0, x2_frame48};
      default:       rd_val = 64'd0;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      r_scratch    <= '0;
      r_leds       <= '0;
      r_led_pwm    <= {8{8'hFF}};
      r_seg7       <= '0;
      r_seg7_en    <= 64'd1;
      r_gpio       <= '0;
      r_uart_div   <= 64'd1736;      // 115200 бод при 200 МГц
      r_timer_div  <= 64'd200;       // 200 тактов на микросекунду
      r_debounce   <= 64'd10000;     // 50 мкс при 200 МГц
      r_fault      <= 64'd1;
      r_vid_en     <= '0;
      r_ker_cont   <= '0;
      r_ker_sel    <= '0;
      r_ker_payload<= 64'h0102_0304_0506_0708;
      r_ker_mult   <= 64'h5851_F42D_4C95_7F2D;
      r_mem_ref    <= 64'd1;
      r_mem_trefi  <= 64'd1560;      // 7.8 мкс при 200 МГц
      r_mem_timing <= 64'h0000_0000_0200_0903;  // tRCD=3, tRP=3, tRFC=9, CL=2
      r_mem_tret   <= 64'd12_800_000; // 64 мс при 200 МГц
      r_x2_ctrl    <= 64'd1;          // tau=+1 (COMMIT), ring=0, slot=0, node=0
      r_x2_opa     <= '0;
      r_x2_opb     <= '0;
      r_x2_delta   <= '0;
      r_x2_fault   <= '0;
      r_timer_us   <= '0;
      tcnt         <= '0;
      busy         <= 1'b0;
      ack_q        <= 1'b0;
      rdata_q      <= '0;
      err_q        <= 1'b0;
      uart_wr_q    <= 1'b0;
      uart_data_q  <= '0;
      ker_start_q  <= 1'b0;
    end else begin
      ack_q       <= 1'b0;
      uart_wr_q   <= 1'b0;
      ker_start_q <= 1'b0;

      // микросекундный таймер
      if (tcnt + 16'd1 >= r_timer_div[15:0]) begin
        tcnt       <= '0;
        r_timer_us <= r_timer_us + 64'd1;
      end else begin
        tcnt <= tcnt + 16'd1;
      end

      if (!busy) begin
        if (s_req) begin
          busy   <= 1'b1;
          err_q  <= !is_known(s_addr);
          rdata_q<= rd_val;
          if (s_we) begin
            case (s_addr)
              R_SCRATCH:     r_scratch    <= merge(r_scratch, s_wdata, s_be);
              R_LEDS:        r_leds       <= merge(r_leds, s_wdata, s_be);
              R_LED_PWM:     r_led_pwm    <= merge(r_led_pwm, s_wdata, s_be);
              R_SEG7_VALUE:  r_seg7       <= merge(r_seg7, s_wdata, s_be);
              R_SEG7_CTRL:   r_seg7_en    <= merge(r_seg7_en, s_wdata, s_be);
              R_GPIO_OUT:    r_gpio       <= merge(r_gpio, s_wdata, s_be);
              R_UART_DATA: begin
                if (s_be[0]) begin
                  uart_wr_q   <= 1'b1;
                  uart_data_q <= s_wdata[7:0];
                end
              end
              R_UART_DIV:    r_uart_div   <= merge(r_uart_div, s_wdata, s_be);
              R_TIMER_DIV:   r_timer_div  <= merge(r_timer_div, s_wdata, s_be);
              R_DEBOUNCE:    r_debounce   <= merge(r_debounce, s_wdata, s_be);
              R_FAULT_CTRL:  r_fault      <= merge(r_fault, s_wdata, s_be);
              R_VID_CTRL:    r_vid_en     <= merge(r_vid_en, s_wdata, s_be);
              R_KER_CTRL: begin
                if (s_be[0]) begin
                  ker_start_q <= s_wdata[0];
                  r_ker_cont  <= {63'd0, s_wdata[1]};
                end
              end
              R_KER_SEL:     r_ker_sel    <= merge(r_ker_sel, s_wdata, s_be);
              R_KER_PAYLOAD: r_ker_payload<= merge(r_ker_payload, s_wdata, s_be);
              R_KER_MULT:    r_ker_mult   <= merge(r_ker_mult, s_wdata, s_be);
              R_MEM_CTRL:    r_mem_ref    <= merge(r_mem_ref, s_wdata, s_be);
              R_MEM_TREFI:   r_mem_trefi  <= merge(r_mem_trefi, s_wdata, s_be);
              R_MEM_TIMING:  r_mem_timing <= merge(r_mem_timing, s_wdata, s_be);
              R_MEM_TRET:    r_mem_tret   <= merge(r_mem_tret, s_wdata, s_be);
              R_X2_CTRL:     r_x2_ctrl    <= merge(r_x2_ctrl, s_wdata, s_be);
              R_X2_OPA:      r_x2_opa     <= merge(r_x2_opa, s_wdata, s_be);
              R_X2_OPB:      r_x2_opb     <= merge(r_x2_opb, s_wdata, s_be);
              R_X2_DELTA:    r_x2_delta   <= merge(r_x2_delta, s_wdata, s_be);
              R_X2_FAULT:    r_x2_fault   <= merge(r_x2_fault, s_wdata, s_be);
              default: ;
            endcase
          end
        end
      end else begin
        // второй такт транзакции: ответ
        ack_q <= 1'b1;
        busy  <= 1'b0;
      end
    end
  end

  assign s_ack   = ack_q;
  assign s_rdata = rdata_q;
  assign s_err   = err_q & ack_q;

  // ---- выходы платы ----
  assign leds           = r_leds[7:0];
  assign led_pwm        = r_led_pwm;
  assign seg7_val       = r_seg7[19:0];
  assign seg7_en        = r_seg7_en[0];
  assign gpio_out       = r_gpio[15:0];
  assign uart_wr        = uart_wr_q;
  assign uart_data      = uart_data_q;
  assign uart_div       = r_uart_div[15:0];
  assign timer_div      = r_timer_div[15:0];
  assign debounce_lim   = r_debounce[23:0];
  assign fault_inj_en   = r_fault[0];
  assign vid_en         = r_vid_en[0];
  assign ker_start      = ker_start_q;
  assign ker_cont       = r_ker_cont[0];
  assign ker_sel        = r_ker_sel[1:0];
  assign ker_payload    = r_ker_payload;
  assign ker_mult       = r_ker_mult;
  assign mem_refresh_en = r_mem_ref[0];
  assign mem_trefi      = r_mem_trefi[15:0];
  assign mem_trcd       = r_mem_timing[7:0];
  assign mem_trp        = r_mem_timing[15:8];
  assign mem_trfc       = r_mem_timing[23:16];
  assign mem_cl         = r_mem_timing[25:24];
  assign mem_tret       = r_mem_tret[31:0];

  triad_x2_unit u_x2 (
    .ctrl_i(r_x2_ctrl),
    .opa_i(r_x2_opa[35:0]),
    .opb_i(r_x2_opb[35:0]),
    .delta_i(r_x2_delta[35:0]),
    .fault_i(r_x2_fault[36:0]),
    .res_o(x2_res),
    .status_o(x2_status),
    .frame48_o(x2_frame48)
  );

endmodule
