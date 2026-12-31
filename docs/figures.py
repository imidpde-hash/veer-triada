"""Draws every figure of the documentation from the data in this repository.

Run from the repository root:  python docs/figures.py
Writes docs/img/<name>.<language>.svg for English and Russian and the Russian overview docs/index.html. No packages needed.
"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "stand"))

W = 680
INK, SOFT, LINE, PAPER, PANEL = "#17212B", "#52606D", "#C9D1D9", "#FFFFFF", "#F4F6F8"
VEER, TRIADA, REFORGE = "#0E8A6D", "#3F51C7", "#B8621B"
TINT = {VEER: "#E3F3EE", TRIADA: "#E8EAF9", REFORGE: "#F8EBE0", INK: "#EDF0F3"}
BAD = "#C62F3B"
FONT = "font-family=\"'Segoe UI',system-ui,-apple-system,Roboto,'Helvetica Neue',Arial,sans-serif\""


class Figure:
    def __init__(self, title):
        self.items, self.title, self.y = [], title, 0

    def text(self, x, y, value, size=17, color=INK, weight=400, anchor="start"):
        self.items.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                          f'text-anchor="{anchor}">{escape(str(value))}</text>')

    def wrap(self, x, y, value, width, size=17, color=SOFT, weight=400, step=None):
        """Plain word wrap; `width` is in characters. Returns the y below the last line."""
        step, row = step or round(size * 1.35), ""
        for word in str(value).split():
            if row and len(row) + 1 + len(word) > width:
                self.text(x, y, row, size, color, weight)
                y, row = y + step, word
            else:
                row = f"{row} {word}".strip()
        if row:
            self.text(x, y, row, size, color, weight)
            y += step
        return y

    def rect(self, x, y, w, h, fill=PANEL, stroke=None, radius=10, width=1.5):
        edge = f' stroke="{stroke}" stroke-width="{width}"' if stroke else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}"{edge}/>')

    def line(self, points, color=SOFT, width=2, arrow=True, dash=False):
        path = "M" + " L".join(f"{x} {y}" for x, y in points)
        extra = ' marker-end="url(#a)"' if arrow else ""
        self.items.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}"'
                          f'{" stroke-dasharray=" + chr(34) + "6 5" + chr(34) if dash else ""}{extra}/>')

    def circle(self, x, y, r, fill, stroke=None):
        edge = f' stroke="{stroke}" stroke-width="1.5"' if stroke else ""
        self.items.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}"{edge}/>')

    def card(self, x, y, w, h, head, body, color, chars, size=16):
        self.rect(x, y, w, h, TINT[color], color)
        self.text(x + 16, y + 28, head, 18, INK, 650)
        self.wrap(x + 16, y + 52, body, chars, size)

    def save(self, name, height):
        body = "\n".join(self.items)
        (ROOT / "docs" / "img" / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" height="{height}" role="img" '
            f'aria-label="{escape(self.title)}" {FONT}>\n<title>{escape(self.title)}</title>\n'
            f'<defs><marker id="a" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0 0L10 5L0 10z" fill="{SOFT}"/></marker></defs>\n'
            f'<rect width="{W}" height="{height}" rx="14" fill="{PAPER}" stroke="{LINE}"/>\n{body}\n</svg>\n', "utf-8")


def heading(fig, title, sub, chars=66):
    fig.text(28, 44, title, 24, INK, 700)
    return fig.wrap(28, 72, sub, chars, 16) + 8


def veer(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    fig.rect(28, y, 250, 262, TINT[VEER], VEER)
    fig.text(44, y + 30, t["swarm"], 18, INK, 650)
    for n in range(64):
        col, row = n % 8, n // 8
        kind = VEER if n < 16 else "#7CC4B1" if n < 40 else "#FFFFFF"
        fig.circle(63 + col * 26, y + 58 + row * 22, 8, kind, VEER)
    fig.text(44, y + 248, t["legend"], 13.5, SOFT)
    steps, top = t["steps"], y
    for i, (head, body) in enumerate(steps):
        at = top + i * 74
        fig.rect(330, at, 322, 62, PANEL, LINE)
        fig.circle(354, at + 31, 14, VEER)
        fig.text(354, at + 36.5, i + 1, 15, PAPER, 700, "middle")
        fig.text(380, at + 26, head, 17, INK, 650)
        fig.text(380, at + 47, body, 14.5, SOFT)
        if i:
            fig.line([(354, at - 11), (354, at - 1)], arrow=False)
    fig.line([(280, y + 105), (304, y + 105), (304, y + 31), (326, y + 31)])
    bottom = top + len(steps) * 74 - 12
    fig.line([(326, bottom - 31), (153, bottom - 31), (153, y + 268)])
    fig.text(168, bottom - 41, t["back"], 14.5, SOFT)
    y = bottom + 34
    fig.text(28, y, t["law"], 17, INK, 650)
    law = 0b10110010_01101001_11001010_00110101
    for n in range(32):
        bit = law >> (31 - n) & 1
        fig.rect(28 + n * 19.5, y + 14, 17.5, 28, VEER if bit else PAPER, VEER, 3)
    y = fig.wrap(28, y + 70, t["lawnote"], 74, 15)
    fig.save(f"veer.{lang}.svg", y + 8)


def triada(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    fig.text(W / 2, y + 24, "248 + 16 = 264", 26, INK, 700, "middle")
    y += 44
    names, words = ("mod 15", "mod 16", "mod 17", "mod 31"), ((8, 1, 9), (8, 0, 8), (10, 16, 9), (0, 16, 16))
    for i, (name, (a, b, s)) in enumerate(zip(names, words)):
        x = 28 + i * 158
        fig.line([(W / 2, y - 6), (x + 75, y + 18)], LINE, 1.5, False)
        fig.rect(x, y + 20, 150, 92, TINT[TRIADA], TRIADA)
        fig.text(x + 75, y + 46, name, 17, TRIADA, 700, "middle")
        fig.text(x + 75, y + 72, f"{a} + {b}", 17, SOFT, 400, "middle")
        fig.text(x + 75, y + 99, s, 22, INK, 700, "middle")
    fig.text(28 + 3 * 158 + 75, y + 132, t["extra"], 14, SOFT, 400, "middle")
    y += 162
    fig.text(28, y, t["fault"], 18, BAD, 650)
    y = fig.wrap(28, y + 26, t["faultnote"], 72, 16)
    for i, (head, body, ok) in enumerate(t["views"]):
        at = y + 6 + i * 78
        fig.rect(28, at, 624, 66, PANEL, LINE)
        fig.rect(28, at, 8, 66, VEER if ok else BAD, None, 4)
        fig.text(52, at + 28, head, 17, INK, 650)
        fig.text(52, at + 51, body, 15, SOFT)
        fig.text(636, at + 41, t["yes"] if ok else t["no"], 17, VEER if ok else BAD, 700, "end")
    y += 6 + len(t["views"]) * 78 + 22
    fig.text(28, y, t["rule"], 18, INK, 650)
    for i, step in enumerate(t["flow"]):
        x = 28 + i * 211
        fig.rect(x, y + 16, 196, 58, TINT[TRIADA], TRIADA)
        fig.text(x + 98, y + 51, step, 16, INK, 600, "middle")
        if i:
            fig.line([(x - 14, y + 45), (x - 2, y + 45)])
    y = fig.wrap(28, y + 104, t["note"], 74, 15)
    fig.save(f"triada.{lang}.svg", y + 8)


def together(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    fig.rect(28, y, 624, 404, PAPER, REFORGE, 14, 2)
    fig.text(48, y + 32, t["reforge"], 18, REFORGE, 700)
    fig.wrap(48, y + 56, t["reforgenote"], 70, 15)
    top = y + 92
    fig.card(48, top, 270, 118, t["veer"], t["veernote"], VEER, 31, 15)
    fig.card(362, top, 270, 118, t["triada"], t["triadanote"], TRIADA, 31, 15)
    fig.card(362, top + 160, 270, 118, t["recount"], t["recountnote"], INK, 31, 15)
    fig.card(48, top + 160, 270, 118, t["commit"], t["commitnote"], VEER, 31, 15)
    fig.line([(320, top + 58), (358, top + 58)])
    fig.line([(497, top + 120), (497, top + 156)])
    fig.line([(360, top + 218), (322, top + 218)])
    fig.line([(183, top + 158), (183, top + 122)])
    y = y + 432
    for i, (color, head, body) in enumerate(((VEER, *t["alone"][0]), (TRIADA, *t["alone"][1]), (REFORGE, *t["alone"][2]))):
        at = y + i * 78
        fig.rect(28, at, 8, 62, color, None, 4)
        fig.text(50, at + 20, head, 17, INK, 650)
        fig.wrap(50, at + 42, body, 76, 15, step=19)
    fig.save(f"together.{lang}.svg", y + 3 * 78 + 6)


def wide(t, lang):
    """The recorded 512-cell trial, recomputed here: law 22, one residue changed at tick 1."""
    from veer_mini import neighborhoods, step
    from wide import batches, demo, ruleset
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    rule = ruleset()[22]
    last = sum(bit << j for j, (_, bit) in enumerate(batches(22, rule)[-1]))

    def forecast(law):
        state, rows = last, []
        for _ in range(8):
            state = step(law, neighborhoods(state, 512))
            rows.append([state >> j & 1 for j in range(512)])
        return rows

    truth = forecast(rule)
    trials = {mode: demo(mode) for mode in ("range", "triada")}
    laws = {"reference": trials["range"]["baseline"]["effective"], **{mode: d["trial"]["effective"] for mode, d in trials.items()}}
    for mode, (head, color) in zip(laws, t["rows"]):
        rows = forecast(int(laws[mode], 2))
        good = sum(a == b for r, q in zip(rows, truth) for a, b in zip(r, q))
        if mode in trials:
            assert good == trials[mode]["trial"]["future"], "the picture must show the recorded result"
        fig.text(28, y + 18, head, 17, INK, 650)
        fig.text(652, y + 18, f"{good:,} / 4,096".replace(",", " " if lang == "ru" else ","), 17, INK, 700, "end")
        fig.rect(28, y + 28, 624, 112, PANEL, None, 2)
        size, on, wrong = 624 / 512, [], []
        for r, (row, true) in enumerate(zip(rows, truth)):
            for c, (bit, real) in enumerate(zip(row, true)):
                if bit != real:
                    wrong.append((c, r))
                elif bit:
                    on.append((c, r))
        for cells, fill in ((on, color), (wrong, BAD)):
            if cells:
                path = "".join(f"M{28 + c * size:.2f} {y + 28 + r * 14}h{size:.2f}v14h-{size:.2f}z" for c, r in cells)
                fig.items.append(f'<path d="{path}" fill="{fill}"/>')
        y += 160
    y = fig.wrap(28, y + 8, t["note"], 74, 15)
    fig.save(f"demo-512.{lang}.svg", y + 8)


def guards(t, lang):
    """What each guard caught. Counts come from hybrid/results and from the enumeration of 2026-12-31."""
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    camp = json.loads((ROOT / "hybrid" / "results" / "verification.json").read_text("utf-8"))["campaigns"]
    proof = json.loads((ROOT / "evidence" / "verification-2026-12-31" / "core-proof.json").read_text("utf-8"))
    one, word, wrong = proof["single_faults_all_caught_by_triada"], proof["arbitrary_corrupted_words_all_caught_by_hybrid"], proof["wrong_operands_all_caught_by_hybrid"]
    table = [
        (t["cases"][0], one, None, one, one),
        (t["cases"][1], word, None, word - proof["of_those_missed_by_triada_alone"], word),
        (t["cases"][2], wrong, None, 0, wrong),
        (t["cases"][3], 1440, camp["matrix"]["range"]["alarms"], camp["matrix"]["triada"]["alarms"], camp["matrix"]["hybrid"]["alarms"]),
        (t["cases"][4], 384, None, camp["coupled"]["triada"]["alarms"], camp["coupled"]["hybrid"]["alarms"]),
        (t["cases"][5], 384, None, camp["operand"]["triada"]["alarms"], camp["operand"]["hybrid"]["alarms"]),
    ]
    for i, name in enumerate(t["guards"]):
        fig.text(352 + i * 105 + 48, y + 14, name, 15, INK, 650, "middle")
    y += 28
    for index, (case, total, *caught) in enumerate(table):
        if index in (0, 3):
            fig.text(28, y + 16, t["groups"][index // 3], 14.5, SOFT, 650)
            y += 28
        fig.wrap(28, y + 22, case, 38, 15.5, INK, step=19)
        fig.text(28, y + 60, f"{total:,}".replace(",", " " if lang == "ru" else ","), 13.5, SOFT)
        for i, value in enumerate(caught):
            x = 352 + i * 105
            if value is None:
                fig.rect(x, y, 97, 66, PANEL, None, 6)
                fig.text(x + 48, y + 38, t["none"], 13, SOFT, 400, "middle")
                continue
            share = value / total
            fill = "#0E3D7E" if share == 1 else "#5B8FD0" if share > 0.9 else "#FBE3E4"
            ink = PAPER if share > 0.9 else BAD
            label = "100 %" if share == 1 else "0 %" if share == 0 else f"{min(99.9, round(share * 100, 1))} %"
            fig.rect(x, y, 97, 66, fill, None, 6)
            fig.text(x + 48, y + 40, label if lang == "en" else label.replace(".", ","), 18, ink, 700, "middle")
        y += 76
    y = fig.wrap(28, y + 22, t["note"], 74, 15)
    fig.save(f"guards.{lang}.svg", y + 8)


def evidence(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    x0, step = 318, 47
    for i, name in enumerate(t["columns"]):
        x = x0 + i * step + 18
        fig.items.append(f'<text transform="translate({x + 5} {y + 128}) rotate(-58)" font-size="14.5" fill="{INK}">{escape(name)}</text>')
    y += 144
    for i, (color, claim, marks) in enumerate(t["claims"]):
        if i % 2 == 0:
            fig.rect(20, y - 4, 640, 46, PANEL, None, 6)
        fig.rect(28, y + 4, 6, 30, {"V": VEER, "T": TRIADA, "R": REFORGE, "B": INK}[color], None, 3)
        fig.wrap(42, y + 16 if len(claim) > 33 else y + 24, claim, 33, 15, INK, step=18)
        for c, mark in enumerate(marks):
            x = x0 + c * step + 18
            if mark == "1":
                fig.circle(x, y + 19, 9, {"V": VEER, "T": TRIADA, "R": REFORGE, "B": INK}[color])
            else:
                fig.circle(x, y + 19, 5, PAPER, LINE)
        y += 48
    y = fig.wrap(28, y + 28, t["note"], 74, 15)
    fig.save(f"evidence.{lang}.svg", y + 8)


def reforge(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    fig.rect(28, y, 290, 176, TINT[REFORGE], REFORGE)
    fig.rect(362, y, 290, 176, TINT[VEER], VEER)
    for x, side in ((44, t["left"]), (378, t["right"])):
        fig.text(x, y + 30, side[0], 18, INK, 650)
        at = y + 58
        for row in side[1:]:
            at = fig.wrap(x, at, row, 32, 15.5, step=20) + 8
    fig.rect(326, y - 6, 28, 188, INK, None, 6)
    fig.items.append(f'<text transform="translate(346 {y + 88}) rotate(-90)" font-size="16" font-weight="700" fill="{PAPER}" '
                     f'text-anchor="middle">{escape(t["barrier"])}</text>')
    y += 202
    fig.rect(28, y, 624, 58, PANEL, LINE)
    fig.text(W / 2, y + 36, t["oracle"], 17, INK, 650, "middle")
    fig.line([(173, y - 24), (173, y - 3)])
    fig.line([(507, y - 24), (507, y - 3)])
    y += 92
    for i, head in enumerate(t["head"]):
        fig.text((28, 392, 534, 652)[i], y, head, 14.5, SOFT, 650, "start" if i == 0 else "end")
    for i, row in enumerate(t["runs"]):
        at = y + 14 + i * 50
        fig.line([(28, at), (652, at)], LINE, 1, False)
        for j, cell in enumerate(row):
            fig.text((28, 392, 534, 652)[j], at + 31, cell, 16, INK if j else INK, 650 if j else 400, "start" if j == 0 else "end")
    y = fig.wrap(28, y + 14 + len(t["runs"]) * 50 + 30, t["note"], 74, 15)
    fig.save(f"reforge.{lang}.svg", y + 8)


def future(t, lang):
    fig = Figure(t["title"])
    y = heading(fig, t["title"], t["sub"])
    for i, name in enumerate(t["columns"]):
        fig.text(28 + i * 211 + 98, y + 14, name, 16, INK, 700, "middle")
    y += 28
    for color, lane, cells in ((VEER, "ВЕЕР" if lang == "ru" else "VEER", t["veer"]), (TRIADA, "Триада" if lang == "ru" else "Triada", t["triada"]),
                               (REFORGE, "Reforge", t["reforge"])):
        fig.text(28, y + 18, lane, 17, color, 700)
        y += 28
        for i, cell in enumerate(cells):
            x = 28 + i * 211
            fig.rect(x, y, 202, 128, TINT[color] if i < 1 else PAPER, color)
            if i == 2:
                fig.items[-1] = fig.items[-1].replace("/>", ' stroke-dasharray="6 5"/>')
            fig.wrap(x + 12, y + 25, cell, 23, 14.5, INK if i < 2 else SOFT, step=19)
            if i:
                fig.line([(x - 9, y + 64), (x - 1, y + 64)], arrow=False)
        y += 144
    fig.line([(533, y - 12), (533, y + 4)])
    fig.rect(28, y + 8, 624, 86, INK, None, 10)
    fig.text(48, y + 40, t["goal"], 18, PAPER, 700)
    fig.wrap(48, y + 64, t["goalnote"], 68, 15, "#D5DCE3", step=19)
    y = fig.wrap(28, y + 122, t["note"], 74, 15)
    fig.save(f"future.{lang}.svg", y + 8)


def main():
    words = json.loads((ROOT / "docs" / "figures.json").read_text("utf-8"))
    for lang, all_words in words.items():
        for name, draw in (("veer", veer), ("triada", triada), ("together", together), ("wide", wide), ("guards", guards),
                           ("evidence", evidence), ("reforge", reforge), ("future", future)):
            draw(all_words[name], lang)
    page = (ROOT / "docs" / "overview.template.html").read_text("utf-8")
    for name in ("together", "demo-512", "veer", "triada", "reforge", "evidence", "guards", "future"):
        svg = (ROOT / "docs" / "img" / f"{name}.ru.svg").read_text("utf-8")
        page = page.replace("{{" + name + "}}", svg.replace('id="a"', f'id="arrow-{name}"').replace("url(#a)", f"url(#arrow-{name})"))
    (ROOT / "docs" / "index.html").write_text(page, "utf-8")
    print("figures:", len(list((ROOT / "docs" / "img").glob("*.svg"))))


if __name__ == "__main__":
    main()
