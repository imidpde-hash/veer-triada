// =============================================================================
// sdram_chip — поведенческая модель SDRAM-подобного чипа (упрощённый протокол).
//   Организация: 4 банка x 256 строк x 8 столбцов x 64 бита = 8192 слова (64 КБ).
//   Команды cmd[2:0]: 0 NOP, 1 ACT (ba, строка a[7:0]), 2 RD (ba, столбец a[2:0]),
//                     3 WR (ba, столбец, маска dqm), 4 PRE (a[10]=1: все банки), 5 REF.
//   Задержка чтения CL = 2 или 3 такта после команды RD.
//   Физика удержания: строка, не обновлявшаяся дольше t_ret тактов, теряет заряд.
//     Потеря фиксируется при активации или обновлении строки: в каждом её слове
//     переворачивается один случайный бит (детерминированно, по seed), таймер строки
//     перезапускается. Снятие питания (pwr_ok=0) помечает все строки как утраченные:
//     при следующей активации их содержимое становится случайным.
//   SEU: переворот одного бита слова по внешнему приказу (радиационный сбой).
// Ограничения: полный набор JEDEC-таймингов не проверяется; тайминги выдерживает контроллер.
// =============================================================================
module sdram_chip #(
  parameter int unsigned BANKS = 4,
  parameter int unsigned ROWS  = 256,
  parameter int unsigned COLS  = 8
) (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        pwr_ok,
  input  logic [2:0]  cmd,
  input  logic [1:0]  ba,
  input  logic [12:0] a,
  input  logic [63:0] dq_wr,
  input  logic [7:0]  dqm,
  output logic [63:0] dq_rd,
  input  logic [1:0]  cl,
  input  logic [31:0] t_ret,
  input  logic [31:0] seed,
  input  logic        seu_en,
  input  logic [12:0] seu_idx,
  input  logic [5:0]  seu_bit,
  output logic [31:0] n_decay,
  output logic [31:0] n_refs
);
  localparam int unsigned NW = BANKS * ROWS * COLS;
  localparam int unsigned NR = BANKS * ROWS;

  logic [63:0] mem      [0:NW-1];
  logic [31:0] last_ref [0:NR-1];
  logic        lost     [0:NR-1];
  logic [7:0]  open_row [0:BANKS-1];
  logic [BANKS-1:0] open_v;
  logic [7:0]  ref_row;
  logic [31:0] now;
  logic [63:0] rd0, rd1, rd2;

  // хэш для детерминированной "случайности" физики (SplitMix64)
  function automatic logic [63:0] mix64(input logic [63:0] x);
    logic [63:0] z;
    z = x + 64'h9E37_79B9_7F4A_7C15;
    z = (z ^ (z >> 30)) * 64'hBF58_476D_1CE4_E5B9;
    z = (z ^ (z >> 27)) * 64'h94D0_49BB_1331_11EB;
    return z ^ (z >> 31);
  endfunction

  // новое значение слова после потери заряда строки
  function automatic logic [63:0] decay_word(input logic [12:0] wi, input logic lostf,
                                             input logic [63:0] old, input logic [31:0] seedv,
                                             input logic [31:0] nowv);
    logic [63:0] h;
    h = mix64({32'd0, seedv} ^ {51'd0, wi} ^ {nowv, 32'd0});
    return lostf ? h : (old ^ (64'd1 << h[5:0]));
  endfunction

  assign dq_rd = (cl == 2'd3) ? rd2 : rd1;

  wire [9:0]  rid_act = {ba, a[7:0]};
  wire [12:0] widx    = {ba, open_row[ba], a[2:0]};

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      now     <= '0;
      ref_row <= '0;
      n_decay <= '0;
      n_refs  <= '0;
      open_v  <= '0;
      rd0     <= '0;
      rd1     <= '0;
      rd2     <= '0;
      for (int b = 0; b < BANKS; b++) open_row[b] <= '0;
      for (int r = 0; r < NR; r++) begin
        last_ref[r] <= '0;
        lost[r]     <= ~pwr_ok;      // при снятии питания данные не сохраняются
      end
    end else begin
      now <= now + 32'd1;
      rd1 <= rd0;
      rd2 <= rd1;
      case (cmd)
        3'd1: begin  // ACT: проверка удержания, затем восстановление заряда строки
          if (lost[rid_act] || ((now - last_ref[rid_act]) > t_ret)) begin
            for (int c = 0; c < COLS; c++) begin
              mem[{rid_act, 3'(c)}] <= decay_word({rid_act, 3'(c)}, lost[rid_act],
                                                  mem[{rid_act, 3'(c)}], seed, now);
            end
            if (!lost[rid_act]) n_decay <= n_decay + 32'd1;
          end
          // активация восстанавливает заряд строки (как чтение в настоящей DRAM)
          lost[rid_act]     <= 1'b0;
          last_ref[rid_act] <= now;
          open_row[ba] <= a[7:0];
          open_v[ba]   <= 1'b1;
        end

        3'd2: begin  // RD: данные фиксируются в момент команды
          rd0 <= mem[widx];
        end

        3'd3: begin  // WR с маской байтов
          for (int c = 0; c < 8; c++) begin
            if (!dqm[c]) mem[widx][8*c +: 8] <= dq_wr[8*c +: 8];
          end
        end

        3'd4: begin  // PRE
          if (a[10]) open_v <= '0;
          else       open_v[ba] <= 1'b0;
        end

        3'd5: begin  // REF: обновляется строка ref_row во всех банках
          for (int b = 0; b < BANKS; b++) begin
            if (lost[{2'(b), ref_row}] || ((now - last_ref[{2'(b), ref_row}]) > t_ret)) begin
              for (int c = 0; c < COLS; c++) begin
                mem[{2'(b), ref_row, 3'(c)}] <= decay_word({2'(b), ref_row, 3'(c)},
                                                           lost[{2'(b), ref_row}],
                                                           mem[{2'(b), ref_row, 3'(c)}],
                                                           seed, now);
              end
              if (!lost[{2'(b), ref_row}]) n_decay <= n_decay + 32'd1;
              lost[{2'(b), ref_row}] <= 1'b0;
            end
            last_ref[{2'(b), ref_row}] <= now;
          end
          ref_row <= ref_row + 8'd1;
          n_refs  <= n_refs + 32'd1;
        end

        default: ;
      endcase

      if (seu_en) mem[seu_idx] <= mem[seu_idx] ^ (64'd1 << seu_bit);
    end
  end

endmodule
