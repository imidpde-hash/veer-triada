"use strict";

const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const fmt = n => String(n).padStart(2, "0");
const hood = n => n.toString(2).padStart(5, "0");
const bit = (number, n) => (number >>> n) & 1;
const grouped = bits => bits.match(/.{4}/g).join(" ");
const layerName = {row: "Реальность", prediction: "Прогноз", errors: "Ошибки"};
const defaults = {mode: "table", source: "demo", seed: 42, world: 7, tacts: 64, horizon: 8, early: true};
const demos = {
  parity: {...defaults, source: "parity", mode: "extended", world: 42, tacts: 1},
  fork: {...defaults, world: 3},
  logic: {...defaults, source: "logic", mode: "formula"},
  one: {...defaults, source: "logic", mode: "formula", tacts: 1},
  switch: {...defaults, source: "switch", change: 16, tacts: 40, early: false},
};
let run = null;
let pos = 0;
let selected = 0;
let layer = "row";
let playing = null;
let busy = false;
let chartRows = [];
let cellWidth = 0;
const left = 32;
let benchmarkLoaded = false;
let dictionary = null;
let pageStart = 0;

const normalize = text => text.toLowerCase().replaceAll("ё", "е").replace(/\s/g,"");
async function openDictionary() {
  try {
    const [terms, formulas] = await Promise.all(["glossary","formulas"].map(
      name => request("/reports/" + name + ".json")));
    dictionary = [...terms, ...formulas].map(t => ({...t, search: normalize(t.term
      ? t.term + " " + t.meaning : t.expression + " " + t.law + " " + t.code +
        (t.code === "^^^^abcde" ? " чётность пяти" : ""))}));
    renderTerms();
  } catch (e) {$("termCount").textContent = "Словарь не загрузился. " + e.message;}
}
function renderTerms() {
  if (!dictionary) return;
  const q = normalize($("termSearch").value);
  const entries = dictionary.filter(t => t.search.includes(q));
  if (pageStart >= entries.length) pageStart = 0;
  const last = Math.min(pageStart + 6, entries.length);
  $("termCount").textContent = entries.length ? (pageStart + 1) + "–" + last + " из " + entries.length :
    "Совпадений нет. Попробуйте XOR или IF.";
  $("nextTerms").hidden = entries.length <= 6;
  $("nextTerms").textContent = last === entries.length ? "К началу" : "Следующие 6";
  $("previousTerms").disabled = pageStart === 0;
  $("previousTerms").hidden = entries.length <= 6;
  $("terms").replaceChildren();
  for (const t of entries.slice(pageStart, last)) {
    const term = document.createElement("dt"), meaning = document.createElement("dd");
    term.textContent = t.term || t.expression;
    meaning.textContent = t.meaning || grouped(t.law);
    if (t.law) {
      const b = document.createElement("button");
      b.textContent = "Проверить закон";
      b.onclick = () => {
        if (busy) return;
        const cfg = {...demos.parity, source:"custom", rule:t.law};
        location.hash = "lab";
        setForm(cfg);
        perform(cfg);
      };
      meaning.className = "formulaEntry";
      meaning.append(b);
    }
    $("terms").append(term, meaning);
  }
}
$("termSearch").oninput = () => {pageStart = 0; renderTerms();};
$("nextTerms").onclick = () => {pageStart += 6; renderTerms();};
$("previousTerms").onclick = () => {pageStart = Math.max(0,pageStart-6); renderTerms();};

function icons(root = document) {
  for (const i of root.querySelectorAll("i[data-icon]")) {
    i.style.setProperty("--icon", "url(/assets/" + i.dataset.icon + ".svg)");
    i.setAttribute("aria-hidden", "true");
  }
}

function notice(message = "", error = false) {
  const box = $("notice");
  box.hidden = !message;
  box.className = error ? "error" : "";
  box.textContent = message;
  if (message) box.scrollIntoView({block: "nearest"});
}

