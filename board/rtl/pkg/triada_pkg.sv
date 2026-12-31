// =============================================================================
// triada_pkg — общие определения виртуальной платы TRIADA (Rev 5, виртуальная).
//   * слово кольцевой машины Ring(32): обратный код, кольцевой перенос,
//     гашение "-0" при canon=1 (эталон: triada/ring.py, Ф0)
//   * коды команд и причины останова (эталон: triada/isa.py, Ф0)
//   * карта адресов системной шины и регистров платы
// Автор идеи и первый разработчик: Imre Mindak.
// =============================================================================
`ifndef TRIADA_PKG_SV
`define TRIADA_PKG_SV

package triada_pkg;

  // ---- слово кольцевой машины ----
  localparam int unsigned W = 32;
  typedef logic [W-1:0] word_t;

  // ---- коды операций: старшие 4 бита слова команды [31:28] ----
  localparam logic [3:0] OP_ILL   = 4'h0;
  localparam logic [3:0] OP_LDA   = 4'h1;
  localparam logic [3:0] OP_STO   = 4'h2;
  localparam logic [3:0] OP_ADD   = 4'h3;
  localparam logic [3:0] OP_NEG   = 4'h4;
  localparam logic [3:0] OP_ROT   = 4'h5;
  localparam logic [3:0] OP_TST   = 4'h6;
  localparam logic [3:0] OP_JMP   = 4'h7;
  localparam logic [3:0] OP_CTZ   = 4'h8;
  localparam logic [3:0] OP_FOLD  = 4'h9;
  localparam logic [3:0] OP_NFOLD = 4'hA;
  localparam logic [3:0] OP_STP   = 4'hB;

  // ---- условия TST: поле операнда [1:0] ----
  localparam logic [1:0] COND_Z = 2'd0;   // A == 0
  localparam logic [1:0] COND_N = 2'd1;   // A < 0 (старший бит)
  localparam logic [1:0] COND_L = 2'd2;   // A нечётно (младший бит)

  // ---- причины останова ядра ----
  localparam logic [3:0] HALT_NONE    = 4'd0;  // работает или не запускалось
  localparam logic [3:0] HALT_STP     = 4'd1;  // штатный STP
  localparam logic [3:0] HALT_ILLEGAL = 4'd2;  // неизвестная команда / плохой операнд
  localparam logic [3:0] HALT_PC_END  = 4'd3;  // выполнение вышло за конец программы
  localparam logic [3:0] HALT_STEPS   = 4'd4;  // предел шагов (hang)
  localparam logic [3:0] HALT_BADADDR = 4'd5;  // адрес операнда вне карты (strict)
  localparam logic [3:0] HALT_UNINIT  = 4'd6;  // чтение ячейки, которую не записывали
  localparam logic [3:0] HALT_PARITY  = 4'd7;  // неисправимая ошибка ECC
  localparam logic [3:0] HALT_BUSERR  = 4'd8;  // ошибка системной шины
  localparam logic [3:0] HALT_USER    = 4'd9;  // останов по команде хоста / шагу

  // ---- адресное пространство системной шины (байтовые адреса) ----
  localparam logic [31:0] MAP_STORE_BASE = 32'h1000_0000; // ядро: DMEM, IMEM, регистры ядра
  localparam logic [31:0] MAP_CSR_BASE   = 32'h4000_0000; // регистры платы, шаг 8 байт
  localparam logic [31:0] MAP_RAM_BASE   = 32'h8000_0000; // память, 64-битные слова
  localparam logic [31:0] MAP_VRAM_BASE  = 32'h9000_0000; // видеопамять, кадр 64x36 RGBA32

  // ---- окна ядра (операнд 16 бит) ----
  localparam logic [15:0] CORE_RAM_LO = 16'h8000;  // -> RAM, индекс слова = операнд - 0x8000
  localparam logic [15:0] CORE_RAM_HI = 16'h9FFF;  // 8192 слова (64 КБ)
  localparam logic [15:0] CORE_IO_LO  = 16'hFF00;  // -> CSR, смещение = (операнд - 0xFF00) * 8
  localparam logic [15:0] CORE_IO_HI  = 16'hFFFF;

  // ---- локальные адреса ядра (24 бита, относительно MAP_STORE_BASE) ----
  localparam logic [23:0] CX_DMEM_BASE = 24'h000000;  // DMEM[i] по адресу 8*i
  localparam logic [23:0] CX_IMEM_BASE = 24'h100000;  // IMEM[i] по адресу 0x100000 + 8*i
  localparam logic [23:0] CX_REG_BASE  = 24'h200000;  // регистры ядра

  // ---- регистры ядра (смещения от CX_REG_BASE) ----
  localparam logic [7:0] CR_CTRL     = 8'h00; // W: [0]RUN [1]STEP [2]HALT [3]RESET [4]CLR_VALID [5]CLR_ECC
                                              // R: [3:0] код останова, [4] running
  localparam logic [7:0] CR_CFG      = 8'h08; // [0]canon [1]strict_uninit [2]strict_addr [3]ecc_en [4]scrub
  localparam logic [7:0] CR_BEAT     = 8'h10; // тактов ожидания после каждой команды
  localparam logic [7:0] CR_LIMIT    = 8'h18; // число команд программы
  localparam logic [7:0] CR_MAXSTEPS = 8'h20; // предел шагов
  localparam logic [7:0] CR_STATUS   = 8'h28; // [0]running [4:1]halt [5]ans_valid [6]fold_busy
                                              // [7]ecc_sec_sticky [8]ecc_ded_sticky
  localparam logic [7:0] CR_ACC      = 8'h30;
  localparam logic [7:0] CR_PC       = 8'h38;
  localparam logic [7:0] CR_IR       = 8'h40;
  localparam logic [7:0] CR_STEPS    = 8'h48;
  localparam logic [7:0] CR_CYCLES   = 8'h50;
  localparam logic [7:0] CR_ANS      = 8'h58; // ячейка ANS на момент STP (сырое слово)
  localparam logic [7:0] CR_ECC      = 8'h60; // [15:0] исправлено, [31:16] неисправимо
  localparam logic [7:0] CR_ANSADDR  = 8'h68; // адрес ячейки ANS, 0xFFFF — нет
  localparam logic [7:0] CR_LASTFOLD = 8'h70; // тактов последней операции FOLD/NFOLD

  // ---- регистры платы (CSR), смещения от MAP_CSR_BASE, шаг 8 байт ----
  // Страница ядра (операнды 0xFF00..0xFFFF) обращается к тем же смещениям: 8*(операнд-0xFF00).
  localparam logic [11:0] R_SYS_ID      = 12'h000; // RO "TRIADA" + ревизия 5.0
  localparam logic [11:0] R_SYS_STATUS  = 12'h008; // RO [0]pwr_good [1]core_run [2]ker_busy [3]vid_on
  localparam logic [11:0] R_SCRATCH     = 12'h010; // RW
  localparam logic [11:0] R_CYCLES      = 12'h018; // RO тактов ядра с последнего сброса
  localparam logic [11:0] R_LEDS        = 12'h020; // RW [7:0] светодиоды (логика)
  localparam logic [11:0] R_LED_PWM     = 12'h028; // RW [8*i+:8] яркость светодиода i
  localparam logic [11:0] R_SEG7_VALUE  = 12'h030; // RW [15:0] четыре hex-цифры, [19:16] точки
  localparam logic [11:0] R_SEG7_CTRL   = 12'h038; // RW [0] индикатор включён
  localparam logic [11:0] R_SWITCHES    = 12'h040; // RO DIP после антидребезга [7:0]
  localparam logic [11:0] R_GPIO_OUT    = 12'h048; // RW [15:0]
  localparam logic [11:0] R_GPIO_IN     = 12'h050; // RO [15:0]
  localparam logic [11:0] R_UART_DATA   = 12'h058; // WO [7:0] байт в передатчик
  localparam logic [11:0] R_UART_STATUS = 12'h060; // RO [0] передатчик занят
  localparam logic [11:0] R_UART_DIV    = 12'h068; // RW тактов на бит
  localparam logic [11:0] R_TIMER_US    = 12'h070; // RO микросекунды с сброса
  localparam logic [11:0] R_TIMER_DIV   = 12'h078; // RW тактов на микросекунду
  localparam logic [11:0] R_SYSMON_TEMP = 12'h080; // RO код АЦП температуры [11:0]
  localparam logic [11:0] R_SYSMON_VCC  = 12'h088; // RO код АЦП VCCINT [11:0]
  localparam logic [11:0] R_SYSMON_VIO  = 12'h090; // RO код АЦП VCCIO [11:0]
  localparam logic [11:0] R_DEBOUNCE    = 12'h098; // RW тактов антидребезга DIP [23:0]
  localparam logic [11:0] R_FAULT_CTRL  = 12'h0A0; // RW [0] разрешить инжекцию от физики
  localparam logic [11:0] R_BUTTONS     = 12'h0A8; // RO [2:0] кнопки после антидребезга
  localparam logic [11:0] R_VID_CTRL    = 12'h400; // RW [0] вывод включён
  localparam logic [11:0] R_VID_FRAMES  = 12'h408; // RO кадров развёртки
  localparam logic [11:0] R_VID_LINE    = 12'h410; // RO текущая строка развёртки
  localparam logic [11:0] R_KER_CTRL    = 12'h420; // W [0] START (импульс); RW [1] CONT
  localparam logic [11:0] R_KER_STATUS  = 12'h428; // RO [0] BUSY, [31:16] индекс пикселя
  localparam logic [11:0] R_KER_SEL     = 12'h430; // RW [1:0] 0 hash, 1 wave, 2 sbox
  localparam logic [11:0] R_KER_PAYLOAD = 12'h438; // RW 64 бита входа ядра
  localparam logic [11:0] R_KER_MULT    = 12'h440; // RW 64-битный множитель
  localparam logic [11:0] R_KER_FRAMES  = 12'h448; // RO кадров, записанных движком
  localparam logic [11:0] R_KER_KCYC    = 12'h450; // RO такт ядра (увеличивается на кадр)
  localparam logic [11:0] R_KER_ERRS    = 12'h458; // RO ошибок шины движка
  localparam logic [11:0] R_MEM_CTRL    = 12'h600; // RW [0] refresh_en
  localparam logic [11:0] R_MEM_TREFI   = 12'h608; // RW [15:0] тактов между REF
  localparam logic [11:0] R_MEM_TIMING  = 12'h610; // RW [7:0] tRCD [15:8] tRP [23:16] tRFC [25:24] CL
  localparam logic [11:0] R_MEM_TRET    = 12'h618; // RW [31:0] удержание данных, тактов
  localparam logic [11:0] R_MEM_REFS    = 12'h620; // RO [31:0] выполнено REF
  localparam logic [11:0] R_MEM_DECAY   = 12'h628; // RO [31:0] событий потери заряда
  localparam logic [11:0] R_MEM_ACC     = 12'h630; // RO [31:0] обращений к памяти
  // ---- аппаратный сопроцессор Triad-X2 (Zero-Hallucination RBCT-36 + Dual-Lockstep) ----
  localparam logic [11:0] R_X2_CTRL     = 12'h700; // RW [1:0]tau [3:2]ring [7:4]slot [11:8]node [13:12]layer
  localparam logic [11:0] R_X2_OPA      = 12'h708; // RW [35:0] канал A (18 тритов RBCT-36)
  localparam logic [11:0] R_X2_OPB      = 12'h710; // RW [35:0] теневой канал B Dual-Lockstep
  localparam logic [11:0] R_X2_DELTA    = 12'h718; // RW [35:0] дельта транзакции (RBCT-36)
  localparam logic [11:0] R_X2_FAULT    = 12'h720; // RW [35:0] XOR A, [36] синфазная помеха -0
  localparam logic [11:0] R_X2_RES      = 12'h728; // RO [35:0] результат потритового АЛУ
  localparam logic [11:0] R_X2_STATUS   = 12'h730; // RO [0]lockstep [1]sec [2]clamp [3]ded [5:4]cout [15:8]syn
  localparam logic [11:0] R_X2_FRAME48  = 12'h738; // RO [47:0] упакованный кадр Triad-Frame-48

  localparam logic [63:0] SYS_ID_VALUE = 64'h5452_4941_4441_0500;  // "TRIADA" 5.0

  // ---- кольцевая арифметика (эталон ring.py) ----
  // "-0" (все единицы) гасится в +0 при canon = 1
  function automatic word_t ring_norm(input word_t x, input logic canon);
    return (canon && (&x)) ? '0 : x;
  endfunction

  // сложение по модулю 2^32 - 1: перенос из старшего разряда возвращается в младший
  function automatic word_t ring_add(input word_t a, input word_t b, input logic canon);
    logic [W:0] s;
    word_t r;
    s = {1'b0, a} + {1'b0, b};
    r = s[W-1:0] + {{(W-1){1'b0}}, s[W]};
    return ring_norm(r, canon);
  endfunction

  // минус: инверсия всех битов без "+1"
  function automatic word_t ring_neg(input word_t a, input logic canon);
    return ring_norm(~a, canon);
  endfunction

  // поворот влево на k = умножение на 2^k по модулю 2^32 - 1 (k уже взят mod 32)
  function automatic word_t ring_rot(input word_t a, input logic [4:0] k, input logic canon);
    logic [2*W-1:0] t;
    t = {a, a} << k;
    return ring_norm(t[2*W-1:W], canon);
  endfunction

  // число нулей в конце слова; для нуля — 32
  function automatic logic [5:0] ring_ctz(input word_t a);
    logic [5:0] n;
    n = 6'd32;
    for (int i = W - 1; i >= 0; i--) begin
      if (a[i]) n = 6'(i);
    end
    return n;
  endfunction

endpackage

`endif
