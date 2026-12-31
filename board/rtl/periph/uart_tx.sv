// =============================================================================
// uart_tx — передатчик UART 8N1: старт-бит (0), 8 бит данных LSB first, стоп-бит (1).
// Длительность бита = div тактов (115200 бод при 200 МГц: div = 1736).
// Приём байта — импульсом wr, пока busy = 0. Сигнал tx — выход на линию платы.
// =============================================================================
module uart_tx (
  input  logic        clk,
  input  logic        rst_n,
  input  logic [15:0] div,
  input  logic        wr,
  input  logic [7:0]  data,
  output logic        busy,
  output logic        tx
);
  logic [9:0]  sh;      // {стоп, данные, старт}; sh[0] — текущий бит на линии
  logic [3:0]  bitn;    // сколько битовых интервалов прошло
  logic [15:0] cnt;
  logic        run;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sh   <= 10'h3FF;
      bitn <= 4'd0;
      cnt  <= 16'd0;
      run  <= 1'b0;
    end else if (!run) begin
      if (wr) begin
        sh   <= {1'b1, data, 1'b0};
        bitn <= 4'd0;
        cnt  <= 16'd0;
        run  <= 1'b1;
      end
    end else begin
      if (cnt + 16'd1 >= div) begin
        cnt  <= 16'd0;
        sh   <= {1'b1, sh[9:1]};
        bitn <= bitn + 4'd1;
        if (bitn == 4'd9) run <= 1'b0;
      end else begin
        cnt <= cnt + 16'd1;
      end
    end
  end

  assign tx   = run ? sh[0] : 1'b1;
  assign busy = run;

endmodule
