"""Frontend: one self-contained HTML page with the pipeline drawing and the module graph."""
import html
import json
import math

from .atoms import module_edges

STAGES = ["Intake", "Analyse", "Spec", "Leak check", "Design", "Build", "Oracle", "Release"]
STYLE = """body{font:15px/1.5 system-ui;margin:2rem auto;max-width:980px;padding:0 1rem;color:#17202a}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #cbd2d9;padding:4px 8px;text-align:left}
svg{width:100%;height:auto}text{font:11px system-ui}input{width:6rem}.wrap{overflow-x:auto}"""


def _pipeline():
    boxes = "".join(
        f'<rect x="{i * 120 + 5}" y="20" width="100" height="40" rx="6" fill="{"#fde8e8" if i == 3 else "#e8f0fe"}" '
        f'stroke="#345"/><text x="{i * 120 + 55}" y="44" text-anchor="middle">{name}</text>'
        + (f'<path d="M{i * 120 + 105} 40h20" stroke="#345"/>' if i < len(STAGES) - 1 else "")
        for i, name in enumerate(STAGES))
    return f'<svg viewBox="0 0 970 80" role="img" aria-label="Pipeline stages">{boxes}</svg>'


def _graph(atoms):
    edges = module_edges(atoms)
    nodes = sorted({n for edge in edges for n in edge})
    if not nodes:
        return "<p>No imports between Python files found.</p>"
    spot = {n: (450 + 300 * math.cos(2 * math.pi * i / len(nodes)), 250 + 210 * math.sin(2 * math.pi * i / len(nodes)))
            for i, n in enumerate(nodes)}
    lines = "".join(f'<path d="M{spot[a][0]:.0f} {spot[a][1]:.0f}L{spot[b][0]:.0f} {spot[b][1]:.0f}" stroke="#9aa5b1"/>'
                    f'<circle cx="{spot[a][0] * .15 + spot[b][0] * .85:.0f}" cy="{spot[a][1] * .15 + spot[b][1] * .85:.0f}" r="3"/>'
                    for a, b in edges)
    labels = "".join(f'<text x="{x:.0f}" y="{y - 6:.0f}" text-anchor="middle">{html.escape(n)}</text>'
                     for n, (x, y) in spot.items())
    return f'<p>A dot marks the imported end of each line.</p><svg viewBox="0 0 900 500">{lines}{labels}</svg>'


def _rules(rules, units):
    """The answer of `logic decide`. A rule that is not confirmed is a guess: give the reason, not the formula."""
    if rules is None:
        return "<p>No rules learned yet. <code>reforge logic decide</code> adds them; a new <code>analyze</code> removes them.</p>"
    if not rules:
        return "<p><code>logic decide</code> found no yes/no decision to learn in this run.</p>"
    rows, open_ = "", ""
    for unit, rule in sorted(rules.items()):
        about = units.get(unit, {})
        if rule.get("confirmed") and rule["rust_and_python_identical"] is not False:
            facts = [f"<code>{html.escape(fact)}</code>" for fact in about.get("facts", [])] or [
                f"fact {i + 1}" for i in range(rule["possible_cases"].bit_length() - 1)]
            engines = "Rust and Python agree" if rule["rust_and_python_identical"] else "only Python ran"
            rows += (f"<tr><td>{html.escape(unit)}</td><td>{html.escape(about.get('module', '?') + '.' + about.get('name', '?'))}</td>"
                     f"<td><code>{html.escape(rule['formula'])}</code></td>"
                     f"<td>{'<br>'.join(f'{letter}: {fact}' for letter, fact in zip('abcde', facts))}</td>"
                     f"<td>{rule['observed_cases']} of {rule['possible_cases']}</td><td>{engines}</td></tr>")
        else:
            why = rule.get("does_not_fit_veer") or (
                "Rust and Python disagree, do not use this rule" if rule["rust_and_python_identical"] is False
                else f"{rule['observed_cases']} of {rule['possible_cases']} combinations seen")
            open_ += f"<li>{html.escape(unit)}: {html.escape(why)}</li>"
    shown = ("<p>Confirmed: the original was seen with every combination of these facts, and the rule gives its answer each time."
             " That no other fact matters is tested, not proven. The sign &not; means \"not\".</p>"
             '<div class="wrap"><table><tr><th>Unit</th><th>Function</th><th>Answer is yes when</th><th>Facts</th>'
             f"<th>Combinations seen</th><th>Engines</th></tr>{rows}</table></div>") if rows else "<p>No rule is confirmed.</p>"
    return shown + (f"<h3>Not confirmed</h3><ul>{open_}</ul>" if open_ else "")


def render(atoms, rules=None, units=None):
    rows = "".join(
        f"<tr><td>{html.escape(f['path'])}</td><td>{f['language']}</td><td>{f['bytes']}</td>"
        f"<td>{len(f.get('functions', []))}</td><td>{len(f.get('classes', []))}</td></tr>" for f in atoms["files"])
    compiled = "".join(
        f"<h3>{html.escape(f['path'])}</h3><pre>{html.escape(json.dumps(f['inspection'], indent=1, ensure_ascii=False))}</pre>"
        for f in atoms["files"] if "inspection" in f)
    skipped = "".join(f"<li>{html.escape(s['path'])}: {s['why']}</li>" for s in atoms["skipped"]) or "<li>none</li>"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Reforge report</title><style>{STYLE}</style>
<h1>Reforge: {html.escape(atoms['root'])}</h1>{_pipeline()}
<h2>Triada check (needs <code>serve</code>)</h2>
<form id="f">a <input name="a" value="248"> b <input name="b" value="16">
channel <input name="channel" value="1"> wrong residue <input name="value" value="9"> <button>Check</button></form>
<pre id="out"></pre><h2>Module graph</h2>{_graph(atoms)}
<h2>Confirmed rules (VEER)</h2>{_rules(rules, units or {})}
<h2>Molecules</h2><div class="wrap"><table><tr><th>File</th><th>Language</th><th>Bytes</th><th>Functions</th><th>Classes</th></tr>{rows}</table></div>
{"<h2>Compiled files</h2>" + compiled if compiled else ""}
<h2>Not opened</h2><ul>{skipped}</ul>
<script>document.getElementById("f").onsubmit=async e=>{{e.preventDefault();const o=document.getElementById("out");
try{{const r=await fetch("/api/check?"+new URLSearchParams(new FormData(e.target)));o.textContent=JSON.stringify(await r.json(),null,2)}}
catch(x){{o.textContent="Start the local server first: python -m reforge serve <out folder>"}}}}</script></html>"""
