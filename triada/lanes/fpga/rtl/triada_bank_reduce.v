// triada_bank_reduce.v
// "Eights + collector" in hardware: sum of 32-bit words modulo 2^32-1.
//
// K lanes ("eights"). Every lane owns one memory bank (inferred block RAM) and one
// accumulator. Lanes never exchange data while they add. After the run, the lane
// results shift along a chain into one collector, which adds them with end-around carry.
//
// LAZY = 1 : wide lane accumulator, folded once at the end ("spiral at the end")
// LAZY = 0 : end-around carry after every addition
// CHECK = 1: every lane also keeps three residue paths (mod 255, 257, 65537),
//            computed from the data independently of the main sum. Because
//            255 * 257 * 65537 = 2^32-1, the three residues pin the result down (CRT).
//
// Fault injection ports (inj_*, dbg_acc0) are used in simulation only; fpga_top ties them off.
`default_nettype none

// Sequential remainder: one input bit per clock (shift and conditional subtract).
module mod_seq #(
    parameter integer W = 48,
    parameter integer MOD = 255,
    parameter integer RW = $clog2(MOD) + 1
) (
    input  wire          clk,
    input  wire          go,
    input  wire [W-1:0]  x,
    output wire [RW-1:0] r,
    output reg           valid
);
    reg [W-1:0]  sr;
    reg [RW-1:0] rem;
    reg [$clog2(W + 1):0] cnt;
    reg          run;
    wire [RW:0]  nxt = {rem, sr[W-1]};
    wire [RW:0]  sub = nxt - MOD;
    assign r = rem;
    initial begin run = 1'b0; valid = 1'b0; end
    always @(posedge clk) begin
        if (go) begin
            sr <= x; rem <= {RW{1'b0}}; cnt <= 0; run <= 1'b1; valid <= 1'b0;
        end else if (run) begin
            rem <= (nxt >= MOD) ? sub[RW-1:0] : nxt[RW-1:0];
            sr  <= sr << 1;
            cnt <= cnt + 1'b1;
            if (cnt == W - 1) begin
                run <= 1'b0; valid <= 1'b1;
            end
        end
    end
endmodule

// One eight: a private memory bank, a main accumulator and (optionally) three residue paths.
module triada_lane #(
    parameter integer AW = 9,
    parameter integer LAZY = 1,
    parameter integer CHECK = 1,
    parameter integer ACCW = 42,
    parameter integer W255 = 20,
    parameter integer W257 = 19,
    parameter integer W655 = 26,
    parameter integer INJ = 0,         // 1 only for lane 0
    parameter integer PIPE = 1         // 1: residue contributions registered one stage earlier
) (
    input  wire            clk,
    input  wire            clear,
    input  wire            active,      // RUN or DRAIN
    input  wire            rvalid,
    input  wire            rvalid2,     // rvalid delayed by one clock (PIPE)
    input  wire            shift,       // COLLECT: take the values of the next lane
    input  wire            we,
    input  wire [AW-1:0]   wr_addr,
    input  wire [31:0]     wr_data,
    input  wire [AW-1:0]   raddr,
    input  wire            inj_en,
    input  wire [ACCW-1:0] inj_mask,
    input  wire [ACCW-1:0] in_acc,
    input  wire [W255-1:0] in_255,
    input  wire [W257-1:0] in_p257,
    input  wire [W257-1:0] in_n257,
    input  wire [W655-1:0] in_p655,
    input  wire [W655-1:0] in_n655,
    output reg  [ACCW-1:0] acc,
    output reg  [W255-1:0] s255,
    output reg  [W257-1:0] p257,
    output reg  [W257-1:0] n257,
    output reg  [W655-1:0] p655,
    output reg  [W655-1:0] n655
);
    reg [31:0] mem [0:(1 << AW) - 1];
    reg [31:0] q;
    always @(posedge clk) begin
        if (we) mem[wr_addr] <= wr_data;
        q <= mem[raddr];
    end

    // residue contributions of one word (registered when PIPE = 1)
    wire [9:0]  w255  = q[7:0] + q[15:8] + q[23:16] + q[31:24];   // 256 = 1  (mod 255)
    wire [8:0]  wp257 = q[7:0] + q[23:16];                       // 256 = -1 (mod 257)
    wire [8:0]  wn257 = q[15:8] + q[31:24];
    wire [15:0] wp655 = q[15:0];                                 // 65536 = -1 (mod 65537)
    wire [15:0] wn655 = q[31:16];
    reg  [9:0]  r255_q;  reg [8:0] rp257_q, rn257_q;  reg [15:0] rp655_q, rn655_q;
    always @(posedge clk) begin
        r255_q <= w255; rp257_q <= wp257; rn257_q <= wn257; rp655_q <= wp655; rn655_q <= wn655;
    end
    wire        res_v   = (PIPE != 0) ? rvalid2 : rvalid;
    wire [9:0]  a255    = (PIPE != 0) ? r255_q  : w255;
    wire [8:0]  ap257   = (PIPE != 0) ? rp257_q : wp257;
    wire [8:0]  an257   = (PIPE != 0) ? rn257_q : wn257;
    wire [15:0] ap655   = (PIPE != 0) ? rp655_q : wp655;
    wire [15:0] an655   = (PIPE != 0) ? rn655_q : wn655;

    wire [ACCW-1:0] acc_cur = acc ^ ((INJ != 0 && inj_en) ? inj_mask : {ACCW{1'b0}});
    wire [32:0]     eac_sum = {1'b0, acc_cur[31:0]} + {1'b0, q};

    always @(posedge clk) begin
        if (clear) begin
            acc <= 0; s255 <= 0; p257 <= 0; n257 <= 0; p655 <= 0; n655 <= 0;
        end else if (active) begin
            if (rvalid) begin
                if (LAZY != 0) acc <= acc_cur + q;
                else           acc <= eac_sum[31:0] + eac_sum[32];
            end else begin
                acc <= acc_cur;
            end
            if (CHECK != 0 && res_v) begin
                s255 <= s255 + a255;
                p257 <= p257 + ap257;
                n257 <= n257 + an257;
                p655 <= p655 + ap655;
                n655 <= n655 + an655;
            end
        end else if (shift) begin
            acc <= in_acc; s255 <= in_255; p257 <= in_p257; n257 <= in_n257;
            p655 <= in_p655; n655 <= in_n655;
        end
    end
endmodule

module triada_bank_reduce #(
    parameter integer K = 16,           // number of lanes (eights), K >= 2
    parameter integer AW = 9,           // 2^AW words per lane bank
    parameter integer LAZY = 1,
    parameter integer CHECK = 1,
    parameter integer PIPE = 1,         // 1: pipelined residues + lazy collector ("spiral at the end")
    parameter integer LW = $clog2(K),
    parameter integer ACCW = (LAZY != 0) ? (32 + AW + 1) : 32
) (
    input  wire            clk,
    input  wire            rst,
    input  wire            wr_en,
    input  wire [LW-1:0]   wr_lane,
    input  wire [AW-1:0]   wr_addr,
    input  wire [31:0]     wr_data,
    input  wire            start,
    input  wire [AW:0]     len,          // words per lane, 0 .. 2^AW
    output reg             busy,
    output reg             done,
    output reg  [31:0]     result,
    output reg             check_ok,
    input  wire            inj_en,
    input  wire [ACCW-1:0] inj_mask,
    output wire [ACCW-1:0] dbg_acc0
);
    localparam [31:0] M = 32'hFFFF_FFFF;
    localparam integer W255 = 10 + AW + 1;
    localparam integer W257 = 9 + AW + 1;
    localparam integer W655 = 16 + AW + 1;
    localparam integer T255 = W255 + LW;
    localparam integer T257 = W257 + LW;
    localparam integer T655 = W655 + LW;

    localparam [2:0] S_IDLE = 3'd0, S_RUN = 3'd1, S_DRAIN = 3'd2, S_COLLECT = 3'd3,
                     S_CANON = 3'd4, S_CHECK = 3'd5, S_DONE = 3'd6;
    reg [2:0]  state;
    reg [AW:0] raddr;
    reg        rvalid;
    reg        rvalid2;
    reg [LW:0] ccnt;
    reg [1:0]  canon_step;

    wire clear  = (state == S_IDLE) && start;
    wire active = (state == S_RUN) || (state == S_DRAIN);
    wire shift  = (state == S_COLLECT);

    // Chains: lane i drives slice i and reads slice i+1; slice K is zero.
    wire [(K + 1) * ACCW - 1:0] c_acc;
    wire [(K + 1) * W255 - 1:0] c_255;
    wire [(K + 1) * W257 - 1:0] c_p257, c_n257;
    wire [(K + 1) * W655 - 1:0] c_p655, c_n655;
    assign c_acc[K * ACCW +: ACCW] = {ACCW{1'b0}};
    assign c_255[K * W255 +: W255] = {W255{1'b0}};
    assign c_p257[K * W257 +: W257] = {W257{1'b0}};
    assign c_n257[K * W257 +: W257] = {W257{1'b0}};
    assign c_p655[K * W655 +: W655] = {W655{1'b0}};
    assign c_n655[K * W655 +: W655] = {W655{1'b0}};

    genvar i;
    generate
        for (i = 0; i < K; i = i + 1) begin : lane
            wire [ACCW-1:0] a_o;
            wire [W255-1:0] s_o;
            wire [W257-1:0] p_o, n_o;
            wire [W655-1:0] pp_o, nn_o;
            triada_lane #(.AW(AW), .LAZY(LAZY), .CHECK(CHECK), .ACCW(ACCW),
                          .W255(W255), .W257(W257), .W655(W655), .INJ(i == 0 ? 1 : 0), .PIPE(PIPE)) u (
                .clk(clk), .clear(clear), .active(active), .rvalid(rvalid), .rvalid2(rvalid2), .shift(shift),
                .we(wr_en && (wr_lane == i)), .wr_addr(wr_addr), .wr_data(wr_data),
                .raddr(raddr[AW-1:0]), .inj_en(inj_en), .inj_mask(inj_mask),
                .in_acc(c_acc[(i + 1) * ACCW +: ACCW]), .in_255(c_255[(i + 1) * W255 +: W255]),
                .in_p257(c_p257[(i + 1) * W257 +: W257]), .in_n257(c_n257[(i + 1) * W257 +: W257]),
                .in_p655(c_p655[(i + 1) * W655 +: W655]), .in_n655(c_n655[(i + 1) * W655 +: W655]),
                .acc(a_o), .s255(s_o), .p257(p_o), .n257(n_o), .p655(pp_o), .n655(nn_o));
            assign c_acc[i * ACCW +: ACCW]  = a_o;
            assign c_255[i * W255 +: W255]  = s_o;
            assign c_p257[i * W257 +: W257] = p_o;
            assign c_n257[i * W257 +: W257] = n_o;
            assign c_p655[i * W655 +: W655] = pp_o;
            assign c_n655[i * W655 +: W655] = nn_o;
        end
    endgenerate

    assign dbg_acc0 = c_acc[0 +: ACCW];

    // Collector: fold lane 0's value modulo 2^32-1, add with end-around carry.
    wire [63:0] lv = {{(64 - ACCW){1'b0}}, c_acc[0 +: ACCW]};
    wire [32:0] f1 = {1'b0, lv[31:0]} + {1'b0, lv[63:32]};
    wire [32:0] f2 = {1'b0, f1[31:0]} + {32'b0, f1[32]};
    reg  [31:0] cacc;
    wire [32:0] cs = {1'b0, cacc} + {1'b0, f2[31:0]};
    // PIPE: the collector adds raw lane values into a wide register and folds once at the end
    localparam integer CWW = ACCW + LW + 1;
    reg  [CWW-1:0] cwide;
    reg  [32:0]    fa;
    reg  [31:0]    fb;
    wire [63:0]    cw64 = {{(64 - CWW){1'b0}}, cwide};
    reg  [T255-1:0] t255;
    reg  [T257-1:0] tp257, tn257;
    reg  [T655-1:0] tp655, tn655;

    // Final check: eight remainder units run in parallel.
    reg chk_go;
    wire [8:0]  r255_m, d255_m;
    wire [9:0]  r257_m, p257_m, n257_m;
    wire [17:0] r655_m, p655_m, n655_m;
    wire [7:0]  mv;
    mod_seq #(.W(32),   .MOD(255))   u_r255 (.clk(clk), .go(chk_go), .x(result), .r(r255_m), .valid(mv[0]));
    mod_seq #(.W(32),   .MOD(257))   u_r257 (.clk(clk), .go(chk_go), .x(result), .r(r257_m), .valid(mv[1]));
    mod_seq #(.W(32),   .MOD(65537)) u_r655 (.clk(clk), .go(chk_go), .x(result), .r(r655_m), .valid(mv[2]));
    mod_seq #(.W(T255), .MOD(255))   u_d255 (.clk(clk), .go(chk_go), .x(t255),   .r(d255_m), .valid(mv[3]));
    mod_seq #(.W(T257), .MOD(257))   u_p257 (.clk(clk), .go(chk_go), .x(tp257),  .r(p257_m), .valid(mv[4]));
    mod_seq #(.W(T257), .MOD(257))   u_n257 (.clk(clk), .go(chk_go), .x(tn257),  .r(n257_m), .valid(mv[5]));
    mod_seq #(.W(T655), .MOD(65537)) u_p655 (.clk(clk), .go(chk_go), .x(tp655),  .r(p655_m), .valid(mv[6]));
    mod_seq #(.W(T655), .MOD(65537)) u_n655 (.clk(clk), .go(chk_go), .x(tn655),  .r(n655_m), .valid(mv[7]));
    wire [9:0]  d257_m = (p257_m >= n257_m) ? (p257_m - n257_m) : (p257_m + 10'd257 - n257_m);
    wire [17:0] d655_m = (p655_m >= n655_m) ? (p655_m - n655_m) : (p655_m + 18'd65537 - n655_m);
    reg [1:0] chk_wait;

    always @(posedge clk) begin
        chk_go <= 1'b0;
        if (rst) begin
            state <= S_IDLE; busy <= 1'b0; done <= 1'b0; rvalid <= 1'b0; check_ok <= 1'b0;
            raddr <= 0; ccnt <= 0; cacc <= 0; result <= 0; chk_wait <= 0; rvalid2 <= 1'b0;
            cwide <= 0; canon_step <= 0;
            t255 <= 0; tp257 <= 0; tn257 <= 0; tp655 <= 0; tn655 <= 0;
        end else begin
            rvalid2 <= rvalid;
            case (state)
            S_IDLE: if (start) begin
                state <= S_RUN; busy <= 1'b1; done <= 1'b0; raddr <= 0; rvalid <= 1'b0;
                cacc <= 0; cwide <= 0; canon_step <= 0;
                t255 <= 0; tp257 <= 0; tn257 <= 0; tp655 <= 0; tn655 <= 0;
            end
            S_RUN: begin
                // read addresses 0 .. len-1 in all banks at once; data arrives one cycle later
                rvalid <= (raddr < len);
                if (raddr < len) raddr <= raddr + 1'b1;
                else state <= S_DRAIN;
            end
            S_DRAIN: begin
                rvalid <= 1'b0;
                if (!rvalid && !rvalid2) begin state <= S_COLLECT; ccnt <= 0; end
            end
            S_COLLECT: begin
                if (PIPE != 0) cwide <= cwide + {{(CWW - ACCW){1'b0}}, c_acc[0 +: ACCW]};
                else           cacc <= cs[31:0] + {31'b0, cs[32]};
                if (CHECK != 0) begin
                    t255  <= t255  + c_255[0 +: W255];
                    tp257 <= tp257 + c_p257[0 +: W257];
                    tn257 <= tn257 + c_n257[0 +: W257];
                    tp655 <= tp655 + c_p655[0 +: W655];
                    tn655 <= tn655 + c_n655[0 +: W655];
                end
                ccnt <= ccnt + 1'b1;
                if (ccnt == K - 1) state <= S_CANON;
            end
            S_CANON: begin
                if (PIPE != 0 && canon_step == 2'd0) begin
                    fa <= {1'b0, cw64[31:0]} + {1'b0, cw64[63:32]};      // first fold
                    canon_step <= 2'd1;
                end else if (PIPE != 0 && canon_step == 2'd1) begin
                    fb <= fa[31:0] + {31'b0, fa[32]};                      // second fold
                    canon_step <= 2'd2;
                end else begin
                    if (PIPE != 0) result <= (fb == M) ? 32'd0 : fb;
                    else           result <= (cacc == M) ? 32'd0 : cacc;
                    canon_step <= 2'd0;
                    if (CHECK != 0) begin state <= S_CHECK; chk_go <= 1'b1; chk_wait <= 0; end
                    else begin state <= S_DONE; check_ok <= 1'b1; end
                end
            end
            S_CHECK: begin
                if (chk_wait != 2'd2) chk_wait <= chk_wait + 1'b1;
                else if (&mv) begin
                    check_ok <= (r255_m == d255_m) && (r257_m == d257_m) && (r655_m == d655_m);
                    state <= S_DONE;
                end
            end
            S_DONE: begin
                busy <= 1'b0; done <= 1'b1; state <= S_IDLE;
            end
            default: state <= S_IDLE;
            endcase
        end
    end
endmodule

// FPGA top: only real ports, fault injection tied off.
module fpga_top #(
    parameter integer K = 16,
    parameter integer AW = 9,
    parameter integer LAZY = 1,
    parameter integer CHECK = 1,
    parameter integer PIPE = 1
) (
    input  wire                 clk,
    input  wire                 rst,
    input  wire                 wr_en,
    input  wire [$clog2(K)-1:0] wr_lane,
    input  wire [AW-1:0]        wr_addr,
    input  wire [31:0]          wr_data,
    input  wire                 start,
    input  wire [AW:0]          len,
    output wire                 busy,
    output wire                 done,
    output wire [31:0]          result,
    output wire                 check_ok
);
    localparam integer ACCW = (LAZY != 0) ? (32 + AW + 1) : 32;
    wire [ACCW-1:0] unused_dbg;
    triada_bank_reduce #(.K(K), .AW(AW), .LAZY(LAZY), .CHECK(CHECK), .PIPE(PIPE)) core (
        .clk(clk), .rst(rst), .wr_en(wr_en), .wr_lane(wr_lane), .wr_addr(wr_addr), .wr_data(wr_data),
        .start(start), .len(len), .busy(busy), .done(done), .result(result), .check_ok(check_ok),
        .inj_en(1'b0), .inj_mask({ACCW{1'b0}}), .dbg_acc0(unused_dbg));
endmodule
`default_nettype wire