function section() {
  const hash = location.hash.slice(1);
  const target = ["tests", "guide"].includes(hash) ? hash : "lab";
  for (const id of ["lab", "tests", "guide"]) $(id).hidden = id !== target;
  for (const id of ["save", "picture"]) $(id).hidden = target !== "lab";
  for (const a of all("nav a")) {
    const active = a.hash === "#" + target;
    a.classList.toggle("active", active);
    if (active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  pause();
  if (target === "tests" && !benchmarkLoaded) loadBench();
  if (target === "guide" && !dictionary) openDictionary();
  if (target === "lab" && run) draw();
}

async function request(path, data) {
  const response = await fetch(path, data === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Не удалось выполнить запрос");
  return result;
}

function sourceChanged() {
  const source = $("source").value;
  const rows = source === "rows";
  const switches = source === "switch";
  const visible = {world: !rows, rule: source === "custom", rows, holdout: rows,
    change: switches, early: !rows && !switches, tacts: !rows,
    horizon: !rows || Number($("holdout").value) === 0};
  for (const [name, show] of Object.entries(visible)) {
    $(name + "Wrap").hidden = !show;
    $(name).disabled = !show;
  }
  $("worldText").textContent = ["logic", "parity", "custom"].includes(source) ? "Seed строки" : "Мир";
}

function setForm(config) {
  $("settings").reset();
  document.querySelector('input[name=mode][value="' + config.mode + '"]').checked = true;
  for (const key of ["source", "seed", "world", "tacts", "horizon", "rule", "change", "holdout"]) {
    if (key in config) $(key).value = config[key];
  }
  $("early").checked = config.early;
  $("rows").value = config.rows ? config.rows.join("\n") : "";
  sourceChanged();
}

function readForm() {
  const cfg = {mode: document.querySelector("input[name=mode]:checked").value,
    source: $("source").value, early: $("early").checked};
  for (const key of ["seed", "world", "tacts", "horizon", "change", "holdout"]) {
    if (!$(key).disabled) cfg[key] = Number($(key).value);
  }
  if (cfg.source === "rows") cfg.rows = $("rows").value.trim().split(/\r?\n/);
  if (cfg.source === "custom") cfg.rule = $("rule").value.trim();
  return cfg;
}

function pause() {
  clearInterval(playing);
  playing = null;
  $("play").firstElementChild.dataset.icon = "player-play";
  $("play").setAttribute("aria-label", "Воспроизвести такты");
  icons($("play"));
}

async function perform(cfg, original = null) {
  if (busy) return;
  busy = true;
  pause();
  $("run").disabled = true;
  notice();
  try {
    if (original && !(await request("/api/verify", original)).match) {
      throw new Error("Повтор не совпал с файлом. Текущий эксперимент сохранён на экране.");
    }
    const result = await request("/api/run", cfg);
    if (original) setForm(result.config);
    run = result;
    $("probe").hidden = true;
    $("scrollplot").scrollTop = 0;
    $("status").textContent = "Локально";
    $("status").classList.add("ok");
    $("save").disabled = false;
    $("picture").disabled = false;
    $("verified").textContent = "";
    $("data").hidden = false;
    $("time").max = run.tacts;
    const c = run.config;
    const src = {demo: "Мир №" + c.world, switch: "Смена после " + c.change, logic: "Простая формула",
      parity: "Чётность пяти", custom: "Свой закон", rows: "Свои строки"}[c.source];
    const mode = {table: "Таблицы", formula: "Формулы 1.0", extended: "Формулы 1.1"}[c.mode];
    $("context").textContent = [src, mode, "Seed " + c.seed].join("  ·  ");
    $("reportContext").textContent = $("context").textContent;
    selected = run.forks.length ? run.forks[0][0] : run.frames.at(-1).counts.indexOf(Math.max(...run.frames.at(-1).counts));
    setLayer("row", false);
    show(run.tacts);
    collapse(true);
    if (original) notice("Файл проверен. Все такты и прогноз совпали.");
  } catch (e) {
    if (e instanceof TypeError) {
      $("status").textContent = "Нет связи";
      $("status").classList.remove("ok");
    }
    notice(e.message, true);
  } finally {
    busy = false;
    $("run").disabled = false;
  }
}

function setLayer(name, redraw = true) {
  layer = name;
  for (const button of all("[data-layer]")) button.setAttribute("aria-pressed", button.dataset.layer === name);
  if (redraw && run) draw();
}

function metric(title, value, total, icon, good = false) {
  return '<div class="metric ' + (good ? "perfect" : "") + '"><span><i data-icon="' + icon + '"></i>' +
    title + '</span><strong>' + value + '</strong>' + (total ? '<em>/ ' + total + '</em>' : "") + '</div>';
}

function show(tact) {
  if (!run) return;
  pos = Math.min(run.tacts, Math.max(1, tact));
  const f = run.frames[pos - 1];
  const last = pos === run.tacts;
  $("prev").disabled = pos <= 1;
  $("play").disabled = run.tacts <= 1;
  $("next").disabled = last;
  $("time").value = pos;
  $("timeText").textContent = fmt(pos) + " / " + fmt(run.tacts);
  $("metrics").innerHTML =
    metric("Такт", pos, run.config.tacts, "activity") +
    metric("Увидено", f.seen, 32, "eye") +
    metric("Кристалл", f.crystals, 32, "snowflake") +
    (last ? metric("Прогноз", run.score.hits ?? "—", run.score.total, "focus-2", run.score.total === run.score.hits)
      : metric("Ошибки", f.errors, 64, "focus-2"));
  icons($("metrics"));
  memory(f);
  law(f, last);
  draw();
}

function memory(f) {
  $("memCount").textContent = f.crystals + " из 32";
  const frag = document.createDocumentFragment();
  for (let n = 0; n < 32; n++) {
    const button = document.createElement("button");
    const seen = bit(f.mask, n);
    button.className = bit(f.lock, n) ? (bit(f.values, n) ? "" : "zero") : seen ? "experience" : "unseen";
    button.textContent = seen ? bit(f.values, n) : "?";
    button.title = hood(n) + " → " + (seen ? bit(f.values, n) : "нет данных");
    button.setAttribute("aria-label", button.title);
    button.setAttribute("aria-pressed", n === selected);
    button.dataset.n = n;
    frag.append(button);
  }
  const oldFocus = $("bits").contains(document.activeElement);
  $("bits").replaceChildren(frag);
  if (oldFocus) $("bits").children[selected].focus({preventScroll: true});
  const n = selected;
  const unseen = !bit(f.mask, n);
  const lock = bit(f.lock, n);
  $("phase").textContent = unseen ? "Развилка" : lock ? "Кристалл" : "Наблюдение";
  $("phase").className = "tag" + (unseen ? " warn" : lock ? "" : " learning");
  $("pattern").innerHTML = hood(n) + ' → <b>' + (unseen ? "?" : bit(f.values, n)) + '</b>';
  const v = f.votes[n];
  $("vote").innerHTML = '<span>За 1 · ' + v + '</span><span>За 0 · ' + (64 - v) + '</span>';
  $("bar").style.width = (v / 64 * 100) + "%";
  const detail = unseen ? "Нет наблюдений. Гипотеза лидера — " + f.law[31 - n] + "."
    : "Наблюдений " + f.counts[n] + ". " + (lock ? "Значение закреплено у всех миров."
      : "Согласие с памятью " + f.streak[n] + " из 3.");
  $("reason").textContent = (f.thawed.includes(n) ? "Кристалл снят. " : "") + detail;
  const canReveal = pos === run.tacts && run.truth !== null && run.forks.length > 0;
  $("reveal").hidden = !canReveal;
  if (!canReveal) $("probe").hidden = true;
  $("reveal").textContent = $("probe").hidden ? "Сверить догадки" : "Скрыть сверку";
}

function law(f, last) {
  const tag = $("lawStatus");
  const rawDelta = [...f.raw].filter((v, i) => v !== f.law[i]).length;
  const known = run.truth !== null;
  const seen = f.seen;
  const exact = last && known && run.truthHits === 32 && seen === 32;
  tag.className = "tag" + (seen < 32 ? " warn" : exact ? "" : " learning");
  tag.textContent = seen < 32 ? "Нет данных для " + (32 - seen) + " из 32" :
    exact ? "Закон восстановлен" : !last ? "Идёт отбор" : known ? "Совпало " + run.truthHits + " из 32" : "Свои данные";
  $("lawTitle").textContent = f.program ? "Программа лидера" : "Закон роя";
  const line = (label, text) => '<p><span>' + label + '</span><code>' + text + '</code></p>';
  $("law").innerHTML = (f.program ? line("Формула", f.program) : "") + line("Ответ роя", grouped(f.law)) +
    (last && known ? line("Реальность", grouped(run.truth)) : "");
  const notes = [];
  if (f.program) {
    notes.push("Поправок памяти к формуле — " + rawDelta + ".");
    if (last && known) notes.push("Без поправок совпало " + run.rawHits + " из 32.");
  }
  if (f.thawed.length) notes.push("Снято фиксаций — " + f.thawed.length + ".");
  if (!last) notes.push("Ошибок до отбора — " + f.errors + " из 64. Новых кристаллов — " + f.locked.length + ".");
  else {
    notes.push("На известных случаях совпало " + run.seenHits + " из " + seen + ".");
    if (seen < 32 && known) notes.push("По всему закону — " + run.truthHits + " из 32, включая догадки.");
    if (!run.score.total) notes.push("Будущих строк для сверки нет.");
    notes.push("Горизонт — " + run.future.length + ". Спорных клеток — " + run.score.fan +
      ". Зависят от догадок — " + run.score.unsupported + ".");
  }
  $("summary").textContent = notes.join(" ");
  $("jump").hidden = run.config.source !== "switch";
  if (!$("jump").hidden) {
    $("jump").textContent = last ? "Момент смены · такт " + (run.config.change + 1) : "К итогу опыта";
  }
  $("audit").innerHTML = "Разных законов — " + f.unique + " из 64. Закон лидера поддерживают " + f.support +
    ". Чистых тактов подряд — " + f.clean + "." +
    (last ? " " + (run.mature ? "Порог созревания достигнут." : "Порог созревания ещё не достигнут.") : "") +
    "<br>SHA-256 состояния на такте " + pos + "<br><code>" + f.hash + "</code>" +
    "<br>SHA-256 полного отчёта<br><code>" + run.digest + "</code>";
}

// Map the recorded 64-cell rows directly to device pixels. No simulated data in the UI.
function draw() {
  if (!run || $("lab").hidden) return;
  const canvas = $("grid");
  const width = Math.floor($("scrollplot").clientWidth);
  if (!width) return;
  const dpr = window.devicePixelRatio || 1;
  const cell = (width - left - 3) / 64;
  cellWidth = cell;
  const height = Math.min(16, Math.max(10, Math.round(cell * 1.24)));
  const gap = cell >= 8 ? 2 : 1;
  const last = pos === run.tacts;
  const rows = run.frames.slice(0, pos);
  const ahead = last ? run.future : [];
  const count = rows.length + ahead.length;
  const h = 22 + count * height + (ahead.length ? 23 : 0);
  canvas.width = width * dpr;
  canvas.height = h * dpr;
  canvas.style.height = h + "px";
  const c = canvas.getContext("2d");
  c.scale(dpr, dpr);
  c.textBaseline = "middle";
  c.font = '11px Consolas, monospace';
  c.textAlign = "center";
  c.fillStyle = "#94a4b9";
  for (const n of [1, 8, 16, 24, 32, 40, 48, 56, 64]) c.fillText(n, left + (n - .5) * cell - 1, 7);
  chartRows = [];
  let y = 21;
  function paint(row, label, future, prev) {
    const actual = future ? row.actual : row.row;
    const prediction = row.prediction;
    c.textAlign = "right";
    c.fillStyle = future ? "#91aeff" : "#91a0b3";
    c.fillText(label, left - 8, y + height / 2);
    for (let i = 0; i < 64; i++) {
      const wrong = actual && actual[i] !== prediction[i];
      const divided = future && row.votes[i] > 0 && row.votes[i] < 64;
      let color;
      if (layer === "errors") color = !actual ? "#8daaff" : wrong ? "#f9be70" : "#253140";
      else if (future && divided) color = prediction[i] === "1" ? "#f9be70" : "#6b4c29";
      else if (future) color = prediction[i] === "1" ? "#8daaff" : "#26324c";
      else color = row[layer][i] === "1" ? "#60e2c1" : "#23313e";
      const x = Math.round(left + cell * i);
      const w = Math.round(left + cell * (i + 1)) - x - gap;
      c.fillStyle = color;
      c.beginPath();
      c.roundRect(x, y, w, height - gap, Math.min(1.7, w / 3));
      c.fill();
    }
    chartRows.push({y, height, future, row, prev, label});
    y += height;
  }
  rows.forEach((f, i) => paint(f, fmt(i + 1), false, i ? rows[i-1].row : run.initial));
  if (ahead.length) {
    c.textAlign = "left";
    c.fillStyle = "#a9bdff";
    c.fillText("Прогноз", left, y + 11);
    c.fillStyle = "#344158";
    c.fillRect(left + 59, y + 10, width - left - 62, 1);
    y += 23;
    ahead.forEach((f, i) => paint(f, "+" + (i + 1), true, i ? ahead[i-1].prediction : rows.at(-1).row));
  }
  const legend = layer === "errors" ? [["amber","Ошибка"], ["","Совпадение"], ...(last && !run.score.total ? [["blue","Нет сверки"]] : [])]
    : [["mint","1"], ["","0"], ...(last ? [["blue","Прогноз"],["amber","Спор роя"]] : [])];
  $("legend").innerHTML = legend.map(([color, txt]) => '<span class="' + color + '">' + txt + '</span>').join("");
  canvas.setAttribute("aria-label", layerName[layer] + ". Наблюдений " + rows.length + ", будущих строк " + ahead.length);
  readout();
}

function readout() {
  if (!run) return;
  const f = run.frames[pos - 1];
  $("readout").textContent = "Такт " + pos + " · ошибок " + f.errors + "/64 · новых кристаллов " + f.locked.length +
    (f.thawed.length ? " · снято " + f.thawed.length : "");
}

function inspectCell(event, click) {
  const box = $("grid").getBoundingClientRect();
  const x = Math.floor((event.clientX - box.left - left) / cellWidth);
  const y = event.clientY - box.top;
  const item = chartRows.find(r => y >= r.y && y < r.y + r.height);
  if (!item || x < 0 || x >= 64) return readout();
  const {future, row, prev, label} = item;
  const n = [-2,-1,0,1,2].map(j => prev[(x + j + 64) % 64]).join("");
  const truth = future ? row.actual : row.row;
  const message = "Такт " + label + " · клетка " + (x+1) + " · " + n + " → " + row.prediction[x] +
    (truth ? " · факт " + truth[x] : "") + (future ? " · за 1 " + row.votes[x] + "/64" : "") +
    (future && row.unknown[x] === "1" ? " · гипотеза" : "");
  if (click) {
    pause();
    selected = parseInt(n, 2);
    if (!future) show(row.tact);
    else memory(run.frames[pos - 1]);
  }
  $("readout").textContent = message;
}

function table(labels, rows) {
  return "<table><thead><tr>" + labels.map(x => "<th>" + x + "</th>").join("") +
    "</tr></thead><tbody>" + rows.map(row => "<tr>" + row.map(x => "<td>" + x + "</td>").join("") +
    "</tr>").join("") + "</tbody></table>";
}

async function loadBench() {
  try {
    const [result, study, replicates] = await Promise.all(["summary","control","devices"].map(
      name => request("/reports/" + name + ".json")));
    const pct = n => (n * 100 / study.total).toFixed(2).replace(".", ",");
    $("paired").innerHTML = table(["Метод", "Верно", "Доля верных ответов", "Точность"],
      [["Поиск по каталогу","lookup"], ["Рой формул 1.1","swarm"], ["Рой таблиц","table"]].map(([label,key]) =>
        [label, study[key] + " / " + study.total,
         '<meter aria-label="' + label + '" value="' + study[key] + '" max="' + study.total + '"></meter>',
         pct(study[key]) + " %"]));
    $("pairedVerdict").textContent = "Рой формул уступил поиску на " + pct(study.lookup-study.swarm) +
      " процентного пункта. По отдельным законам у роя " + study.wins + " побед, " + study.ties + " ничьих и " +
      study.losses + " поражения.";
    $("devices").innerHTML = table(["Устройство", "Среда", "Python", "Секунды", "Совпадение"],
      replicates.runs.map(r => [r.label, r.os, r.python, r.elapsedSeconds.toFixed(2).replace(".", ","),
        r.match ? '<strong class="mint-text">6 / 6 · оба отпечатка</strong>' : "Расхождение"]));
    $("bench").innerHTML = table(["Версия", "Ср. тактов", "Увиденное", "Весь закон", "Прогноз 512/512"],
      [["Оригинал", result.mini], ["Независимая", result.blind]].map(([label, row]) =>
        [label, row.meanTacts.replace(".", ","), ...["observed","full","perfect"].map(k => row[k] + " / " + row.runs)]));
    const names = {xor: "XOR двух битов", nested: "XOR и OR", mux: "Выбор по центру",
      majority3: "Большинство из 3", parity5: "Чётность пяти", random: "Случайные законы", mixed: "Смешанные законы"};
    const rows = Object.entries(result.families).map(([name, row]) => {
      const scores = ["extended","library11","formula","short","evolution","table","majority"].map(k => row[k]);
      const best = Math.max(...scores);
      return [names[name], ...scores.map(v => v === best ? '<strong class="mint-text">' + v + '</strong>' : v)];
    });
    $("holdoutResult").innerHTML = table(["Закон", "Рой 1.1", "Поиск 1.1", "Рой 1.0", "Поиск 1.0", "Эволюция", "Таблицы", "Частый ответ"], rows);
    benchmarkLoaded = true;
  } catch (e) {notice("Нет сводки испытаний. " + e.message, true);}
}

$("settings").addEventListener("submit", e => {
  e.preventDefault();
  perform(readForm());
});
$("source").addEventListener("change", sourceChanged);
$("holdout").addEventListener("input", sourceChanged);
function collapse(closed) {
  $("settings").classList.toggle("collapsed", closed);
  $("expand").setAttribute("aria-expanded", !closed);
}
$("expand").onclick = () => collapse(!$("settings").classList.contains("collapsed"));
$("restoreDefaults").onclick = () => {setForm(demos.parity); perform(demos.parity);};
for (const b of all("[data-demo]")) b.onclick = () => {
  if (busy) return;
  if (location.hash !== "#lab") location.hash = "lab";
  const config = demos[b.dataset.demo];
  setForm(config);
  perform(config);
};
for (const b of all("[data-layer]")) b.onclick = () => setLayer(b.dataset.layer);
$("time").oninput = () => {pause(); show(Number($("time").value));};
$("prev").onclick = () => {pause(); show(pos - 1);};
$("next").onclick = () => {pause(); show(pos + 1);};
$("play").onclick = () => {
  if (playing) return pause();
  if (pos === run.tacts) show(1);
  $("play").firstElementChild.dataset.icon = "player-pause";
  $("play").setAttribute("aria-label", "Пауза");
  icons($("play"));
  playing = setInterval(() => {
    show(pos + 1);
    $("scrollplot").scrollTop = $("scrollplot").scrollHeight;
    if (pos >= run.tacts) pause();
  }, 490);
};
$("grid").onpointermove = event => inspectCell(event, false);
$("grid").onclick = event => inspectCell(event, true);
$("grid").onpointerleave = readout;
$("bits").onclick = event => {
  const btn = event.target.closest("button");
  if (btn) {selected = Number(btn.dataset.n); memory(run.frames[pos-1]);}
};
$("jump").onclick = () => {
  pause();
  const jumpToChange = pos === run.tacts;
  setLayer(jumpToChange ? "errors" : "row", false);
  show(jumpToChange ? run.config.change + 1 : run.tacts);
  $("scrollplot").scrollTop = $("scrollplot").scrollHeight;
  $("layers").scrollIntoView({block: "nearest"});
};
$("reveal").onclick = () => {
  const panel = $("probe");
  panel.hidden = !panel.hidden;
  panel.replaceChildren();
  if (!panel.hidden) {
    for (const [n] of run.forks) {
      const line = document.createElement("button");
      const guess = run.law[31 - n], truth = run.truth[31 - n];
      line.textContent = hood(n) + " · рой " + guess + " · факт " + truth;
      line.className = guess === truth ? "mint-text" : "miss";
      line.onclick = () => {selected = n; memory(run.frames.at(-1));};
      panel.append(line);
    }
  }
  $("reveal").textContent = panel.hidden ? "Сверить догадки" : "Скрыть сверку";
};
$("verify").onclick = async () => {
  const original = run;
  $("verified").textContent = "Идёт проверка…";
  try {
    const result = await request("/api/verify", original);
    if (original === run) $("verified").textContent = result.match ? "Все поля совпали" : "Есть расхождение";
  } catch (e) { $("verified").textContent = e.message; }
};
function download(blob, extension) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "veer-" + run.config.mode + "-" + run.digest.slice(0, 10) + "." + extension;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
$("save").onclick = () => download(new Blob([JSON.stringify(run, null, 2)], {type:"application/json"}), "json");
$("picture").onclick = async () => {
  pause();
  const target = $("data");
  $("picture").disabled = true;
  try {
    await document.fonts.ready;
    target.classList.add("exporting");
    draw();
    const blob = await htmlToImage.toBlob(target, {pixelRatio: 1, backgroundColor: "#0b0f15"});
    if (!blob) throw new Error("Не удалось сформировать снимок");
    download(blob, "png");
  } catch (e) {
    notice("Ошибка снимка. " + e.message, true);
  } finally {
    target.classList.remove("exporting");
    $("picture").disabled = false;
    draw();
  }
};
$("open").onclick = () => $("file").click();
$("file").onchange = async () => {
  const file = $("file").files[0];
  if (!file) return;
  try {
    if (file.size > 1048576) throw new Error("Размер файла превышает 1 МБ");
    const report = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
    if (!report || !report.config) throw new Error("Нужен JSON, экспортированный из ВЕЕРа");
    location.hash = "lab";
    await perform(report.config, report);
  } catch (e) {notice(e.message, true);}
  finally {$("file").value = "";}
};
window.addEventListener("hashchange", section);
new ResizeObserver(draw).observe($("scrollplot"));
icons();
setForm(demos.parity);
section();
perform(demos.parity);
