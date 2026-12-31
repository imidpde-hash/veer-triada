// =============================================================================
// vga_fb_scan — развёртка VGA 640x480@60 (пиксельный такт 25.175 МГц).
//   Тайминг (VESA 640x480@60, полярность синхро — отрицательная):
//     горизонталь: активных 640, перед синхро 16, синхро 96, задняя 48, всего 800;
//     вертикаль:   активных 480, перед синхро 10, синхро 2, задняя 33, всего 525.
//   Кадр видеопамяти 64x36 пикселей RGBA32 выводится масштабом 10x:
//     по горизонтали на всю ширину 640, по вертикали — строки 60..419
//     (чёрные поля сверху и снизу).
//   Конвейер: адрес слова VRAM выставляется в такте t, данные приходят в t+1;
//   синхро и DE задерживаются на такт, чтобы совпасть с данными.
// =============================================================================
module vga_fb_scan (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        enable,
  output logic [10:0] fb_addr,     // адрес 64-битного слова VRAM (порт B)
  input  logic [63:0] fb_data,     // слово VRAM, один такт спустя
  output logic        hs_n,
  output logic        vs_n,
  output logic        de,
  output logic [7:0]  r,
  output logic [7:0]  g,
  output logic [7:0]  b,
  output logic [9:0]  hcnt,
  output logic [9:0]  vcnt,
  output logic [31:0] frames
);
  localparam logic [9:0] H_ACT  = 10'd640;
  localparam logic [9:0] H_FP   = 10'd16;
  localparam logic [9:0] H_SYNC = 10'd96;
  localparam logic [9:0] H_TOT  = 10'd800;
  localparam logic [9:0] V_ACT  = 10'd480;
  localparam logic [9:0] V_FP   = 10'd10;
  localparam logic [9:0] V_SYNC = 10'd2;
  localparam logic [9:0] V_TOT  = 10'd525;
  localparam logic [9:0] FB_Y0  = 10'd60;
  localparam logic [9:0] FB_Y1  = 10'd420;   // 60 + 36 * 10

  logic [9:0] hc, vc;
  logic [5:0] fx, fy;       // индекс пикселя кадра по горизонтали (0..63) и вертикали (0..35)
  logic [3:0] sx, sy;       // отсчёт строк/столбцов внутри одного пикселя кадра (0..9)
  logic       hs_q, vs_q, de_q, half_q, in_q;

  wire act_x  = (hc < H_ACT);
  wire act_y  = (vc < V_ACT);
  wire in_fb  = enable && act_x && (vc >= FB_Y0) && (vc < FB_Y1);
  wire hs_c   = !((hc >= H_ACT + H_FP) && (hc < H_ACT + H_FP + H_SYNC));
  wire vs_c   = !((vc >= V_ACT + V_FP) && (vc < V_ACT + V_FP + V_SYNC));
  wire de_c   = act_x && act_y;

  assign fb_addr = {fy, fx[5:1]};
  assign hcnt    = hc;
  assign vcnt    = vc;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      hc     <= '0;
      vc     <= '0;
      fx     <= '0;
      sx     <= '0;
      fy     <= '0;
      sy     <= '0;
      frames <= '0;
    end else begin
      if (hc == H_TOT - 1) begin
        hc <= '0;
        fx <= '0;
        sx <= '0;
        if (vc == V_TOT - 1) begin
          vc     <= '0;
          frames <= frames + 32'd1;
        end else begin
          vc <= vc + 10'd1;
        end
        // вертикальный отсчёт пикселей кадра: сброс перед первой строкой кадра
        if (vc == FB_Y0 - 1) begin
          fy <= '0;
          sy <= '0;
        end else if (vc >= FB_Y0 && vc < FB_Y1) begin
          if (sy == 4'd9) begin
            sy <= '0;
            fy <= fy + 6'd1;
          end else begin
            sy <= sy + 4'd1;
          end
        end
      end else begin
        hc <= hc + 10'd1;
        if (act_x) begin
          if (sx == 4'd9) begin
            sx <= '0;
            fx <= fx + 6'd1;
          end else begin
            sx <= sx + 4'd1;
          end
        end
      end
    end
  end

  // конвейерные регистры выхода
  always_ff @(posedge clk) begin
    hs_q   <= hs_c;
    vs_q   <= vs_c;
    de_q   <= de_c;
    half_q <= fx[0];
    in_q   <= in_fb;
  end

  wire [31:0] px = half_q ? fb_data[63:32] : fb_data[31:0];

  assign hs_n = hs_q;
  assign vs_n = vs_q;
  assign de   = de_q;
  assign r    = in_q ? px[31:24] : 8'd0;
  assign g    = in_q ? px[23:16] : 8'd0;
  assign b    = in_q ? px[15:8]  : 8'd0;

endmodule
