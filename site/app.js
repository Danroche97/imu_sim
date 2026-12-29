/* IMU Noise Lab — app shell over site/data/<dataset>.json (built by tools/build_site.py). Charts: uPlot. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const AXES = ["X", "Y", "Z"];
const TITLES = { home: "IMU Noise Lab", health: "Health", signals: "Signals", noise: "Noise", learn: "Learn" };
const LEGACY = { overview: ["home"], allan: ["noise", "allan"], spectrum: ["noise", "psd"], results: ["noise", "score"] };

let D = null;           // the selected dataset's results
const DS = { index: [], data: {}, cur: null };
let live = [];          // mounted charts
let lastTab = null;
const S = { tab: "home", health: "checks", noise: "allan", noiseSensor: "gyro", sigSensor: "gyro", sigAxis: 0, sigView: "full" };

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");

async function loadDS(id) {
  if (!DS.data[id]) {
    const e = DS.index.find((d) => d.id === id);
    DS.data[id] = await (await fetch(`data/${e.file}`)).json();
  }
  return DS.data[id];
}
async function pickDS(id) {
  D = await loadDS(id);
  DS.cur = id;
  try { localStorage.setItem("dataset", id); } catch (e) { /* private mode */ }
  document.querySelectorAll("#dsw button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.v === id));
  const L = isVibe() ? VTITLES : isThermal() ? TTITLES : isRamp() ? RTITLES : { home: "Home", health: "Health", signals: "Signals", noise: "Noise", learn: "Learn" };
  document.querySelectorAll(".tabbar a").forEach((a) => { $("span", a).textContent = L[a.dataset.tab]; });
  document.title = isVibe() ? "IMU Lab: random vibration" : isThermal() ? "IMU Lab: thermal step test" : isRamp() ? "IMU Lab: thermal ramp test" : "IMU Noise Lab";
}
const isVibe = () => D && D.meta.kind === "vibe";
const VTITLES = { home: "Home", health: "Health", signals: "Input", noise: "IMU", learn: "Learn" };
fetch("data/index.json")
  .then((r) => r.json())
  .then(async (idx) => {
    DS.index = idx.datasets;
    let saved = null;
    try { saved = localStorage.getItem("dataset"); } catch (e) { /* private mode */ }
    const first = DS.index.some((d) => d.id === saved) ? saved : idx.default;
    const sw = $("#dsw");
    sw.innerHTML = DS.index.map((d) => `<button data-v="${d.id}" aria-pressed="false" title="${esc(d.title)}">${esc(d.label)}</button>`).join("");
    sw.hidden = DS.index.length < 2;
    sw.addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (b && b.dataset.v !== DS.cur) { await pickDS(b.dataset.v); render(true); }
    });
    await pickDS(first);
    route();
  })
  .catch(() => { $("#app").innerHTML = '<div class="loading">Could not load the results. Check your connection and reopen the app.</div>'; });

window.addEventListener("hashchange", route);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => D && render(true));

// ================================================================== helpers
const color = (i) => css(["--s1", "--s2", "--s3"][i]);
function rgba(hex, a) {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}
function fmt(v, d = 4) {
  if (v == null || !isFinite(v)) return "–";
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(2);
  return Number(v.toPrecision(d)).toString();
}
function tickLabel(x, log, d) {          // log axes tick 1..9 × 10^n: label decades only
  if (x == null) return "";
  if (!log) return fmt(x, d);
  const e = Math.log10(x), k = Math.round(e);
  if (Math.abs(e - k) > 1e-6) return "";
  return k >= 5 || k <= -4 ? `1e${k}` : fmt(x, d);
}
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function interp(xs, ys, x) {
  const out = new Array(x.length);
  let j = 0;
  for (let i = 0; i < x.length; i++) {
    while (j < xs.length - 2 && xs[j + 1] < x[i]) j++;
    const x0 = xs[j], x1 = xs[j + 1];
    const t = x1 === x0 ? 0 : Math.min(1, Math.max(0, (x[i] - x0) / (x1 - x0)));
    out[i] = ys[j] == null || ys[j + 1] == null ? null : ys[j] + t * (ys[j + 1] - ys[j]);
  }
  return out;
}
const mean = (a) => { let s = 0, n = 0; for (const v of a) if (v != null) { s += v; n++; } return s / n; };
function h(html) { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; }
function add(parent, html) { const el = h(html); parent.appendChild(el); return el; }
const about = (html) => `<details class="about"><summary>About this chart</summary><div>${html}</div></details>`;
const chev = '<span class="chev">›</span>';

/** Segmented control. opts: [[value, label], ...] */
function seg(parent, opts, cur, pick, cls = "") {
  const el = add(parent, `<div class="seg ${cls}" role="tablist">${opts.map(([v, l]) =>
    `<button role="tab" data-v="${v}" aria-pressed="${String(v) === String(cur)}">${l}</button>`).join("")}</div>`);
  el.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (b) pick(b.dataset.v);
  });
  return el;
}

// ================================================================== chart
/**
 * cfg: {x, series:[{label, data, color, width, dash, band:"hi"|"lo", key, show, toggle, quiet}],
 *       xlabel, xname, logx, logy, yrange, shadeX, height, mini, toggles:[{name,color,style}]}
 */
function plot(host, cfg) {
  const mini = !!cfg.mini;
  const sers = cfg.series;
  let readout, area, chipsEl, zt;
  if (mini) {
    host.classList.add("plot-mini");
    area = host;
  } else {
    host.classList.add("plot");
    host.innerHTML = `<div class="readout"></div><div class="area"></div>
      <div class="pfoot"><div class="lchips"></div><div class="ztools">
        <button data-z="reset" class="zreset" hidden>Reset</button>
        <button data-z="out" aria-label="Zoom out">−</button><button data-z="in" aria-label="Zoom in">+</button></div></div>`;
    readout = $(".readout", host); area = $(".area", host); chipsEl = $(".lchips", host); zt = $(".ztools", host);
  }

  // logical entries: a band (hi+lo) is one entry
  const entries = [];
  sers.forEach((s, i) => {
    if (s.band === "lo") return;
    const e = { label: s.label, idx: [i + 1], color: s.color, quiet: s.quiet };
    if (s.band === "hi") {
      const lo = sers.findIndex((t) => t.band === "lo" && t.key === s.key);
      e.idx.push(lo + 1);
      e.label = s.key;
      sers[lo].toggle = s.toggle ?? s.key;
    }
    s.toggle = s.toggle ?? e.label;
    entries.push(e);
  });

  const bands = [];
  sers.forEach((s, i) => {
    if (s.band === "hi") {
      const lo = sers.findIndex((t) => t.band === "lo" && t.key === s.key);
      bands.push({ series: [i + 1, lo + 1], fill: rgba(s.color, s.alpha ?? 0.3) });
    }
  });

  const text2 = css("--text2"), grid = css("--grid"), axis = css("--axis");
  const narrow = (area.clientWidth || 360) < 520;
  const height = () => cfg.height ?? (mini ? 120 : Math.round(Math.min(430, Math.max(230, innerHeight * 0.4))));
  const ax = {
    stroke: text2, grid: { stroke: grid, width: 1 }, ticks: { stroke: axis, width: 1, size: mini ? 0 : 3 },
    font: `${mini ? 10 : 11}px -apple-system, system-ui, sans-serif`, labelFont: "11px -apple-system, system-ui, sans-serif",
  };
  let init = null;
  const opts = {
    width: area.clientWidth || 320,
    height: height(),
    padding: mini ? [4, 16, 0, 0] : [8, 18, 0, 0],
    scales: {
      x: { time: false, distr: cfg.logx ? 3 : 1, log: 10 },
      y: { distr: cfg.logy ? 3 : 1, log: 10, ...(cfg.yrange ? { range: cfg.yrange } : {}) },
    },
    axes: [
      { ...ax, label: mini ? undefined : cfg.xlabel, labelSize: mini ? 0 : 16, labelGap: 0, size: mini ? 18 : 30,
        values: (u, v) => v.map((x) => tickLabel(x, cfg.logx, 3)) },
      { ...ax, size: mini ? 34 : narrow ? 44 : 54, values: (u, v) => v.map((x) => tickLabel(x, cfg.logy, 4)) },
    ],
    series: [{}, ...sers.map((s) => ({
      label: s.label, stroke: s.band ? "transparent" : s.color, width: s.band ? 0 : (s.width ?? 1.6),
      dash: s.dash, show: s.show !== false, spanGaps: !!s.spanGaps,
      ...(s.points ? { points: { show: true, size: s.size ?? 8, fill: s.color, stroke: s.color }, paths: () => null } : { points: { show: false } }),
    }))],
    bands,
    legend: { show: false },
    cursor: mini ? { show: false } : { y: false, drag: { x: true, y: false }, points: { size: 6 } },
    hooks: {
      drawClear: [(u) => {
        if (!cfg.shadeX) return;
        const x0 = u.valToPos(cfg.shadeX[0], "x", true), x1 = u.valToPos(cfg.shadeX[1], "x", true);
        u.ctx.save();
        u.ctx.fillStyle = rgba(css("--warn"), 0.1);
        u.ctx.fillRect(x0, u.bbox.top, x1 - x0, u.bbox.height);
        u.ctx.restore();
      }],
      setCursor: [(u) => { if (!mini && init) showReadout(u); }],
      ready: [(u) => { init = { min: u.scales.x.min, max: u.scales.x.max }; if (zt) $(".zreset", zt).hidden = true; }],
      setScale: [(u, key) => { if (!mini && key === "x" && init) $(".zreset", zt).hidden = !zoomed(u); }],
    },
  };
  const u = new uPlot(opts, [cfg.x, ...sers.map((s) => s.data)], area);
  if (!init) init = { min: u.scales.x.min, max: u.scales.x.max };
  const ro = new ResizeObserver(() => { if (area.clientWidth) u.setSize({ width: area.clientWidth, height: height() }); });
  ro.observe(area);
  live.push({ u, ro });
  if (mini) return u;

  function showReadout(u) {
    const i = u.cursor.idx;
    if (i == null || u.cursor.left < 0) {
      readout.innerHTML = `<span class="rhint">${matchMedia("(hover: hover)").matches
        ? "Hover to read values · drag across the chart to zoom" : "Touch and slide along the chart to read values"}</span>`;
      return;
    }
    const parts = [`<span class="rx">${esc(cfg.xname || cfg.xlabel)} ${fmt(u.data[0][i])}</span>`];
    for (const e of entries) {
      if (e.quiet || !u.series[e.idx[0]].show) continue;
      const v = e.idx.map((k) => u.data[k][i]);
      const txt = v.length === 2 ? `${fmt(v[1], 3)} … ${fmt(v[0], 3)}` : fmt(v[0], 4);
      parts.push(`<span class="ri"><i style="background:${e.color}"></i>${esc(e.label)} <b>${txt}</b></span>`);
    }
    readout.innerHTML = parts.join("");
  }
  showReadout(u);

  // touch: scrub horizontally to move the cursor; vertical drags still scroll the page
  const over = u.over;
  const scrub = (ev) => {
    const t = ev.touches[0], r = over.getBoundingClientRect();
    u.setCursor({ left: Math.max(0, Math.min(r.width, t.clientX - r.left)), top: t.clientY - r.top });
  };
  over.addEventListener("touchstart", scrub, { passive: true });
  over.addEventListener("touchmove", scrub, { passive: true });

  // legend chips toggle series
  const toggles = cfg.toggles ?? entries.filter((e) => sers[e.idx[0] - 1].toggle === e.label).map((e) => {
    const s = sers[e.idx[0] - 1];
    return { name: e.label, color: e.color, style: s.band || s.points ? "box" : s.dash ? (s.dash[0] <= 2 ? "dot" : "dash") : "line" };
  });
  toggles.forEach((t) => {
    const idxs = sers.map((s, i) => (s.toggle === t.name ? i + 1 : -1)).filter((i) => i > 0);
    const on = idxs.some((i) => u.series[i].show);
    const mark = t.style === "box" ? `<span class="bx" style="background:${rgba(t.color, 0.45)}"></span>`
      : `<span class="ln ${t.style === "dash" ? "dash" : t.style === "dot" ? "dot" : ""}" style="border-color:${t.color}"></span>`;
    const b = add(chipsEl, `<button class="lchip" aria-pressed="${on}">${mark}${esc(t.name)}</button>`);
    b.addEventListener("click", () => {
      const show = b.getAttribute("aria-pressed") !== "true";
      idxs.forEach((i) => u.setSeries(i, { show }));
      b.setAttribute("aria-pressed", show);
      showReadout(u);
    });
  });

  // zoom buttons (centred on the last touched point)
  const T = cfg.logx ? Math.log10 : (v) => v, iT = cfg.logx ? (v) => 10 ** v : (v) => v;
  function zoomed(u) {
    const tol = (T(init.max) - T(init.min)) * 1e-6;
    return Math.abs(T(u.scales.x.min) - T(init.min)) > tol || Math.abs(T(u.scales.x.max) - T(init.max)) > tol;
  }
  zt.addEventListener("click", (e) => {
    const z = e.target.closest("button")?.dataset.z;
    if (!z) return;
    if (z === "reset") return u.setScale("x", { ...init });
    const A = T(u.scales.x.min), B = T(u.scales.x.max), FA = T(init.min), FB = T(init.max);
    const i = u.cursor.idx;
    const c = i != null && u.cursor.left >= 0 ? T(u.data[0][i]) : (A + B) / 2;
    const half = ((B - A) / 2) * (z === "in" ? 0.5 : 2);
    let lo = c - half, hi = c + half;
    if (hi - lo >= FB - FA) { lo = FA; hi = FB; }
    else { if (lo < FA) { hi += FA - lo; lo = FA; } if (hi > FB) { lo -= hi - FB; hi = FB; } }
    u.setScale("x", { min: iT(lo), max: iT(hi) });
  });
  return u;
}

function chartCard(parent, title, sub, cfg, aboutHtml) {
  const c = add(parent, `<section class="card"><h2>${title}</h2>${sub ? `<div class="sub">${sub}</div>` : ""}<div></div>${aboutHtml ? about(aboutHtml) : ""}</section>`);
  plot(c.children[sub ? 2 : 1], cfg);
  return c;
}

// ================================================================== router
function route() {
  if (!D) return;
  let [tab, sub] = (location.hash || "#home").slice(1).split("/");
  if (LEGACY[tab]) [tab, sub] = LEGACY[tab];
  if (!TITLES[tab]) tab = "home";
  if (isRamp()) {
    if (sub && tab === "health") S.rHealth = sub;
    if (sub && tab === "signals") S.rCal = sub;
  } else if (isThermal()) {
    if (sub && tab === "health") S.tHealth = sub;
    if (sub && tab === "signals") S.tCal = sub;
    if (sub && tab === "noise") S.tChk = sub;
  } else if (isVibe()) {
    if (sub && tab === "health") S.vHealth = sub;
    if (sub && tab === "signals") S.vIn = sub;
    if (sub && tab === "noise") S.vImu = sub;
  } else {
    if (sub && tab === "health") S.health = sub;
    if (sub && tab === "noise") S.noise = sub;
  }
  S.tab = tab;
  render();
}

function render(keep = false) {
  const tab = S.tab, main = $("#app");
  const changed = tab !== lastTab;
  const y = scrollY;
  live.forEach(({ u, ro }) => { ro.disconnect(); u.destroy(); });
  live = [];
  $("#title").textContent = (isVibe() ? VTITLES : isThermal() ? TTITLES : isRamp() ? RTITLES : TITLES)[tab];
  document.querySelectorAll(".tabbar a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab));
  main.innerHTML = "";
  if (changed) { main.style.animation = "none"; void main.offsetWidth; main.style.animation = ""; }
  (isVibe() && VVIEWS[tab] ? VVIEWS : isThermal() && TVIEWS[tab] ? TVIEWS : isRamp() && RVIEWS[tab] ? RVIEWS : VIEWS)[tab](main);
  if (changed && !keep) scrollTo(0, 0); else scrollTo(0, y);
  lastTab = tab;
}
/** re-render the same tab after a segmented-control change, keeping scroll position */
const rerender = () => render(true);

// ================================================================== views
const VIEWS = {
  // ---------------------------------------------------------------- home
  home(main) {
    const m = D.meta, H = D.health, R = D.results;
    const nPass = H.checks.filter((c) => c.status === "PASS").length;
    const scored = R.filter((r) => r.err_pct != null && r.term !== "bias");
    const good = scored.filter((r) => Math.abs(r.err_pct) < 10).length;
    const est = (s, t) => R.filter((r) => r.sensor === s && r.term === t);

    const hrs = m.duration_s / 3600, long = hrs >= 48;
    const hero = add(main, `<div class="hero">
      <a class="status" href="#health/checks"><div class="big">${nPass}/${H.checks.length}</div>
        <div class="txt">Health checks passed<span>Counters, timing, temperatures, |f| = g …</span></div>${chev}</a>
      <div class="hero-sub">${hrs}-hour static noise test of a simulated MEMS IMU: two in-plane gyros and one out-of-plane gyro,
      plus 3 accelerometers, sampled at ${m.fs} Hz. Tap any card to explore, or switch the run length at the top.</div></div>`);
    if (nPass < H.checks.length) hero.querySelector(".status").style.cssText = "background:transparent;border:1px solid var(--warn);color:var(--warn)";

    const grid = add(main, '<div class="tgrid"></div>');
    const tcard = (href, title, sub, foot = "") => add(grid, `<a class="tcard" href="${href}">
      <div class="tc-head"><b>${title}</b>${chev}</div><div class="tc-sub">${sub}</div><div class="mini"></div>${foot}</a>`);
    const kv = (k, v, u) => `<div class="kv"><span class="k">${k}</span><span class="v">${v}<small>${u}</small></span></div>`;

    // Allan
    const ad = D.adev.channels.filter((c) => c.sensor === "gyro");
    let c = tcard("#noise/allan", "Allan deviation", "Gyro noise vs. averaging time",
      `<div class="tc-foot">${est("gyro", "N").map((r, i) => kv(`ARW ${AXES[i]}`, fmt(r.estimate, 3), "°/√h")).join("")}</div>`);
    plot($(".mini", c), { mini: true, x: ad[0].tau, logx: true, logy: true,
      series: ad.map((s, i) => ({ label: s.label, data: s.adev, color: color(i), width: 1.6 })) });

    // Signal
    const sg = D.raw.channels[0];
    c = tcard("#signals", "Raw signals", `${sg.sensor} ${esc(sg.label)} · ${D.raw.tma_s} s triangular moving average`,
      `<div class="tc-foot">${kv("raw σ", fmt(sg.raw_std, 3), sg.unit)}${kv("averaged σ", fmt(sg.tma_std, 3), sg.unit)}</div>`);
    plot($(".mini", c), { mini: true, x: sg.t, series: [{ label: "TMA", data: sg.tma, color: color(0), width: 1.2 }] });

    // Spectrum
    const ps = D.psd.channels.filter((c) => c.sensor === "gyro");
    c = tcard("#noise/psd", "Noise spectrum", "Gyro amplitude spectral density",
      `<div class="tc-foot">${est("gyro", "B").map((r, i) => kv(`Bias inst. ${AXES[i]}`, fmt(r.estimate, 3), "°/h")).join("")}</div>`);
    plot($(".mini", c), { mini: true, x: ps[0].f, logx: true, logy: true,
      series: ps.map((s, i) => ({ label: s.label, data: s.asd, color: color(i), width: 1.2 })) });

    // Temperatures
    const tp = H.temps;
    const gk = Object.keys(tp).filter((k) => k.startsWith("gyro"));
    c = tcard("#health/thermal", "Temperatures", "Gyro die temperatures through warm-up",
      `<div class="tc-foot">${kv("Stable after", (H.t_stable_s / 60).toFixed(0), "min")}${kv("Chamber", "25.0", "°C")}</div>`);
    plot($(".mini", c), { mini: true, x: tp.t, series: gk.map((k, i) => ({ label: k, data: tp[k], color: color(i), width: 1.4 })) });

    // Scorecard
    add(grid, `<a class="tcard" href="#noise/score"><div class="tc-head"><b>Scorecard</b>${chev}</div>
      <div class="tc-sub">Estimated noise terms vs. the simulation's answer key</div>
      <div class="bignum">${good}<small> / ${scored.length} within 10 %</small></div>
      <div class="tc-sub">${long ? `With ${hrs} h of data, rate random walk is estimable too. Compare with the 6 h run in the scorecard.`
        : `White noise and bias instability are recovered well. Rate random walk needs a longer run: switch to 72 h at the top.`}</div></a>`);

    // Learn
    add(grid, `<a class="tcard" href="#learn"><div class="tc-head"><b>How it works</b>${chev}</div>
      <div class="tc-sub">The noise-test guide and the MEMS gyro primer</div>
      <img class="thumb" src="learn/figures/gyro_axes.png" alt="In-plane and out-of-plane gyro axes"></a>`);
  },

  // ---------------------------------------------------------------- health
  health(main) {
    const H = D.health;
    seg(main, [["checks", "Checks"], ["thermal", "Thermal"], ["power", "Power"], ["physics", "Physics"], ["timing", "Timing"], ["table", "Table"]],
      S.health, (v) => { S.health = v; history.replaceState(null, "", `#health/${v}`); rerender(); });
    (HEALTH[S.health] || HEALTH.checks)(main, H);
  },

  // ---------------------------------------------------------------- signals
  signals(main) {
    const R = D.raw;
    const row = add(main, '<div class="seg-row"></div>');
    seg(row, [["gyro", "Gyro"], ["accel", "Accel"]], S.sigSensor, (v) => { S.sigSensor = v; rerender(); });
    seg(row, AXES.map((a, i) => [i, a]), S.sigAxis, (v) => { S.sigAxis = +v; rerender(); });
    seg(main, [["full", `Full ${D.meta.duration_s / 3600} h`], ["wander", "Slow wander"], ["close", "2 s close-up"]], S.sigView, (v) => { S.sigView = v; rerender(); }, "sm");

    const c = R.channels.find((x) => x.id === `${S.sigSensor}_${AXES[S.sigAxis]}`);
    const col = color(S.sigAxis), text = css("--text");
    const mu = mean(c.tma);
    add(main, `<div class="stats">
      <div class="stat"><div class="k">Mean</div><div class="v">${fmt(mu, 3)}<small>${c.unit}</small></div></div>
      <div class="stat"><div class="k">Raw σ</div><div class="v">${fmt(c.raw_std, 3)}<small>${c.unit}</small></div></div>
      <div class="stat"><div class="k">${R.tma_s} s TMA σ</div><div class="v">${fmt(c.tma_std, 3)}<small>${c.unit}</small></div></div></div>`);
    const yr = [mu - 6 * c.raw_std, mu + 6 * c.raw_std];
    const name = `${c.sensor} ${c.label}`;
    const tmaAbout = `<p>The <b>triangular moving average</b> (TMA) is a ${R.tma_s / 2} s boxcar average applied twice. Its frequency
      response is sinc², so its first sidelobe is −26.5 dB instead of −13.3 dB for a plain boxcar, and the average doesn't ring on noise.
      It leaves √(4/(3·T·f<sub>s</sub>)) of the white noise, about 15 % more than a boxcar of the same span.</p>`;
    if (S.sigView === "full") {
      chartCard(main, `${esc(name)}: whole record`, `${c.unit} · min–max envelope of all ${fmt(D.meta.duration_s * D.meta.fs / 1e6, 3)} M samples, with the ${R.tma_s} s TMA`, {
        x: c.t, xlabel: "hours since power-on", xname: "t (h)", yrange: yr,
        series: [{ label: "raw max", data: c.hi, color: col, band: "hi", key: "raw range", alpha: 0.3 },
          { label: "raw min", data: c.lo, color: col, band: "lo", key: "raw range" },
          { label: `${R.tma_s} s TMA`, data: c.tma, color: text, width: 1.6 }],
      }, `<p>Nothing is subtracted: the output is Earth rate (or gravity) + bias + noise. The shaded band is the min and max of the
        raw samples in each display bin. Its width is set by the white noise: raw σ = N·√f<sub>s</sub>.</p>${tmaAbout}`);
    } else if (S.sigView === "wander") {
      chartCard(main, `${esc(name)}: averaged only`, `${c.unit} · ${R.tma_s} s triangular moving average, zoomed`, {
        x: c.t, xlabel: "hours since power-on", xname: "t (h)",
        series: [{ label: `${R.tma_s} s TMA`, data: c.tma, color: col, width: 1.6 }],
      }, `<p>Averaging removes most of the white noise and shows what hides underneath: a slow wander of the bias. That's flicker
        noise (bias instability) plus rate random walk, the same terms the Allan deviation measures on its flat floor and rising tail.</p>${tmaAbout}`);
    } else {
      chartCard(main, `${esc(name)}: 2 s close-up`, `${c.unit} · raw samples at t = ${c.zoom_at_h.toFixed(1)} h (every 2nd sample)`, {
        x: c.zt, xlabel: "seconds", xname: "t (s)", yrange: yr,
        series: [{ label: "raw", data: c.zraw, color: col, width: 0.9 }, { label: "TMA", data: c.ztma, color: text, width: 2 }],
      }, `<p>At this scale the output is almost pure white noise: each 1 ms sample is independent. The rotation signal (Earth rate,
        about 15 °/h total) is about 100× smaller than the per-sample noise. That's why noise has to be characterized statistically
        rather than read off the trace.</p>`);
    }
  },

  // ---------------------------------------------------------------- noise
  noise(main) {
    seg(main, [["allan", "Allan"], ["psd", "Spectrum"], ["score", "Scorecard"]], S.noise,
      (v) => { S.noise = v; history.replaceState(null, "", `#noise/${v}`); rerender(); });
    if (S.noise === "score") return scorecard(main);
    seg(main, [["gyro", "Gyroscopes"], ["accel", "Accelerometers"]], S.noiseSensor, (v) => { S.noiseSensor = v; rerender(); }, "sm");
    const sensor = S.noiseSensor;
    const mutedRef = css("--text2");
    if (S.noise === "psd") {
      const ch = D.psd.channels.filter((c) => c.sensor === sensor);
      chartCard(main, "Amplitude spectral density", `${ch[0].unit} vs. frequency (Hz) · one-sided · dashed = true model`, {
        x: ch[0].f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, logy: true,
        series: ch.flatMap((s, i) => [{ label: AXES[i], data: s.asd, color: color(i), width: 1.8 },
          ...(s.model ? [{ label: `${AXES[i]} truth`, data: s.model, color: color(i), dash: [6, 4], width: 1, toggle: "Truth", quiet: true }] : [])]),
        toggles: [...ch.map((s, i) => ({ name: AXES[i], color: color(i), style: "line" })), { name: "Truth", color: mutedRef, style: "dash" }],
      }, `<p>Welch's method (Hann windows of about 1000 s, 50 % overlap), averaged into log-spaced bins. Shapes to look for:</p>
        <p><b>flat</b>: white noise, at √2·N because the spectrum is one-sided.<br><b>rising as 1/√f</b>: flicker (bias instability).<br>
        <b>rising as 1/f</b>: random walk.<br><b>a narrow spike</b>: a tone, such as a beat between two gyro chips' drive frequencies. There are none here.</p>`);
    } else {
      const ch = D.adev.channels.filter((c) => c.sensor === sensor);
      chartCard(main, "Allan deviation", `${ch[0].unit} vs. averaging time τ (s) · dashed = true model`, {
        x: ch[0].tau, xlabel: "averaging time τ (s)", xname: "τ (s)", logx: true, logy: true,
        series: ch.flatMap((s, i) => [
          { label: AXES[i], data: s.adev, color: color(i), width: 2 },
          ...(s.model ? [{ label: `${AXES[i]} truth`, data: s.model, color: color(i), dash: [6, 4], width: 1, toggle: "Truth", quiet: true }] : []),
          { label: `${AXES[i]} fit`, data: s.fit, color: color(i), dash: [2, 3], width: 1.3, show: false, toggle: "Fit", quiet: true }]),
        toggles: [...ch.map((s, i) => ({ name: AXES[i], color: color(i), style: "line" })),
          { name: "Truth", color: mutedRef, style: "dash" }, { name: "Fit", color: mutedRef, style: "dot" }],
      }, `<p>Average the signal in windows of length τ and see how much consecutive averages differ. Each noise type is a straight line on log-log axes:</p>
        <p><b>slope −½</b>: white noise. Read N (ARW/VRW) where the line crosses τ = 1 s.<br>
        <b>flat floor</b>: bias instability (flicker). The floor sits at 0.664 × B.<br>
        <b>slope +½</b>: rate random walk. Read K at τ = 3 s on that line.</p>
        <p>The right-hand end wiggles because only a few independent windows fit in ${D.meta.duration_s / 3600} h. The fit (dotted) is a weighted least-squares fit of all three terms.</p>`);
    }
    params(main, sensor);
  },

  // ---------------------------------------------------------------- learn
  learn(main) {
    const book = '<svg viewBox="0 0 24 24"><path d="M5 19V5.5A2.5 2.5 0 0 1 7.5 3H19v14H7.5A2.5 2.5 0 0 0 5 19.5 2.5 2.5 0 0 0 7.5 22H19v-5"/></svg>';
    const gyro = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 4v16M4 12h16"/></svg>';
    const therm = '<svg viewBox="0 0 24 24"><path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/></svg>';
    const wave = '<svg viewBox="0 0 24 24"><path d="M2 12h3l2-6 3 12 3-9 2 6 2-3h5"/></svg>';
    add(main, `<div class="list">
      <a class="row" href="learn/noise_test_guide.html"><span class="ic blue">${book}</span><span class="body"><div class="t">The static noise test</div>
        <div class="d">Procedure, units (°/√h, the √2 trap), Allan variance math, every noise term and its other names, IEEE references</div></span>${chev}</a>
      <a class="row" href="learn/random_vibe_guide.html"><span class="ic green">${wave}</span><span class="body"><div class="t">The random vibration test</div>
        <div class="d">Profiles and grms math (dB/octave), Gaussian statistics, tolerances and DOF, fixture transmissibility and Miles' equation, VRE and g² sensitivity, aliasing, standards</div></span>${chev}</a>
      <a class="row" href="learn/thermal_test_guide.html"><span class="ic warn">${therm}</span><span class="body"><div class="t">The thermal tests: steps and ramp</div>
        <div class="d">Thermal error model, choosing range and steps, soak criteria, plateau regression, polynomial fits, hysteresis, dT/dt, compensation, the check run and its noise floor; the static ramp alternative and how the two compare</div></span>${chev}</a>
      <a class="row" href="learn/mems_gyro_primer.html"><span class="ic orange">${gyro}</span><span class="body"><div class="t">MEMS gyroscope primer</div>
        <div class="d">Input, drive and output axes; the proof mass; comb drives; Coriolis equations; error sources; IPG vs. OPG</div></span>${chev}</a>
    </div>`);
    add(main, '<div class="section-label">The gyro triad</div>');
    const el = D.meta.gyro.elements || [];
    add(main, `<div class="list">${el.map((e, i) => `<div class="row"><span class="ic ${["blue", "orange", "green"][i]}">${e.axis}</span>
      <span class="body"><div class="t">${e.axis} axis: ${e.type} (chip ${esc(e.chip || "")})</div><div class="d">${esc(e.note || "")}</div></span></div>`).join("")}</div>`);
    add(main, '<div class="section-label">Figures</div>');
    if (isThermal()) {
      add(main, `<div class="card"><img class="figure" src="learn/figures/thermal_profile.png" alt="Thermal calibration profile and hysteresis loop"></div>`);
      add(main, `<div class="card"><img class="figure" src="learn/figures/thermal_report_check.png" alt="Check run: uncompensated vs compensated"></div>`);
    }
    if (isRamp()) {
      add(main, `<div class="card"><img class="figure" src="learn/figures/thermal_ramp_profile.png" alt="Ramp test profile vs step test profile"></div>`);
      add(main, `<div class="card"><img class="figure" src="learn/figures/thermal_report_ramp_compare.png" alt="Check run compensated with ramp vs step coefficients"></div>`);
    }
    if (isVibe()) {
      add(main, `<div class="card"><img class="figure" src="learn/figures/vibe_profiles.png" alt="NAVMAT and GEVS random vibration profiles"></div>`);
      add(main, `<div class="grid2"><div class="card"><img class="figure" src="learn/figures/sdof_transmissibility.png" alt="SDOF transmissibility for several Q"></div>
        <div class="card"><img class="figure" src="learn/figures/vibe_aliasing.png" alt="Vibration aliasing through the IMU output filter"></div></div>`);
    }
    add(main, `<div class="card"><img class="figure" src="learn/figures/gyro_axes.png" alt="Axes of the in-plane and out-of-plane gyros"></div>`);
    add(main, `<div class="grid2"><div class="card"><img class="figure" src="learn/figures/combs.png" alt="Comb drive and differential sense comb"></div>
      <div class="card"><img class="figure" src="learn/figures/sense_response.png" alt="Sense-mode response: mode-split vs mode-matched"></div></div>`);
    const m = D.meta;
    add(main, '<div class="section-label">About this app</div>');
    add(main, `<div class="card small muted">
      <p style="margin-top:0">This is a demonstration built from <b>simulated</b> data. No real sensor was measured. The simulation injects known
      noise (the answer key), so every estimate can be scored.</p>
      <p>Scenario <b>${esc(m.scenario)}</b>: ${esc(m.description)}</p>
      <p>${m.kind === "thermal_ramp" ? `Chamber ${m.legs.filter((l) => l.direction !== "hold").map((l) => `→ ${l.to_c} °C`).join(" ")} at 1 °C/min with dwells, while the 2-axis table (outer axis horizontal) cycles the ${m.measure.positions.length} tumble positions (${m.measure.static_s} s each). No rotation.
      Streams: IMU 1000 Hz, housekeeping (die temperatures) 10 Hz, table truth with chamber air temperature 100 Hz.` : m.kind === "thermal" ? `Chamber ramps ${m.chamber.ramp_c_per_min} °C/min, ${m.chamber.soak_s / 60} min soak per plateau, then a ${m.measure.positions.length}-position tumble (each case axis up and down) and a maytag (±${m.measure.rates_dps.join("/")} °/s about each gyro axis) on the 2-axis table (outer axis horizontal) inside the chamber.
      Streams: IMU 1000 Hz, housekeeping (die temperatures) 10 Hz, table truth with chamber air temperature 100 Hz.` : m.kind === "vibe" ? `Profile ${esc(m.profile.name)}, ${m.profile.grms.toFixed(2)} grms, one ${m.run_s} s run per axis on an electrodynamic shaker.
      Streams: IMU ${m.rates_hz.imu} Hz, vibration DAQ (control + monitor accelerometers) ${m.rates_hz.vib_daq || 8000} Hz, housekeeping 10 Hz.`
      : `Site latitude ${m.site.latitude_deg}°, g = ${m.site.gravity_m_s2.toFixed(5)} m/s². ${esc(m.table.type)} rate table, zero heading ${m.table.zero_heading_deg}°.
      Streams: IMU 1000 Hz, housekeeping 10 Hz, table truth 100 Hz.`}</p>
      <p>Install: in Safari tap Share → Add to Home Screen. In Chrome, tap ⋮ → Install app.</p>
      <p style="margin-bottom:0">Source and method: <a href="https://github.com/Danroche97/imu_sim">github.com/Danroche97/imu_sim</a> · built ${esc(m.built_utc)}</p></div>`);
  },
};

// ---------------------------------------------------------------- health sub-views
const GROUPS = [
  ["Data integrity", /record|sequence|interval|status|overlap|stuck/i],
  ["Thermal", /therm|temperature/i],
  ["Power", /supply/i],
  ["Rate table", /table/i],
  ["Physics", /accel|gyro/i],
];
const HEALTH = {
  checks(main, H) {
    const groups = GROUPS.map(([n]) => ({ n, items: [] }));
    H.checks.forEach((c) => {
      const gi = GROUPS.findIndex(([, re]) => re.test(c.check));
      groups[gi < 0 ? 0 : gi].items.push(c);
    });
    for (const g of groups) {
      if (!g.items.length) continue;
      const p = g.items.filter((c) => c.status === "PASS").length;
      add(main, `<div class="group-head"><span>${g.n}</span><span style="${p < g.items.length ? "color:var(--warn)" : ""}">${p}/${g.items.length} pass</span></div>`);
      add(main, `<div class="list">${g.items.map((c) => {
        const ok = c.status === "PASS";
        return `<div class="row"><span class="ic ${ok ? "" : "warn"}">${ok ? "✓" : "!"}</span><span class="body">
          <div class="t">${esc(c.check)}</div><div class="d">${esc(c.detail)}</div></span></div>`;
      }).join("")}</div>`);
    }
  },
  thermal(main, H) {
    const tp = H.temps, env = H.env;
    const keys = Object.keys(tp).filter((k) => k !== "t");
    const ax = (k) => Math.max(0, AXES.indexOf(k.split(" ")[1]?.[0]));
    chartCard(main, "Temperatures", "°C · one die sensor per gyro and accelerometer, plus board, chamber and lab", {
      x: tp.t, xlabel: "hours since power-on", xname: "t (h)",
      series: [
        ...keys.filter((k) => k.startsWith("gyro")).map((k) => ({ label: k.replace(/ \(.*/, ""), data: tp[k], color: color(ax(k)), width: 1.5 })),
        ...keys.filter((k) => k.startsWith("accel")).map((k) => ({ label: k, data: tp[k], color: color(ax(k)), dash: [2, 3], width: 1.3, toggle: "accels" })),
        { label: "board", data: tp.board, color: css("--ref"), dash: [8, 3, 2, 3], width: 1.3 },
        { label: "chamber", data: interp(env.t, env.chamber, tp.t), color: css("--text2"), width: 1.3 },
        { label: "ambient", data: interp(env.t, env.ambient, tp.t), color: css("--ref"), dash: [6, 4], width: 1.1 },
      ],
      toggles: [...AXES.map((a, i) => ({ name: `gyro ${a}`, color: color(i), style: "line" })), { name: "accels", color: css("--text2"), style: "dot" },
        { name: "board", color: css("--ref"), style: "dash" }, { name: "chamber", color: css("--text2"), style: "line" }, { name: "ambient", color: css("--ref"), style: "dash" }],
    }, "<p>The IMU self-heats by about 8 °C in the first hour while the chamber holds 25 °C ± 0.05 °C. Noise is temperature-dependent, so "
      + "the data before thermal stability can be trimmed.</p>");
    const rt = H.rates;
    const rk = Object.keys(rt).filter((k) => k !== "t");
    chartCard(main, "Rate of change", `°C/min · 60 s smoothing · shaded: warm-up (stable after ${(H.t_stable_s / 60).toFixed(0)} min)`, {
      x: rt.t, xlabel: "hours since power-on", xname: "t (h)", yrange: [-0.25, 0.6], shadeX: [0, H.t_stable_s / 3600],
      series: [...rk.map((k) => ({ label: k.replace(/ \(.*/, ""), data: rt[k], color: color(ax(k)), dash: k.startsWith("accel") ? [2, 3] : undefined, width: 1.3,
          toggle: k.startsWith("accel") ? "accels" : undefined })),
        { label: "+limit", data: rt.t.map(() => H.rate_limit), color: css("--ref"), dash: [6, 4], width: 1, toggle: "± limit", quiet: true },
        { label: "−limit", data: rt.t.map(() => -H.rate_limit), color: css("--ref"), dash: [6, 4], width: 1, toggle: "± limit", quiet: true }],
      toggles: [...AXES.map((a, i) => ({ name: `gyro ${a}`, color: color(i), style: "line" })), { name: "accels", color: css("--text2"), style: "dot" },
        { name: "± limit", color: css("--ref"), style: "dash" }],
    }, `<p>Thermal stability is declared when every die changes by less than ${H.rate_limit} °C/min. The analysis can start there (--start-s).</p>`);
  },
  power(main, H) {
    const P = H.supply;
    chartCard(main, "Supply voltage", "V · min–max per bin with a 60 s triangular moving average", {
      x: P.t, xlabel: "hours since power-on", xname: "t (h)",
      series: [{ label: "max", data: P.hi, color: color(0), band: "hi", key: "range" }, { label: "min", data: P.lo, color: color(0), band: "lo", key: "range" },
        { label: "60 s TMA", data: P.tma, color: css("--text"), width: 1.5 }],
    }, "<p>Supply ripple and droops couple into MEMS drive amplitude and readout gain. A step here that lines up with a step in the rate output would point to a power problem rather than a sensor problem.</p>");
  },
  physics(main, H) {
    const N = H.norms;
    chartCard(main, "|f| − local g", "µg · 10 s means", {
      x: N.t, xlabel: "hours since power-on", xname: "t (h)",
      series: [{ label: "|f| − g", data: N.fnorm_minus_g_ug, color: color(0), width: 1.2 },
        { label: "zero", data: N.t.map(() => 0), color: css("--ref"), dash: [6, 4], width: 1, quiet: true }],
    }, "<p>The magnitude of specific force doesn't depend on how the IMU is mounted. A static IMU must read local gravity, so this checks the accelerometers' scale and units before any frame math. The offset of about +90 µg comes from the biases.</p>");
    chartCard(main, "|ω| vs. Earth rate", "deg/h · 10 s means and 10 min TMA", {
      x: N.t, xlabel: "hours since power-on", xname: "t (h)",
      series: [{ label: "|ω|", data: N.wnorm_dph, color: color(0), width: 1 },
        { label: "10 min TMA", data: N.wnorm_tma_dph, color: color(1), width: 2 },
        { label: "Earth rate", data: N.t.map(() => N.earth_rate_dph), color: css("--ref"), dash: [6, 4], width: 1.2 }],
    }, "<p>A static gyro triad must read Earth rate (15.04 °/h). MEMS biases of about 10 °/h make the match rough, but a units or scale error would be off by orders of magnitude.</p>");
  },
  timing(main, H) {
    const T = H.timing;
    chartCard(main, "Sample interval", "ms · min and max per display bin", {
      x: T.t, xlabel: "hours since power-on", xname: "t (h)", yrange: [T.nominal_ms * 0.9, T.nominal_ms * 1.1],
      series: [{ label: "nominal", data: T.t.map(() => T.nominal_ms), color: css("--ref"), dash: [6, 4], width: 1, quiet: true },
        { label: "max", data: T.dt_hi, color: color(0) }, { label: "min", data: T.dt_lo, color: color(1), dash: [4, 3] }],
    }, "<p>A dropped sample or a timing glitch would show as a spike. Allan variance and PSD assume evenly spaced samples, so timing is checked first.</p>");
    chartCard(main, "Status flags", "1 = flagged", {
      x: T.t, xlabel: "hours since power-on", xname: "t (h)", yrange: [-0.1, 1.1],
      series: [{ label: "IMU status ≠ 0", data: T.status, color: color(1) },
        { label: "table not in position", data: interp(T.table_t, T.table_not_inpos, T.t), color: color(2), dash: [5, 3] }],
    }, "<p>The IMU status word and the table's in-position flag. Any flagged span would be excluded from the analysis.</p>");
  },
  table(main, H) {
    const E = H.encoder;
    chartCard(main, "Encoder position − command", "arcsec · min–max per bin for each table axis", {
      x: E.t, xlabel: "hours since power-on", xname: "t (h)",
      series: [{ label: "outer max", data: E.outer_hi, color: color(0), band: "hi", key: "outer" }, { label: "outer min", data: E.outer_lo, color: color(0), band: "lo", key: "outer" },
        { label: "inner max", data: E.inner_hi, color: color(1), band: "hi", key: "inner", alpha: 0.35 }, { label: "inner min", data: E.inner_lo, color: color(1), band: "lo", key: "inner" }],
    }, "<p>The 2-axis table holds position with sub-arcsecond servo jitter. Truth rotated into the IMU frame (C<sub>LP</sub>·C<sub>PB</sub>) is only as good as this.</p>");
  },
};

// ---------------------------------------------------------------- noise helpers
function params(main, sensor) {
  const R = D.results.filter((r) => r.sensor === sensor);
  const terms = [["N", sensor === "gyro" ? "ARW" : "VRW"], ["B", "Bias inst."], ["K", "RRW"]];
  const unit = (t) => R.find((r) => r.term === t)?.unit || "";
  const cell = (r) => {
    if (!r) return "<div>–</div>";
    const e = r.err_pct, cls = e == null ? "" : Math.abs(e) < 10 ? "err-good" : Math.abs(e) < 35 ? "err-ok" : "err-bad";
    return `<div><b class="${cls}">${fmt(r.estimate, 3)}</b><span class="tr">true ${fmt(r.truth, 3)}</span></div>`;
  };
  add(main, `<section class="card"><h2>Fitted noise terms</h2><div class="sub">Estimate, coloured by error vs. truth (green &lt; 10 %, amber &lt; 35 %, red beyond)</div>
    <div class="params"><div class="h"></div>${terms.map(([t, n]) => `<div class="h">${n}<br><span style="font-weight:500">${unit(t)}</span></div>`).join("")}
    ${AXES.map((a, i) => `<div class="ax"><span class="swatch" style="background:${color(i)}"></span>${a}</div>${terms.map(([t]) => cell(R.find((r) => r.term === t && r.label.startsWith(a)))).join("")}`).join("")}
    </div>${about(D.meta.duration_s / 3600 >= 48
      ? `<p><b>N</b> (white noise) converges in minutes. <b>B</b> (bias instability) is read on the floor at a few hundred seconds, which ${D.meta.duration_s / 3600} h covers many times over. <b>K</b> (rate random walk) only rises clearly above the floor after 1–3 h, so it needs a multi-day record. At ${D.meta.duration_s / 3600} h it lands within about ±25 % on every channel. See the guide's §5.4 for the run-length math.</p>`
      : `<p><b>N</b> (white noise) is recovered to well under 1 %. <b>B</b> (bias instability) is within about 10 %: ${D.meta.duration_s / 3600} h is right at the edge for that. <b>K</b> (rate random walk) only rises clearly above the floor after 1–3 h, so ${D.meta.duration_s / 3600} h holds too few independent windows to pin it down. Switch to the 72 h run at the top to see it converge.</p>`)}</section>`);
}

function scorecard(main) {
  const hrs = D.meta.duration_s / 3600;
  add(main, `<div class="card small"><b>${hrs >= 48 ? "What a long run fixes, and what it can't." : "Two kinds of miss are expected, and that's the lesson."}</b>
    <p style="margin:6px 0 0" class="muted"><b>Rate random walk</b> ${hrs >= 48
      ? `is now within reach: ${hrs} h holds enough hour-long windows to see the +½ slope rise above the floor. But the
        <b>mean residual got worse</b>: RRW makes the bias itself wander by about K·√T (≈ 17 °/h for the gyros, ≈ 340 µg for
        accel Z over ${hrs} h). A long static run measures noise, not bias.`
      : "needs a multi-day record to show clearly (guide §5.4). Compare the 72 h run below."}
    <b>Mean residual</b> isn't the sensor bias, however long you record: in one static position it also absorbs fixture
    misalignment × g (0.5 mrad ≈ 490 µg on a horizontal accelerometer). A multi-position test separates them.</p></div>`);
  if (DS.index.filter((d) => d.kind === "noise").length > 1) compareRuns(add(main, '<section class="card"><h2>Run length</h2><div class="sub">Loading…</div></section>'));
  for (const sensor of ["gyro", "accel"]) {
    const rows = D.results.filter((r) => r.sensor === sensor);
    const cls = (e) => e == null ? "" : Math.abs(e) < 10 ? "err-good" : Math.abs(e) < 35 ? "err-ok" : "err-bad";
    const icon = (e) => e == null ? "" : Math.abs(e) < 10 ? "✓ " : Math.abs(e) < 35 ? "~ " : "✗ ";
    const SHORT = { bias: "Mean residual", N: sensor === "gyro" ? "ARW (white)" : "VRW (white)", B: "Bias instability", K: "Rate random walk" };
    add(main, `<section class="card"><h2>${sensor === "gyro" ? "Gyroscopes" : "Accelerometers"}</h2><div class="table-wrap"><table>
      <thead><tr><th>Axis</th><th>Term</th><th class="num">Est.</th><th class="num">Truth</th><th class="num">Error</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><td>${esc(r.label.split(" ")[0])}</td><td>${esc(SHORT[r.term])}<br><span class="small muted">${esc(r.unit)}</span></td>
        <td class="num">${fmt(r.estimate, 3)}</td><td class="num">${fmt(r.truth, 3)}</td>
        <td class="num ${cls(r.err_pct)}">${icon(r.err_pct)}${r.err_pct == null ? "–" : (Math.round(r.err_pct) || 0) + "%"}</td></tr>`).join("")}</tbody>
      </table></div><div class="sub" style="margin-top:6px">✓ within 10 % · ~ within 35 % · ✗ outside</div></section>`);
  }
}

/** Side-by-side B and K errors for every dataset: the run-length lesson in one table. */
async function compareRuns(card) {
  const sets = await Promise.all(DS.index.filter((d) => d.kind === "noise").map(async (d) => ({ d, data: await loadDS(d.id) })));
  const cls = (e) => e == null ? "" : Math.abs(e) < 10 ? "err-good" : Math.abs(e) < 35 ? "err-ok" : "err-bad";
  const rows = [];
  for (const term of ["B", "K"]) {
    for (const r of sets[0].data.results.filter((x) => x.term === term)) {
      const cells = sets.map(({ data }) => {
        const m = data.results.find((x) => x.sensor === r.sensor && x.term === term && x.label === r.label);
        const e = m?.err_pct;
        return `<td class="num ${cls(e)}">${e == null ? "–" : (Math.round(e) || 0) + "%"}</td>`;
      }).join("");
      rows.push(`<tr><td>${r.sensor} ${esc(r.label.split(" ")[0])}</td><td>${term === "B" ? "Bias inst." : "Rate RW"}</td>${cells}</tr>`);
    }
  }
  card.innerHTML = `<h2>Run length</h2><div class="sub">Error vs. truth for the same sensor, recorded for different lengths</div>
    <div class="table-wrap"><table><thead><tr><th>Channel</th><th>Term</th>${sets.map(({ d }) => `<th class="num">${esc(d.label)}</th>`).join("")}</tr></thead>
    <tbody>${rows.join("")}</tbody></table></div>
    ${about("<p>Bias instability is read on the floor at a few hundred seconds, so both runs cover it many times over. Rate random walk is read at 1–3 h, where a 6 h run holds only a handful of independent windows. Each run is a separate random realization, so errors also scatter by chance: the trend matters more than any single cell.</p>")}`;
}

// ================================================================== random vibration views
Object.assign(S, { run: "Z", vHealth: "checks", vIn: "psd", vImu: "signals", vSensor: "accel" });
const nanull = (a) => a.map((v) => (v == null || !isFinite(v) ? null : v));
const shadeFull = (R) => { const f = R.schedule.find((s) => s.level_db === 0); return [f.t0_s, f.t1_s]; };
/** Put several (x, y) curves on one sorted x grid (uPlot needs a shared x); y is null outside each curve's range. */
function mergeX(curves) {
  const x = [...new Set(curves.flatMap((c) => c.x))].sort((a, b) => a - b);
  return { x, ys: curves.map((c) => {
    const y = interp(c.x, c.y, x), lo = c.x[0], hi = c.x[c.x.length - 1];
    return x.map((v, i) => (v < lo || v > hi ? null : y[i]));
  }) };
}
/** Step trace of the per-segment mean shift (from the level table) on the display time grid. */
function segMeans(R, t, k, gyro = false) {
  return t.map((v) => {
    const i = R.schedule.findIndex((s) => v >= s.t0_s && v < s.t1_s);
    if (i < 0) return null;
    const l = R.levels[i];
    return gyro ? l.d_gyro_dph[k] : l.d_accel_ug[k] / 1e3;
  });
}
function runSeg(main, extra = "") {
  return seg(main, AXES.map((a) => [a, `${a} run`]), S.run, (v) => { S.run = v; rerender(); }, extra);
}
const stat = (k, v, u = "") => `<div class="stat"><div class="k">${k}</div><div class="v">${v}<small>${u}</small></div></div>`;
const tcls = (est, tru, tol = 10) => tru == null || tru === 0 ? "" : Math.abs(100 * (est / tru - 1)) < tol ? "err-good" : Math.abs(100 * (est / tru - 1)) < 35 ? "err-ok" : "err-bad";

const VVIEWS = {
  // ---------------------------------------------------------------- home
  home(main) {
    const m = D.meta, C = D.checks, Rz = D.runs.Z, R = D.runs[S.run];
    const nPass = C.filter((c) => c.status === "PASS").length, nWarn = C.filter((c) => c.status === "WARN").length;
    const hero = add(main, `<div class="hero">
      <a class="status" href="#health/checks"><div class="big">${nPass}/${C.length}</div>
        <div class="txt">Checks passed${nWarn ? ` · ${nWarn} warnings` : ""}<span>Input tolerance, Gaussian drive, rectification, shift …</span></div>${chev}</a>
      <div class="hero-sub">Random vibration test of the simulated MEMS IMU: ${esc(m.profile.name)} profile, 20–2000 Hz, ${m.profile.grms.toFixed(2)} grms,
      one run per axis on a shaker. Step up −12/−9/−6/−3 dB, ${m.run_s ? "300 s" : ""} at full level, with quiet records before and after.</div></div>`);
    if (nPass < C.length) hero.querySelector(".status").style.cssText = "background:transparent;border:1px solid var(--warn);color:var(--warn)";
    runSeg(main, "sm");
    const grid = add(main, '<div class="tgrid"></div>');
    const tcard = (href, title, sub, foot = "") => add(grid, `<a class="tcard" href="${href}">
      <div class="tc-head"><b>${title}</b>${chev}</div><div class="tc-sub">${sub}</div><div class="mini"></div>${foot}</a>`);
    const kv = (k, v, u) => `<div class="kv"><span class="k">${k}</span><span class="v">${v}<small>${u}</small></span></div>`;
    const ref = css("--text2");

    let c = tcard("#signals/psd", "Input spectrum", `${S.run} run: control PSD vs the profile`,
      `<div class="tc-foot">${kv("Control", R.input.grms_ctrl.toFixed(2), "grms")}${kv("Lines in tol.", R.input.pct_lines_in_tol.toFixed(0), "%")}</div>`);
    plot($(".mini", c), { mini: true, x: R.input.f, logx: true, logy: true, yrange: [1e-4, 0.2],
      series: [{ label: "ref", data: R.input.ref, color: ref, dash: [5, 3], width: 1.2 }, { label: "ctrl", data: R.input.ctrl, color: color(0), width: 1.4 }] });

    c = tcard("#signals/level", "Level schedule", "grms at the table and at the IMU",
      `<div class="tc-foot">${kv("At IMU", R.trans.grms_mon.toFixed(2), "grms")}${kv("Fixture gain", "+" + R.trans.amplification_pct.toFixed(0), "%")}</div>`);
    plot($(".mini", c), { mini: true, x: R.timeline.t,
      series: [{ label: "ctrl", data: R.timeline.ctrl, color: color(0), width: 1.2 }, { label: "mon", data: R.timeline.mon, color: color(1), width: 1.2 }] });

    const j = AXES.indexOf(S.run);
    c = tcard("#noise/signals", "Rectification", `${S.run} accel, ${R.means.avg_s} s means: the bias steps up with the level`,
      `<div class="tc-foot">${AXES.map((a, k) => kv(`VRE ${a}`, D.runs[a].rect.accel_vre[k].toFixed(1), "µg/g²")).join("")}</div>`);
    plot($(".mini", c), { mini: true, x: R.means.t, series: [{ label: "accel", data: R.means.accel_mg[j], color: color(j), width: 1.2 },
      { label: "segment", data: segMeans(R, R.means.t, j), color: css("--text"), width: 1.6 }] });

    c = tcard("#noise/spectra", "Gyros under vibration", "Z run: IPG gyros pick up board-Z vibration",
      `<div class="tc-foot">${[0, 1].map((k) => kv(`g² sens. ${AXES[k]}`, Rz.rect.gyro_g2[k].toFixed(2), "°/h/g²")).join("")}</div>`);
    plot($(".mini", c), { mini: true, x: Rz.resp.f, logx: true, logy: true,
      series: [0, 1].flatMap((k) => [{ label: "q", data: Rz.resp.gyro_quiet[k], color: color(k), dash: [3, 3], width: 1 },
        { label: "v", data: Rz.resp.gyro_vibe[k], color: color(k), width: 1.3 }]) });

    c = tcard("#signals/fixture", "Fixture", "Transmissibility: monitor / control",
      `<div class="tc-foot">${kv("fn", R.trans.fn_fit.toFixed(0), "Hz")}${kv("Q", R.trans.Q_fit.toFixed(1), "")}</div>`);
    plot($(".mini", c), { mini: true, x: R.trans.f, logx: true, logy: true,
      series: [{ label: "fit", data: R.trans.fit, color: ref, dash: [5, 3], width: 1 }, { label: "H1", data: nanull(R.trans.mag), color: color(1), width: 1.6 }] });

    const sc = scoreRows();
    const good = sc.filter((r) => r.cls === "err-good").length;
    add(grid, `<a class="tcard" href="#noise/score"><div class="tc-head"><b>Scorecard</b>${chev}</div>
      <div class="tc-sub">Measured vibration coefficients vs. the simulation's answer key</div>
      <div class="bignum">${good}<small> / ${sc.length} within 10 %</small></div>
      <div class="tc-sub">The pre/post shift is the hard one: the sensor's own drift is as big as the limit.</div></a>`);
    add(grid, `<a class="tcard" href="learn/random_vibe_guide.html"><div class="tc-head"><b>How it works</b>${chev}</div>
      <div class="tc-sub">The random vibration guide: profiles, grms math, statistics, VRE, standards</div>
      <img class="thumb" src="learn/figures/vibe_profiles.png" alt="Random vibration profiles"></a>`);
  },

  // ---------------------------------------------------------------- health
  health(main) {
    seg(main, [["checks", "Checks"], ["levels", "Levels"], ["thermal", "Thermal"]], S.vHealth,
      (v) => { S.vHealth = v; history.replaceState(null, "", `#health/${v}`); rerender(); });
    if (S.vHealth === "thermal") {
      runSeg(main, "sm");
      const T = D.runs[S.run].temps;
      chartCard(main, "Temperatures", `°C · ${S.run} run · die sensors and board`, {
        x: T.t, xlabel: "seconds into run", xname: "t (s)", shadeX: shadeFull(D.runs[S.run]),
        series: [...AXES.map((a, i) => ({ label: `gyro ${a}`, data: T[`gyro ${a}`], color: color(i), width: 1.4 })),
          { label: "board", data: T.board, color: css("--ref"), dash: [6, 4], width: 1.2 }],
      }, "<p>The IMU was powered for 2 h before the run, so it is thermally stable. The shaded span is full level. A shaker test in a real lab can warm the fixture; a step here that lines up with the vibration would confound the rectification measurement.</p>");
      return;
    }
    if (S.vHealth === "levels") {
      runSeg(main, "sm");
      const R = D.runs[S.run], j = AXES.indexOf(S.run);
      add(main, `<section class="card"><h2>Level table</h2><div class="sub">${S.run} run · steady part of every segment (first 5 s and last 1 s skipped)</div>
        <div class="table-wrap"><table><thead><tr><th>Segment</th><th class="num">Control<br>grms</th><th class="num">Monitor<br>grms</th>
        <th class="num">Accel ${S.run}<br>σ (mg)</th><th class="num">Δ accel ${S.run}<br>(µg)</th><th class="num">Δ gyro X/Y/Z<br>(°/h)</th></tr></thead>
        <tbody>${R.levels.map((l) => `<tr><td>${esc(l.label)}</td><td class="num">${l.level_db == null ? "–" : l.grms_ctrl.toFixed(2)}</td>
          <td class="num">${l.level_db == null ? "–" : l.grms_mon.toFixed(2)}</td><td class="num">${fmt(l.accel_std_mg[j], 3)}</td>
          <td class="num">${l.d_accel_ug[j].toFixed(0)}</td><td class="num">${l.d_gyro_dph.map((v) => v.toFixed(1)).join(" / ")}</td></tr>`).join("")}</tbody>
        </table></div>${about("<p>Each −3 dB step halves the PSD, so grms falls by √2 per step. Δ is the mean shift from the first quiet record. The accelerometer's Δ grows with grms², which is the signature of vibration rectification. The last row (quiet, after) is the pre/post shift.</p>")}</section>`);
      return;
    }
    for (const a of AXES) {
      const items = D.checks.filter((c) => c.run === a);
      const p = items.filter((c) => c.status === "PASS").length;
      add(main, `<div class="group-head"><span>${a} run · ${esc(D.runs[a].fixture)}</span><span style="${p < items.length ? "color:var(--warn)" : ""}">${p}/${items.length} pass</span></div>`);
      add(main, `<div class="list">${items.map((c) => {
        const ok = c.status === "PASS";
        return `<div class="row"><span class="ic ${ok ? "" : "warn"}">${ok ? "✓" : c.status === "WARN" ? "!" : "✗"}</span><span class="body">
          <div class="t">${esc(c.check)}${ok ? "" : ` <small style="color:var(--warn)">${c.status}</small>`}</div><div class="d">${esc(c.detail)}</div></span></div>`;
      }).join("")}</div>`);
    }
  },

  // ---------------------------------------------------------------- input verification
  signals(main) {
    seg(main, [["psd", "Spectrum"], ["level", "Level"], ["pdf", "PDF"], ["fixture", "Fixture"]], S.vIn,
      (v) => { S.vIn = v; history.replaceState(null, "", `#signals/${v}`); rerender(); });
    runSeg(main, "sm");
    const R = D.runs[S.run], I = R.input, ref = css("--text2");
    if (S.vIn === "level") {
      const T = R.timeline;
      chartCard(main, "grms vs time", "g · 1 s windows · shaded: full level", {
        x: T.t, xlabel: "seconds into run", xname: "t (s)", shadeX: shadeFull(R),
        series: [{ label: "control (table)", data: T.ctrl, color: color(0), width: 1.4 }, { label: "monitor (at IMU)", data: T.mon, color: color(1), width: 1.4 },
          { label: "cross axes (rss)", data: T.cross, color: ref, width: 1.2 }],
      }, `<p>Quiet, then −12, −9, −6, −3 dB for 60 s each, then 300 s at full level, then quiet again. Each 3 dB step multiplies grms by 1.41.
        The monitor next to the IMU reads ${R.trans.grms_mon.toFixed(2)} grms while the controller holds the table at ${I.grms_ctrl.toFixed(2)}: the fixture amplifies the top of the band (see Fixture).</p>`);
    } else if (S.vIn === "pdf") {
      const P = R.pdf;
      add(main, `<div class="stats">${stat("Kurtosis", P.kurtosis.toFixed(2), "(3 = Gaussian)")}${stat("Crest factor", P.crest_factor.toFixed(1), "peak/σ")}${stat("Skew", P.skewness.toFixed(3))}</div>`);
      chartCard(main, "Amplitude distribution", "probability density vs acceleration / σ · control, full level", {
        x: P.x, xlabel: "acceleration / σ", xname: "a/σ", logy: true, yrange: [1e-8, 1],
        series: [{ label: "Gaussian", data: P.gauss, color: ref, dash: [6, 4], width: 1.2 }, { label: "measured", data: nanull(P.measured), color: color(0), points: true, size: 6 }],
      }, `<p>A shaker controller makes Gaussian random vibration: the instantaneous acceleration is normally distributed with σ = grms.
        On a log scale the Gaussian is a parabola, and the tails are where problems show: drive clipping cuts them off, impacts and rattles fatten them.
        ±3σ is exceeded 0.27 % of the time, so a ${(P.n / 1e6).toFixed(1)} M-sample record reaches ±${P.crest_factor.toFixed(1)}σ. Judge sensor range against 5σ, not grms.</p>`);
    } else if (S.vIn === "fixture") {
      const Tr = R.trans, tru = R.truth;
      add(main, `<div class="stats">${stat("fn (fit)", Tr.fn_fit.toFixed(0), "Hz")}${stat("Q (fit)", Tr.Q_fit.toFixed(1))}${stat("At the IMU", Tr.grms_mon.toFixed(2), `grms (+${Tr.amplification_pct.toFixed(0)} %)`)}</div>`);
      chartCard(main, "Fixture transmissibility", "g/g · H1 = G<sub>xy</sub>/G<sub>xx</sub>, control → monitor · dashed = SDOF fit", {
        x: Tr.f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, logy: true, yrange: [0.5, 20],
        series: [{ label: "SDOF fit", data: Tr.fit, color: ref, dash: [6, 4], width: 1.2 }, { label: "measured", data: nanull(Tr.mag), color: color(1), width: 2 }],
      }, `<p>The fixture is a mass on a spring: below its natural frequency it is rigid (|T| = 1), at f<sub>n</sub> it amplifies by about Q, above √2·f<sub>n</sub> it isolates.
        Here the mode is above the 2 kHz test band${tru ? ` (truth ${tru.fixture_fn_hz} Hz, Q ${tru.fixture_Q})` : ""}, as fixture design aims for, but the rising skirt still adds ${Tr.amplification_pct.toFixed(0)} % to the grms the IMU sees.
        The measured line stops at 2 kHz: above it there is no drive, so coherence drops and H1 means nothing. A mode inside the band would follow Miles' equation, grms ≈ √(π/2·f<sub>n</sub>·Q·P(f<sub>n</sub>)).</p>`);
    } else {
      add(main, `<div class="stats">${stat("Control", I.grms_ctrl.toFixed(2), `grms (${I.grms_err_pct >= 0 ? "+" : ""}${I.grms_err_pct.toFixed(1)} %)`)}${stat("In tolerance", I.pct_lines_in_tol.toFixed(0), "% of lines")}${stat("DOF", I.dof, `±${Math.max(-I.ci90_db[0], I.ci90_db[1]).toFixed(1)} dB (90 %)`)}</div>`);
      const cx = I.cross_axes;
      chartCard(main, "Control PSD vs profile", `g²/Hz · ${esc(D.meta.profile.name)} · band = tolerance (±3 dB below 500 Hz, ±6 dB above)`, {
        x: I.f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, logy: true, yrange: [1e-6, 0.3],
        series: [{ label: "tol hi", data: nanull(I.tol_hi), color: ref, band: "hi", key: "tolerance", alpha: 0.18 }, { label: "tol lo", data: nanull(I.tol_lo), color: ref, band: "lo", key: "tolerance" },
          { label: "profile", data: nanull(I.ref), color: css("--text"), dash: [6, 4], width: 1.2 },
          { label: `control ${S.run}`, data: I.ctrl, color: color(AXES.indexOf(S.run)), width: 2 },
          ...cx.map((a, k) => ({ label: `cross ${a}`, data: I.cross[k], color: color(AXES.indexOf(a)), width: 1, toggle: "cross axes" }))],
        toggles: [{ name: "tolerance", color: ref, style: "box" }, { name: "profile", color: css("--text"), style: "dash" },
          { name: `control ${S.run}`, color: color(AXES.indexOf(S.run)), style: "line" }, { name: "cross axes", color: ref, style: "line" }],
      }, `<p>The controller adjusts its drive line by line until the control accelerometer's PSD matches the profile. Between breakpoints the profile is a straight line on log-log axes:
        +3 dB/octave means PSD ∝ f. grms is the square root of the area under the PSD: here ${I.grms_ref.toFixed(2)} grms, of which two thirds lies above 350 Hz.</p>
        <p>The estimate is a Welch average (Δf = ${I.df_hz.toFixed(2)} Hz, ${I.n_averages} averages, ${I.dof} DOF), so each line carries a chi-square uncertainty of ±${Math.max(-I.ci90_db[0], I.ci90_db[1]).toFixed(1)} dB at 90 %.
        Cross-axis motion is ${I.cross_pct.map((v) => v.toFixed(0)).join(" and ")} % of the drive axis.</p>`);
    }
  },

  // ---------------------------------------------------------------- IMU response
  noise(main) {
    seg(main, [["signals", "Signals"], ["spectra", "Spectra"], ["frf", "FRF"], ["rect", "Rectify"], ["score", "Score"]], S.vImu,
      (v) => { S.vImu = v; history.replaceState(null, "", `#noise/${v}`); rerender(); });
    if (S.vImu === "score") return vscore(main);
    const row = add(main, '<div class="seg-row"></div>');
    seg(row, AXES.map((a) => [a, `${a} run`]), S.run, (v) => { S.run = v; rerender(); });
    if (S.vImu !== "frf") seg(row, [["accel", "Accel"], ["gyro", "Gyro"]], S.vSensor, (v) => { S.vSensor = v; rerender(); });
    const R = D.runs[S.run], j = AXES.indexOf(S.run), ref = css("--text2"), acc = S.vSensor === "accel";
    if (S.vImu === "signals") {
      const M = R.means;
      chartCard(main, `${acc ? "Accelerometer" : "Gyro"} ${M.avg_s} s means`, `${acc ? "mg" : "°/h"} · change from the first quiet record · black = mean of each segment · shaded: full level`, {
        x: M.t, xlabel: "seconds into run", xname: "t (s)", shadeX: shadeFull(R),
        series: [...AXES.map((a, k) => ({ label: `${acc ? "accel" : "gyro"} ${a}`, data: (acc ? M.accel_mg : M.gyro_dph)[k], color: color(k), width: 1.4 })),
          { label: `segment mean ${AXES[acc ? j : (S.run === "Z" ? 1 : 2)]}`, data: segMeans(R, M.t, acc ? j : (S.run === "Z" ? 1 : 2), !acc), color: css("--text"), width: 2 }],
      }, acc ? `<p>The vibration averages to zero, but the accelerometer's mean does not: the ${S.run} channel steps up with every level and drops back when the shaker stops.
          That's vibration rectification, a K<sub>2</sub>·grms² error from the sensor's square-law nonlinearity (${R.rect.accel_vre[j].toFixed(1)} µg/g² here).
          The other two axes see only the 10 % cross-axis motion.</p>`
        : `<p>On the Z run, the in-plane gyros (X, Y) shift by tens of °/h at full level: their out-of-plane sense mode feels board-Z acceleration, and its square rectifies (g² sensitivity).
          On the X and Y runs the out-of-plane Z gyro is the one most exposed. The wander between steps is the gyro's own bias instability.</p>`);
      const E = R.excerpt;
      const imuOn = E.t_ms.map((t) => { const k = Math.round(t); return Math.abs(t - k) < 1e-6 && k < E.accel.length ? E.accel[k] : null; });
      if (acc) chartCard(main, "100 ms of raw samples", `g · drive axis ${S.run} at t = ${E.at_s.toFixed(0)} s · monitor at 8 kHz vs IMU output at 1 kHz`, {
        x: E.t_ms, xlabel: "milliseconds", xname: "t (ms)",
        series: [{ label: "monitor (input)", data: E.mon, color: ref, width: 1 }, { label: `IMU accel ${S.run}`, data: imuOn, color: color(j), width: 1.8, spanGaps: true }],
      }, "<p>The IMU's 300 Hz output filter removes most of the content above a few hundred hertz and delays what is left by about 1.5 ms. The rest of the input still reaches the sensing element and drives the nonlinear errors.</p>");
      else chartCard(main, "100 ms of raw gyro samples", `°/h · minus quiet mean · ${S.run} run at t = ${E.at_s.toFixed(0)} s`, {
        x: E.t_imu_ms, xlabel: "milliseconds", xname: "t (ms)",
        series: AXES.map((a, k) => ({ label: `gyro ${a}`, data: E.gyro[k], color: color(k), width: 1.3 })),
      }, "<p>Sample-level gyro output is dominated by white noise. The linear g-sensitivity adds a component that follows the vibration and averages out; the g² term adds a mean that does not.</p>");
    } else if (S.vImu === "spectra") {
      const P = R.resp;
      if (acc) {
        const mm = mergeX([{ x: P.f_mon, y: P.mon }, ...[0, 1, 2].map((k) => ({ x: P.f, y: P.accel_vibe[k] })), { x: P.f, y: P.accel_quiet[j] }]);
        chartCard(main, "Accelerometer PSD", `g²/Hz · ${S.run} run · monitor (input) vs IMU output at full level · dashed = quiet`, {
          x: mm.x, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, logy: true, yrange: [1e-10, 1],
          series: [{ label: `monitor ${S.run}`, data: mm.ys[0], color: ref, width: 1.2, spanGaps: true },
            ...[0, 1, 2].map((k) => ({ label: `IMU ${AXES[k]}`, data: mm.ys[k + 1], color: color(k), width: k === j ? 2 : 1.1, spanGaps: true })),
            { label: `IMU ${S.run} quiet`, data: mm.ys[4], color: css("--text"), dash: [5, 4], width: 1, spanGaps: true }],
        }, `<p>The IMU follows the input up to its 300 Hz filter and stops at its 500 Hz Nyquist frequency. Below 20 Hz, where the shaker puts nothing, the IMU still shows a flat floor about 400× (26 dB) above the quiet record: <b>aliasing</b>.
          Input near 1 kHz is only attenuated by about 44 dB by the 4th-order filter, and decimation to 1 kHz folds it onto DC. A steeper decimation filter would remove it.</p>`);
      } else {
        chartCard(main, "Gyro ASD", `°/h/√Hz · ${S.run} run · solid = full level, dashed = quiet`, {
          x: P.f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, logy: true,
          series: [0, 1, 2].flatMap((k) => [{ label: `gyro ${AXES[k]}`, data: P.gyro_vibe[k], color: color(k), width: 1.6 },
            { label: `${AXES[k]} quiet`, data: P.gyro_quiet[k], color: color(k), dash: [4, 3], width: 1, toggle: "quiet", quiet: true }]),
          toggles: [...AXES.map((a, k) => ({ name: `gyro ${a}`, color: color(k), style: "line" })), { name: "quiet", color: ref, style: "dash" }],
        }, `<p>Where solid rises above dashed, vibration is getting into the gyro. On the Z run the in-plane gyros X and Y rise between 20 and 200 Hz: their linear g-sensitivity
          (${R.gsens.g1_dph_per_g.map((v) => v.toFixed(1)).join(" / ")} °/h/g from the FRF) copies the vibration into the rate output. On the X and Y runs the out-of-plane Z gyro couples at about 20 °/h/g.</p>`);
      }
    } else if (S.vImu === "frf") {
      const F = R.frf;
      add(main, `<div class="stats">${stat("Group delay", F.delay_ms.toFixed(2), "ms")}${R.truth ? stat("Truth", R.truth.accel_delay_ms.toFixed(2), "ms") : ""}${stat("Output filter", "300", "Hz, 4th order")}</div>`);
      chartCard(main, "Accelerometer frequency response", `dB · IMU accel ${S.run} / monitor ${S.run} (H1)`, {
        x: F.f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true, yrange: [-30, 5],
        series: [{ label: "|H1|", data: nanull(F.mag_db), color: color(j), width: 2 }, { label: "−3 dB", data: F.f.map(() => -3), color: ref, dash: [4, 4], width: 1, quiet: true }],
      }, "<p>The monitor accelerometer is the reference input, so H1 = G<sub>xy</sub>/G<sub>xx</sub> measures the IMU's own output filter: flat to 100 Hz, −3 dB at 300 Hz. Lines are shown only where coherence > 0.5: below 20 Hz there is no drive.</p>");
      const lin = F.f.map((f) => -360 * f * F.delay_ms * 1e-3);
      chartCard(main, "Phase", "degrees · dashed = pure delay fitted 40–160 Hz", {
        x: F.f, xlabel: "frequency (Hz)", xname: "f (Hz)", logx: true,
        series: [{ label: "phase", data: nanull(F.phase_deg), color: color(j), width: 2 }, { label: "pure delay", data: lin, color: ref, dash: [6, 4], width: 1.2 }],
      }, "<p>A pure delay τ is a phase of −360°·f·τ. The slope at low frequency gives the filter's group delay, which matters when the IMU is fused with other sensors or used in a control loop. The IMU and the DAQ must share a time base for this to be meaningful.</p>");
    } else {
      const Rc = R.rect, x = [0, ...Rc.g2], xmax = Math.max(...Rc.g2);
      const ys = acc ? Rc.d_accel_ug : Rc.d_gyro_dph, sl = acc ? Rc.accel_vre : Rc.gyro_g2, u = acc ? "µg" : "°/h";
      const tr = R.truth ? (acc ? AXES.map((a, k) => (k === j ? R.truth.accel_vre_ug_per_g2 : 0)) : R.truth.gyro_g2_dph_per_g2) : null;
      add(main, `<div class="stats">${AXES.map((a, k) => stat(`${acc ? "VRE" : "g² sens."} ${a}`, sl[k].toFixed(acc ? 1 : 2), `${u}/g²${tr ? ` (true ${tr[k]})` : ""}`)).join("")}</div>`);
      chartCard(main, `${acc ? "Accelerometer" : "Gyro"} mean shift vs g²`, `${u} · ${S.run} run · one point per level · lines = slope through origin`, {
        x, xlabel: `input g² at the IMU (monitor ${S.run} variance)`, xname: "g²",
        series: AXES.flatMap((a, k) => [{ label: `${a}`, data: [null, ...ys.map((r) => r[k])], color: color(k), points: true, size: 9 },
          { label: `${a} fit`, data: x.map((v) => v * sl[k]), color: color(k), width: 1.2, toggle: `${a}`, quiet: true }]),
        toggles: AXES.map((a, k) => ({ name: a, color: color(k), style: "box" })),
      }, acc ? `<p>For zero-mean vibration a, every odd term of the sensor's model averages out but a² does not: ⟨a²⟩ = σ². A square-law nonlinearity K<sub>2</sub> therefore shifts the mean by K<sub>2</sub>·σ².
          Fitting the shift at each level against the monitor's σ² gives K<sub>2</sub> (the vibration rectification coefficient, µg/g²). Five levels spanning 16:1 also test that the law really is quadratic.</p>`
        : `<p>A MEMS gyro's g² sensitivity rectifies the same way: Δω = G<sub>2</sub>·σ². On the Z run the in-plane gyros' out-of-plane sense axis is driven directly. The small terms on the other runs sit near the gyro's own drift over the run, so their points scatter.</p>`);
    }
  },
};

function scoreRows() {
  const rows = [];
  const push = (run, name, est, tru, unit, tol = 10) => rows.push({ run, name, est, tru, unit, cls: tcls(est, tru, tol) });
  for (const a of AXES) {
    const R = D.runs[a], T = R.truth, j = AXES.indexOf(a);
    if (!T) continue;
    push(a, `Accel VRE ${a}`, R.rect.accel_vre[j], T.accel_vre_ug_per_g2, "µg/g²");
    push(a, "Fixture fn", R.trans.fn_fit, T.fixture_fn_hz, "Hz");
    push(a, "Fixture Q", R.trans.Q_fit, T.fixture_Q, "");
    push(a, "Accel delay", R.frf.delay_ms, T.accel_delay_ms, "ms");
    AXES.forEach((g, k) => { if (T.gyro_g2_dph_per_g2[k] >= 0.25) push(a, `Gyro ${g} g² sens.`, R.rect.gyro_g2[k], T.gyro_g2_dph_per_g2[k], "°/h/g²"); });
    AXES.forEach((g, k) => { if (T.gyro_g1_eff_dph_per_g[k] >= 15) push(a, `Gyro ${g} g-sens. (eff.)`, R.gsens.g1_dph_per_g[k], T.gyro_g1_eff_dph_per_g[k], "°/h/g"); });
  }
  return rows;
}

function vscore(main) {
  const rows = scoreRows();
  add(main, `<div class="card small"><b>Strong terms come out within a few percent. The pre/post shift doesn't, and that's the lesson.</b>
    <p style="margin:6px 0 0" class="muted">The ramp gives five well-spread levels, so the rectification slopes are well determined.
    The planted +80 µg accel Z shift after the Z run, though, is smaller than what the sensor's own bias drift does between the two quiet records
    (1σ ≈ 50 µg), and the Y run shows −95 µg with no real shift at all. The 100 µg limit is inside 3σ of that noise, so the test can't resolve it: lengthen the quiet records or set the limit from the noise test.</p></div>`);
  add(main, `<section class="card"><h2>Coefficients</h2><div class="sub">Estimate vs. answer key (only terms large enough to measure)</div><div class="table-wrap"><table>
    <thead><tr><th>Run</th><th>Term</th><th class="num">Est.</th><th class="num">Truth</th><th class="num">Error</th></tr></thead>
    <tbody>${rows.map((r) => `<tr><td>${r.run}</td><td>${esc(r.name)}<br><span class="small muted">${esc(r.unit)}</span></td>
      <td class="num">${fmt(r.est, 3)}</td><td class="num">${fmt(r.tru, 3)}</td>
      <td class="num ${r.cls}">${(Math.round(100 * (r.est / r.tru - 1)) || 0)}%</td></tr>`).join("")}</tbody></table></div>
    ${about("<p>g-sens. (eff.) is the linear coupling the FRF actually measures: G<sub>1</sub> + 2·G<sub>2</sub>·g<sub>0</sub>, because the g² term multiplies the static 1 g of gravity too. On the vertical Z run that's 60 − 1.6 = 58.4 °/h/g for the in-plane gyros.</p>")}</section>`);
  const fl = (a) => D.runs[a].shift.floor_1sigma;
  add(main, `<section class="card"><h2>Pre/post shift</h2><div class="sub">Post minus pre, quiet records · ±1σ = drift of this sensor with no real shift</div><div class="table-wrap"><table>
    <thead><tr><th>Run</th><th class="num">Accel X/Y/Z (µg)</th><th class="num">Gyro X/Y/Z (°/h)</th></tr></thead>
    <tbody>${AXES.map((a) => { const s = D.runs[a].shift, t = D.runs[a].truth, ta = t ? t.accel_shift_ug.map((v, k) => (v ? `+${v} µg ${AXES[k]}` : "")).filter(Boolean) : [];
      return `<tr><td>${a}<br><span class="small muted">truth: ${ta.length ? ta.join(", ") : "none"}</span></td>
      <td class="num">${s.accel_ug.map((v) => v.toFixed(0)).join(" / ")}<br><span class="small muted">±${fl(a) ? fl(a).accel_ug.map((v) => v.toFixed(0)).join(" / ") : "–"}</span></td>
      <td class="num">${s.gyro_dph.map((v) => v.toFixed(1)).join(" / ")}<br><span class="small muted">±${fl(a) ? fl(a).gyro_dph.map((v) => v.toFixed(1)).join(" / ") : "–"}</span></td>
</tr>`; }).join("")}</tbody></table></div></section>`);
}

// ================================================================== thermal step test views
Object.assign(S, { tSensor: "gyro", tAxis: 0, tHealth: "checks", tCal: "bias", tChk: "bias", tRun: "cal" });
const isThermal = () => D && D.meta.kind === "thermal";
const TTITLES = { home: "Home", health: "Health", signals: "Cal", noise: "Check", learn: "Learn" };
const TU = { gyro: "°/h", accel: "µg" };
const COOL = () => css("--s1"), HEAT = () => css("--bad");
const konst = (x, v) => x.map(() => v);
const sensorSeg = (main, extra = "sm") => seg(main, [["gyro", "Gyro"], ["accel", "Accel"]], S.tSensor, (v) => { S.tSensor = v; rerender(); }, extra);
const axisSeg = (main) => seg(main, AXES.map((a, i) => [i, a]), S.tAxis, (v) => { S.tAxis = +v; rerender(); }, "sm");
const statusRows = (items) => `<div class="list">${items.map((c) => {
  const ok = c.status === "PASS";
  return `<div class="row"><span class="ic ${ok ? "" : "warn"}">${ok ? "✓" : c.status === "WARN" ? "!" : "✗"}</span><span class="body">
    <div class="t">${esc(c.check)}${ok ? "" : ` <small style="color:var(--warn)">${c.status}</small>`}</div><div class="d">${esc(c.detail)}</div></span></div>`;
}).join("")}</div>`;
/** plateau points by approach direction + fit and truth curves vs die temperature */
function vsTSeries(V, mini = false) {
  const s = [
    { label: "cooling", data: V.cool, color: COOL(), points: true, size: mini ? 5 : 8 },
    { label: "heating", data: V.heat, color: HEAT(), points: true, size: mini ? 5 : 8 },
    { label: "start", data: V.start, color: css("--ref"), points: true, size: mini ? 5 : 8 },
  ];
  if (V.fit) s.push({ label: "fit", data: V.fit, color: color(S.tAxis), width: 1.8, spanGaps: true });
  if (V.truth) s.push({ label: "truth", data: V.truth, color: css("--text2"), dash: [5, 4], width: 1.2, spanGaps: true });
  return s;
}
function tempTraces(T, withAccel = false) {
  return [{ label: "chamber air", data: T.chamber, color: css("--ref"), width: 1.2 },
    ...AXES.map((a, i) => ({ label: `gyro ${a} die`, data: T.gyro[i], color: color(i), width: 1.4 })),
    ...(withAccel ? AXES.map((a, i) => ({ label: `accel ${a} die`, data: T.accel[i], color: color(i), dash: [4, 3], width: 1.2, show: false })) : [])];
}
function tScoreRows() {
  const rows = [];
  const push = (sensor, name, est, tru, unit, tol = 10) => rows.push({ sensor, name, est, tru, unit, cls: tcls(est, tru, tol) });
  for (const s of ["gyro", "accel"]) {
    const C = D.cal[s].coef, T = D.cal[s].truth_th, t = D.cal[s].truth;
    if (!T) continue;
    const key = s === "gyro" ? "deg_per_hr" : "ug";
    AXES.forEach((a, j) => {
      if (!C.sf_poly_ppm[j]) return;
      push(s, `${a} scale factor @25 °C`, C.sf_poly_ppm[j][2], T.sf_ppm[j], "ppm");
      push(s, `${a} SF slope`, C.sf_poly_ppm[j][1], T.sf_tc1_ppm_per_c[j], "ppm/°C");
      push(s, `${a} SF curvature`, C.sf_poly_ppm[j][0], T.sf_tc2_ppm_per_c2[j], "ppm/°C²");
    });
    AXES.forEach((a, j) => push(s, `${a} bias slope`, C.bias_poly[j][2], T[`bias_tc1_${key}_per_c`][j], `${TU[s]}/°C`));
    AXES.forEach((a, j) => push(s, `${a} bias @25 °C`, C.bias_poly[j][3], T[`bias_${key}`][j], TU[s], 35));
    AXES.forEach((a, j) => push(s, `${a} dT/dt coefficient`, C.rate_coeff[j], t.rate_coeff[j], `${TU[s]} per °C/min`, 35));
    AXES.forEach((a, j) => push(s, `${a} hysteresis ±` + (C.hysteresis_sigma_wander ? ` (1σ ${C.hysteresis_sigma_wander[j].toFixed(1)})` : ""), Math.abs(C.hysteresis_half_width[j]), t.hysteresis_half_width[j], TU[s], 35));
  }
  return rows;
}

const TVIEWS = {
  // ---------------------------------------------------------------- home
  home(main) {
    const m = D.meta, C = D.checks;
    const nPass = C.filter((c) => c.status === "PASS").length, nWarn = C.filter((c) => c.status === "WARN").length;
    const nFail = C.filter((c) => c.status === "FAIL").length;
    const hero = add(main, `<div class="hero">
      <a class="status" href="#health/checks"><div class="big">${nPass}/${C.length}</div>
        <div class="txt">Checks passed${nWarn ? ` · ${nWarn} warnings` : ""}${nFail ? ` · ${nFail} uncompensated fails (expected)` : ""}<span>Soak, fits, compensated bias / scale factor / misalignment …</span></div>${chev}</a>
      <div class="hero-sub">Thermal step test of the simulated IMU in a chamber on the 2-axis rate table. Calibration run
      ${m.cal_setpoints.join(" → ")} °C (${(m.cal_s / 3600).toFixed(1)} h), then a check run at new temperatures
      ${m.check_setpoints.join(" → ")} °C (${(m.check_s / 3600).toFixed(1)} h) with the fitted compensation applied.</div></div>`);
    hero.querySelector(".status").style.cssText = "background:transparent;border:1px solid var(--warn);color:var(--warn)";
    const grid = add(main, '<div class="tgrid"></div>');
    const tcard = (href, title, sub, foot = "") => add(grid, `<a class="tcard" href="${href}">
      <div class="tc-head"><b>${title}</b>${chev}</div><div class="tc-sub">${sub}</div><div class="mini"></div>${foot}</a>`);
    const kv = (k, v, u) => `<div class="kv"><span class="k">${k}</span><span class="v">${v}<small>${u}</small></span></div>`;
    const Tc = D.cal.temps, G = D.cal.gyro, K = D.check;
    let c = tcard("#health/profile", "Temperature profile", "Cal run: chamber air and gyro die temperatures",
      `<div class="tc-foot">${kv("Range", "−40 … +85", "°C")}${kv("Plateaus", `${m.cal_setpoints.length} + ${m.check_setpoints.length}`, "")}</div>`);
    plot($(".mini", c), { mini: true, x: Tc.t_h, series: [{ label: "air", data: Tc.chamber, color: css("--ref"), width: 1 }, { label: "die", data: Tc.gyro[0], color: color(0), width: 1.4 }] });
    const sv = S.tAxis;
    S.tAxis = 2;
    c = tcard("#signals/bias", "Bias vs temperature", "Gyro Z, uncompensated: plateaus, cubic fit, truth",
      `<div class="tc-foot">${kv("Swing", (Math.max(...K.gyro.bias_raw[2]) - Math.min(...K.gyro.bias_raw[2])).toFixed(0), "°/h")}${kv("Fit", "cubic", "")}</div>`);
    plot($(".mini", c), { mini: true, x: G.bias[2].x, series: vsTSeries(G.bias[2], true) });
    c = tcard("#signals/sf", "Scale factor vs temperature", "Gyro Z from ±20/100/300 °/s rate steps",
      `<div class="tc-foot">${kv("Swing", ((Math.max(...K.gyro.sf_raw[2]) - Math.min(...K.gyro.sf_raw[2])) / 1e4).toFixed(2), "%")}${kv("Fit", "quadratic", "")}</div>`);
    plot($(".mini", c), { mini: true, x: G.sf[2].x, series: vsTSeries(G.sf[2], true) });
    S.tAxis = sv;
    const worst = (s) => Math.max(...K[s].bias_comp.flat().map(Math.abs));
    c = tcard("#noise/bias", "Check run", "Compensated gyro bias at new temperatures, spec ±" + m.spec_limits.gyro_bias_deg_per_hr + " °/h",
      `<div class="tc-foot">${kv("Gyro worst", worst("gyro").toFixed(1), "°/h")}${kv("Accel worst", worst("accel").toFixed(0), "µg")}</div>`);
    const L = m.spec_limits.gyro_bias_deg_per_hr;
    plot($(".mini", c), { mini: true, x: K.gyro.T[0], yrange: [-25, 25], series: [
      ...AXES.map((a, i) => ({ label: a, data: K.gyro.bias_comp[i], color: color(i), width: 1.2, points: true, size: 5 })),
      { label: "+", data: konst(K.gyro.T[0], L), color: css("--pass"), dash: [4, 3], width: 1 },
      { label: "−", data: konst(K.gyro.T[0], -L), color: css("--pass"), dash: [4, 3], width: 1 }] });
    const Sk = K.soak;
    c = tcard("#noise/soak", "Continuous residual", "Gyro Z, static through every ramp: raw vs compensated",
      `<div class="tc-foot">${kv("Raw span", (Math.max(...Sk.gyro_raw[2]) - Math.min(...Sk.gyro_raw[2])).toFixed(0), "°/h")}${kv("Comp. σ", Math.sqrt(Sk.gyro_comp[2].reduce((a, v) => a + v * v, 0) / Sk.gyro_comp[2].length).toFixed(1), "°/h")}</div>`);
    plot($(".mini", c), { mini: true, x: Sk.t_h, series: [{ label: "raw", data: Sk.gyro_raw[2], color: css("--ref"), points: true, size: 2 },
      { label: "comp", data: Sk.gyro_comp[2], color: color(2), points: true, size: 2 }] });
    const sc = tScoreRows(), good = sc.filter((r) => r.cls === "err-good").length;
    add(grid, `<a class="tcard" href="#noise/score"><div class="tc-head"><b>Scorecard</b>${chev}</div>
      <div class="tc-sub">Fitted thermal coefficients vs the simulation's answer key</div>
      <div class="bignum">${good}<small> / ${sc.length} within 10 %</small></div>
      <div class="tc-sub">Scale factor comes out nearly exact. Bias offset, hysteresis and dT/dt are small effects measured against bias random walk.</div></a>`);
    add(grid, `<a class="tcard" href="learn/thermal_test_guide.html"><div class="tc-head"><b>How it works</b>${chev}</div>
      <div class="tc-sub">The thermal test guide: error model, step plan, soak, regression, compensation, standards</div>
      <img class="thumb" src="learn/figures/thermal_profile.png" alt="Thermal calibration profile and hysteresis loop"></a>`);
  },

  // ---------------------------------------------------------------- health
  health(main) {
    seg(main, [["checks", "Checks"], ["profile", "Profile"], ["soak", "Soak"]], S.tHealth,
      (v) => { S.tHealth = v; history.replaceState(null, "", `#health/${v}`); rerender(); });
    if (S.tHealth === "profile") {
      seg(main, [["cal", "Cal run"], ["check", "Check run"]], S.tRun, (v) => { S.tRun = v; rerender(); }, "sm");
      const T = D[S.tRun].temps;
      chartCard(main, "Temperatures", `°C · ${S.tRun} run · chamber air and die sensors (accel dies hidden: tap to show)`,
        { x: T.t_h, xlabel: "hours", xname: "t (h)", series: tempTraces(T, true) },
        `<p>The die sits about ${D.meta.chamber ? "6" : ""} °C above the air (self-heating) and lags it with τ ≈ 10 min. Every fit uses each sensor's own die temperature, never the chamber air.</p>`);
      chartCard(main, "Die temperature rate", "°C/min · causal 60 s difference, as the firmware computes it",
        { x: T.t_h, xlabel: "hours", xname: "t (h)", series: AXES.map((a, i) => ({ label: `gyro ${a}`, data: T.rate[i], color: color(i), width: 1.2 })) },
        `<p>Ramps are ${D.meta.chamber.ramp_c_per_min} °C/min in the air; the die peaks a little lower. This rate drives the thermal-gradient (dT/dt) term. Measurements start after a ${D.meta.chamber.soak_s / 60} min soak, once it has fallen to the chamber-ripple floor (about 0.01 °C/min).</p>`);
      return;
    }
    if (S.tHealth === "soak") {
      const lim = D.meta.spec_limits.soak_rate_c_per_min, dl = D.meta.spec_limits.soak_drift_c;
      add(main, `<section class="card"><h2>Soak table</h2><div class="sub">Cal run · worst of the 6 dies: slope over the last 5 min of soak (limit ${lim} °C/min) and change during the 15 min measurement (limit ${dl} °C) · ↓ cooling, ↑ heating</div>
        <div class="table-wrap"><table><thead><tr><th>Setpoint</th><th class="num">Die X<br>(°C)</th><th class="num">Rate<br>(°C/min)</th><th class="num">Drift<br>(°C)</th></tr></thead>
        <tbody>${D.cal.plateaus.map((p) => `<tr><td>${p.approach === "down" ? "↓" : p.approach === "up" ? "↑" : "·"} ${p.setpoint_c} °C</td>
          <td class="num">${p.T_gyro[0].toFixed(1)}</td>
          <td class="num ${p.rate_at_start <= lim ? "err-good" : "err-bad"}">${p.rate_at_start.toFixed(3)}</td>
          <td class="num ${p.meas_drift <= dl ? "err-good" : "err-bad"}">${p.meas_drift.toFixed(3)}</td></tr>`).join("")}</tbody></table></div>
        ${about("<p>Self-heating puts every die about 6 °C above its chamber setpoint, so the −40 °C plateau is really −34 °C at the sensor and +85 °C is +91 °C. The approach direction matters for hysteresis: cooling and heating plateaus sit on opposite sides of the true curve. The rate is a least-squares slope over 5 min of 10 Hz data, so the sensor's 0.01 °C noise and 1/128 °C steps barely affect it; what is left is the chamber's ±0.1 °C control ripple.</p>")}</section>`);
      return;
    }
    for (const run of ["cal", "check"]) {
      const items = D.checks.filter((c) => c.run === run);
      const p = items.filter((c) => c.status === "PASS").length;
      add(main, `<div class="group-head"><span>${run === "cal" ? "Calibration run (uncompensated)" : "Check run (compensated with the cal coefficients)"}</span>
        <span style="${p < items.length ? "color:var(--warn)" : ""}">${p}/${items.length} pass</span></div>`);
      add(main, statusRows(items));
    }
    add(main, `<div class="card small muted">The uncompensated rows in the check run are <b>supposed</b> to fail: they show how far the raw sensor moves over temperature. The compensated gyro bias is a WARN because ±${D.meta.spec_limits.gyro_bias_deg_per_hr} °/h is tighter than what this sensor's own bias random walk allows over 30 hours (see Check → Bias).</div>`);
  },

  // ---------------------------------------------------------------- calibration
  signals(main) {
    seg(main, [["bias", "Bias"], ["sf", "Scale factor"], ["resid", "Residual"], ["mis", "Misalign."], ["rate", "dT/dt"]], S.tCal,
      (v) => { S.tCal = v; history.replaceState(null, "", `#signals/${v}`); rerender(); });
    const row = add(main, '<div class="seg-row"></div>');
    sensorSeg(row);
    if (["bias", "sf", "resid", "rate"].includes(S.tCal)) axisSeg(row);
    const s = S.tSensor, j = S.tAxis, Cs = D.cal[s], co = Cs.coef, u = TU[s], a = AXES[j];
    if (S.tCal === "bias") {
      const V = Cs.bias[j];
      chartCard(main, `${s} ${a} bias vs die temperature`, `${u} · blue: cooling · red: heating · line: cubic fit · dashed: truth`,
        { x: V.x, xlabel: "die temperature (°C)", xname: "T (°C)", series: vsTSeries(V) },
        `<p>Each point is one plateau: the bias from a least-squares fit of the ${D.meta.measure.positions.length}-position tumble and the ${D.meta.measure.maytag.length * D.meta.measure.rates_dps.length * 2} maytag rate steps. The cubic is in ΔT = T − 25 °C.
        It is offset from the truth by the sensor's own bias wander during the 18 h run, which the repeated 25 °C plateau only partly removes (guide §7.2).</p>`);
      const p = co.bias_poly[j];
      add(main, `<section class="card"><h2>Coefficients</h2><div class="sub">bias(T) = b₀ + b₁ΔT + b₂ΔT² + b₃ΔT³, ΔT = T − 25 °C</div><div class="table-wrap"><table>
        <thead><tr><th>Term</th><th class="num">Fitted</th><th class="num">Truth</th></tr></thead><tbody>
        ${[["b₀", 3, "", "bias_"], ["b₁", 2, "/°C", "bias_tc1_"], ["b₂", 1, "/°C²", "bias_tc2_"], ["b₃", 0, "/°C³", "bias_tc3_"]].map(([n, k, un, tk]) => {
          const key = s === "gyro" ? "deg_per_hr" : "ug", suf = { "bias_": "", "bias_tc1_": "_per_c", "bias_tc2_": "_per_c2", "bias_tc3_": "_per_c3" }[tk];
          const tr = Cs.truth_th ? Cs.truth_th[`${tk}${key}${suf}`][j] : null;
          return `<tr><td>${n} <span class="small muted">${u}${un}</span></td><td class="num">${fmt(p[k], 4)}</td><td class="num">${tr == null ? "–" : fmt(tr, 4)}</td></tr>`;
        }).join("")}</tbody></table></div></section>`);
    } else if (S.tCal === "sf") {
      const V = Cs.sf[j];
      if (!co.sf_poly_ppm[j]) {
        add(main, `<div class="card small"><b>${s} ${a} scale factor is not observable in this test.</b><p class="muted" style="margin:6px 0 0">No position puts its input on this axis.</p></div>`);
      }
      chartCard(main, `${s} ${a} scale-factor error vs die temperature`, `ppm · ${s === "gyro" ? "from ±20/100/300 °/s rate steps" : "from ±1 g static positions"} · dashed: truth`,
        { x: V.x, xlabel: "die temperature (°C)", xname: "T (°C)", series: vsTSeries(V) },
        `<p>Scale factor is the slope of output vs input. ${s === "gyro" ? "The maytag spins each gyro axis at ±20/100/300 °/s in turn: a huge signal, so it lands within a few ppm of the truth at every plateau." : "The tumble puts each accel through +1 g and −1 g. The outer table axis is horizontal, so tipping it brings even the axis along the platen normal onto gravity, all in one mounting."} Fitted as a quadratic in ΔT.</p>`);
    } else if (S.tCal === "resid") {
      const V = Cs.resid[j], h = Math.abs(co.hysteresis_half_width[j]), hs = co.hysteresis_sigma_wander;
      chartCard(main, `${s} ${a} bias − fit`, `${u} · red heating sits above, blue cooling below · lines: ±ĥ = ${h.toFixed(2)}${hs ? ` ± ${hs[j].toFixed(1)} (1σ)` : ""}${Cs.truth ? ` · truth ±${Cs.truth.hysteresis_half_width[j].toFixed(2)}` : ""}`,
        { x: V.x, xlabel: "die temperature (°C)", xname: "T (°C)", series: [...vsTSeries(V),
          { label: "+ĥ", data: konst(V.x, h), color: HEAT(), dash: [3, 3], width: 1 }, { label: "−ĥ", data: konst(V.x, -h), color: COOL(), dash: [3, 3], width: 1 }] },
        "<p>What is left after the cubic. Thermal hysteresis puts heating-approach plateaus above zero and cooling-approach plateaus below it. Every interior setpoint is visited both ways, so ĥ is half the heating-minus-cooling difference at each matched setpoint, averaged. The ± is a Monte Carlo 1σ from bias wander alone: in one down-up-down loop, heating visits are mid-run and cooling visits are at the ends, so slow wander can mimic hysteresis. Hysteresis cannot be compensated from temperature alone, so it is part of the residual floor.</p>");
    } else if (S.tCal === "mis") {
      const M = Cs.mis, keys = Object.keys(M.K);
      const o = M.T.map((v, i) => i).sort((p, q) => M.T[p] - M.T[q]), xs = o.map((i) => M.T[i]);
      const col = (k) => color(AXES.indexOf(k[0])), second = (k) => AXES.indexOf(k[1]) > AXES.indexOf(k[0]) + (k[0] === "Y" ? 0 : 0) && k !== "XY" && k !== "YX" && k !== "ZX";
      chartCard(main, `${s} misalignment per plateau`, "µrad · off-diagonal of K vs die temperature · colour = output axis · dashed: truth incl. fixture",
        { x: xs, xlabel: "die temperature (°C)", xname: "T (°C)", series: [
          ...keys.map((k) => ({ label: `K${k}`, data: nanull(o.map((i) => M.K[k][i])), color: col(k), width: second(k) ? 1 : 1.8, points: false, spanGaps: true })),
          ...(M.truth ? keys.map((k) => ({ label: `truth ${k}`, data: konst(xs, M.truth[k]), color: col(k), dash: [3, 4], width: 1, toggle: `K${k}` })) : [])] },
        `<p>Misalignment comes from mechanical placement, so it should not change with temperature. The fit uses one constant per term.${s === "accel" ? " The tumble excites every accel input, so all six terms are measured." : " The maytag excites every gyro input, so all six terms are measured."}
        The truth includes the fixture's misalignment on the table: a calibration on this fixture cannot separate the two, and doesn't need to if the IMU is used on the same mounting.</p>`);
    } else {
      const R = Cs.rate_fit[j], c = co.rate_coeff[j], t = Cs.truth ? Cs.truth.rate_coeff[j] : null;
      chartCard(main, `${s} ${a}: thermal-gradient term`, `${u} vs die dT/dt (°C/min) · fitted ${c.toFixed(2)}${t != null ? `, truth ${t}` : ""} ${u} per °C/min`,
        { x: R.x, xlabel: "die dT/dt (°C/min)", xname: "dT/dt", series: [
          { label: "10 s blocks", data: R.y, color: color(j), points: true, size: 3 },
          { label: "fit", data: R.x.map((x) => c * x), color: css("--text"), width: 2 },
          ...(t != null ? [{ label: "truth", data: R.x.map((x) => t * x), color: css("--text2"), dash: [5, 4], width: 1.2 }] : [])] },
        "<p>The IMU sits at Z up through every ramp and soak. After removing bias(T) and K(T), the residual is regressed on the die's rate of change, with one free offset per soak to absorb the hysteresis state and slow wander. dT/dt is a causal 60 s difference, the same estimator the firmware uses.</p>");
    }
  },

  // ---------------------------------------------------------------- check run
  noise(main) {
    seg(main, [["bias", "Bias"], ["sf", "Scale factor"], ["soak", "Continuous"], ["score", "Score"]], S.tChk,
      (v) => { S.tChk = v; history.replaceState(null, "", `#noise/${v}`); rerender(); });
    if (S.tChk === "score") return tscore(main);
    sensorSeg(main);
    const s = S.tSensor, K = D.check[s], u = TU[s], lim = D.meta.spec_limits;
    if (S.tChk === "bias" || S.tChk === "sf") {
      const b = S.tChk === "bias", L = b ? lim[s === "gyro" ? "gyro_bias_deg_per_hr" : "accel_bias_ug"] : lim[s === "gyro" ? "gyro_sf_ppm" : "accel_sf_ppm"];
      const raw = b ? K.bias_raw : K.sf_raw, cmp = b ? K.bias_comp : K.sf_comp, unit = b ? u : "ppm";
      const axes = AXES.map((a, i) => i).filter((i) => raw[i].some((v) => v != null));
      chartCard(main, `Uncompensated ${b ? "bias" : "scale-factor error"}`, `${unit} · check-run plateaus vs X die temperature`,
        { x: K.T[0], xlabel: "die temperature (°C)", xname: "T (°C)", series: axes.map((i) => ({ label: `${s} ${AXES[i]}`, data: raw[i], color: color(i), points: true, size: 7 })) },
        `<p>What the raw sensor does at ${K.setpoint_c.slice().sort((x, y) => x - y).join(", ")} °C: temperatures the calibration never visited, after a new power-on.</p>`);
      const fl = b && K.floor ? Math.max(...K.floor.worst_p95) : null;
      const to = b && D.check.turn_on ? D.check.turn_on[s] : null;
      chartCard(main, `Compensated ${b ? "bias" : "scale-factor error"}`, `${unit} · green: spec ±${L}${fl ? ` · gray: noise floor ±${fl.toFixed(0)} (95 % worst)` : ""}`,
        { x: K.T[0], xlabel: "die temperature (°C)", xname: "T (°C)", series: [
          ...axes.map((i) => ({ label: `${s} ${AXES[i]}`, data: cmp[i], color: color(i), points: true, size: 7 })),
          { label: "spec", data: konst(K.T[0], L), color: css("--pass"), dash: [5, 3], width: 1.2 },
          { label: "−spec", data: konst(K.T[0], -L), color: css("--pass"), dash: [5, 3], width: 1.2, toggle: "spec" },
          ...(fl ? [{ label: "noise floor", data: konst(K.T[0], fl), color: css("--ref"), dash: [2, 4], width: 1.2 },
            { label: "−floor", data: konst(K.T[0], -fl), color: css("--ref"), dash: [2, 4], width: 1.2, toggle: "noise floor" }] : [])] },
        b ? `<p>After compensation the residual is what the model cannot know: this power-on's turn-on offset${to ? ` (here ${to.map((v) => v.toFixed(s === "gyro" ? 1 : 0)).join(" / ")} ${u})` : ""}, hysteresis, and the bias random walk accumulated across the cal and check runs.
          The noise floor is a Monte Carlo of exactly that with a <i>perfect</i> thermal model. ${s === "gyro" ? `The ±${L} °/h spec sits below it, so the check is a WARN: this sensor and procedure cannot verify that spec.` : ""}</p>`
          : `<p>Scale factor is not affected by bias wander, so it compensates almost perfectly: ${Math.max(...cmp.flat().filter((v) => v != null).map(Math.abs)).toFixed(0)} ppm worst against ±${L} ppm. Misalignment residual: ${K.mis_comp_urad.toFixed(0)} µrad worst.</p>`);
      return;
    }
    const Sk = D.check.soak;
    chartCard(main, `${s}, uncompensated`, `${u} · output − ideal, parked Z up through every ramp and soak of the check run`,
      { x: Sk.t_h, xlabel: "hours", xname: "t (h)", series: AXES.map((a, i) => ({ label: `${s} ${a}`, data: Sk[`${s}_raw`][i], color: color(i), points: true, size: 3 })) });
    chartCard(main, `${s}, compensated`, `${u} · bias(T), K(T) and dT/dt applied · faint: without the dT/dt term`,
      { x: Sk.t_h, xlabel: "hours", xname: "t (h)", series: [
        ...AXES.map((a, i) => ({ label: i ? `${a} no dT/dt` : "without dT/dt", toggle: "without dT/dt", data: Sk[`${s}_comp_norate`][i], color: rgba(color(i), 0.35), points: true, size: 3, show: false })),
        ...AXES.map((a, i) => ({ label: `${s} ${a}`, data: Sk[`${s}_comp`][i], color: color(i), points: true, size: 3 }))] },
      "<p>Hundreds of °/h of thermal swing collapse to a residual of a few °/h around this power-on's turn-on offset. Tap the faint series to compare without the dT/dt term: those points bend during each ramp, when the die temperature is changing.</p>");
  },
};

function tscore(main) {
  const rows = tScoreRows();
  add(main, `<div class="card small"><b>The model recovers what the data can see.</b>
    <p style="margin:6px 0 0" class="muted">Scale factor and misalignment come from big, clean rate-step signals, so they land within a fraction of a percent.
    The bias slope is close. The bias offset, hysteresis and dT/dt coefficients are a few °/h against a sensor whose bias random walk is
    ${D.meta.gyro ? "2 °/h/√h" : ""}, so they carry tens of percent of scatter. A real lab sees the same thing.</p></div>`);
  for (const s of ["gyro", "accel"]) {
    const R = rows.filter((r) => r.sensor === s);
    add(main, `<section class="card"><h2>${s === "gyro" ? "Gyroscopes" : "Accelerometers"}</h2><div class="table-wrap"><table>
      <thead><tr><th>Term</th><th class="num">Fitted</th><th class="num">Truth</th><th class="num">Error</th></tr></thead>
      <tbody>${R.map((r) => `<tr><td>${esc(r.name)}<br><span class="small muted">${esc(r.unit)}</span></td>
        <td class="num">${fmt(r.est, 3)}</td><td class="num">${fmt(r.tru, 3)}</td>
        <td class="num ${r.cls}">${(Math.round(100 * (r.est / r.tru - 1)) || 0)}%</td></tr>`).join("")}</tbody></table></div>
      <div class="sub" style="margin-top:6px">green within 10 % (35 % for the noise-limited terms) · amber within 35 %</div></section>`);
  }
}

// ================================================================== thermal ramp test views
Object.assign(S, { rHealth: "checks", rCal: "bias" });
const isRamp = () => D && D.meta.kind === "thermal_ramp";
const RTITLES = { home: "Home", health: "Health", signals: "Cal", noise: "Compare", learn: "Learn" };
function rampBiasSeries(V, j, mini = false) {
  const z = mini ? 3 : 4;
  return [
    { label: "cooling", data: V.cool, color: COOL(), points: true, size: z },
    { label: "heating", data: V.heat, color: HEAT(), points: true, size: z },
    { label: "start hold", data: V.start, color: css("--ref"), points: true, size: z },
    ...(mini ? [] : [{ label: "left out", data: V.out, color: rgba(css("--text2"), 0.45), points: true, size: 3, show: false }]),
    { label: "ramp fit", data: V.ramp, color: color(j), width: 2, spanGaps: true },
    ...(mini ? [] : [{ label: "step cal fit", data: V.step, color: css("--text"), dash: [6, 3, 1, 3], width: 1.2, spanGaps: true }]),
    ...(V.truth ? [{ label: "truth", data: V.truth, color: css("--text2"), dash: [5, 4], width: 1.2, spanGaps: true }] : [])];
}
const pm = (v, sd, d) => v == null ? "–" : v.toFixed(d) + (sd != null ? ` <span class="small muted">±${sd.toFixed(d)}</span>` : "");

const RVIEWS = {
  home(main) {
    const m = D.meta, C = D.checks;
    const nPass = C.filter((c) => c.status === "PASS").length, nWarn = C.filter((c) => c.status === "WARN").length;
    const hero = add(main, `<div class="hero">
      <a class="status" href="#health/checks"><div class="big">${nPass}/${C.length}</div>
        <div class="txt">Checks passed${nWarn ? ` · ${nWarn} warnings` : ""}<span>Ramp fit, terms, model vs step cal and truth, check run with both coefficient sets</span></div>${chev}</a>
      <div class="hero-sub">Thermal ramp test: the chamber ramps 25 → −40 → +85 → 25 °C at 1 °C/min while the IMU cycles six static tumble positions, ${(m.duration_s / 3600).toFixed(1)} h in total.
      The same check run as the step test (${(m.check_s / 3600).toFixed(1)} h) scores both calibrations. The step calibration took ${(m.step_cal_s / 3600).toFixed(1)} h.</div></div>`);
    hero.querySelector(".status").style.cssText = "background:transparent;border:1px solid var(--warn);color:var(--warn)";
    const grid = add(main, '<div class="tgrid"></div>');
    const tcard = (href, title, sub, foot = "") => add(grid, `<a class="tcard" href="${href}">
      <div class="tc-head"><b>${title}</b>${chev}</div><div class="tc-sub">${sub}</div><div class="mini"></div>${foot}</a>`);
    const kv = (k, v, u) => `<div class="kv"><span class="k">${k}</span><span class="v">${v}<small>${u}</small></span></div>`;
    const T = D.temps;
    let c = tcard("#health/profile", "Temperature profile", "Chamber air and gyro die temperatures",
      `<div class="tc-foot">${kv("Ramp", "1", "°C/min")}${kv("Die lag", m.lag.max_lag_c.toFixed(0), "°C")}</div>`);
    plot($(".mini", c), { mini: true, x: T.t_h, series: [{ label: "air", data: T.chamber, color: css("--ref"), width: 1 }, { label: "die", data: T.gyro[0], color: color(0), width: 1.4 }] });
    const V = D.cal.gyro.axes[2];
    c = tcard("#signals/bias", "Bias vs temperature", "Gyro Z: one point per 60 s static window, cubic fit",
      `<div class="tc-foot">${kv("Points", m.n_rows, "")}${kv("Fit rms", D.cal.gyro.terms.ramp.rms[2].toFixed(1), "°/h")}</div>`);
    plot($(".mini", c), { mini: true, x: V.x, series: rampBiasSeries(V, 2, true) });
    const K = D.compare.gyro, L = m.spec_limits.gyro_bias_deg_per_hr;
    const worst = (s, n) => Math.max(...D.compare[s][n].bias.flat().map(Math.abs));
    c = tcard("#noise", "Ramp vs steps", "Check run gyro X, compensated with each calibration",
      `<div class="tc-foot">${kv("Ramp worst", worst("gyro", "ramp").toFixed(1), "°/h")}${kv("Steps worst", worst("gyro", "step").toFixed(1), "°/h")}</div>`);
    plot($(".mini", c), { mini: true, x: K.T[0], yrange: [-25, 25], series: [
      { label: "ramp", data: K.ramp.bias[0], color: color(0), width: 1.2, points: true, size: 5 },
      { label: "step", data: K.step.bias[0], color: css("--text2"), width: 1, dash: [4, 3], points: true, size: 4 },
      { label: "+", data: konst(K.T[0], L), color: css("--pass"), dash: [4, 3], width: 1 },
      { label: "−", data: konst(K.T[0], -L), color: css("--pass"), dash: [4, 3], width: 1 }] });
    add(grid, `<a class="tcard" href="#noise"><div class="tc-head"><b>Cost</b>${chev}</div>
      <div class="tc-sub">Chamber time for the calibration run</div>
      <div class="bignum">${(m.duration_s / 3600).toFixed(1)}<small> h ramp vs ${(m.step_cal_s / 3600).toFixed(1)} h steps</small></div>
      <div class="tc-sub">The ramp gets the same bias model in a quarter of the time. It cannot give gyro scale factor or misalignment: a static IMU only sees Earth rate.</div></a>`);
    add(grid, `<a class="tcard" href="learn/thermal_test_guide.html#13-the-thermal-ramp-test"><div class="tc-head"><b>How it works</b>${chev}</div>
      <div class="tc-sub">The ramp section of the thermal guide: one global regression, dT/dt vs hysteresis, what a ramp cannot see</div>
      <img class="thumb" src="learn/figures/thermal_ramp_profile.png" alt="Ramp test profile"></a>`);
  },

  health(main) {
    seg(main, [["checks", "Checks"], ["profile", "Profile"]], S.rHealth,
      (v) => { S.rHealth = v; history.replaceState(null, "", `#health/${v}`); rerender(); });
    const m = D.meta;
    if (S.rHealth === "profile") {
      const T = D.temps;
      chartCard(main, "Temperatures", "°C · chamber air and gyro die sensors",
        { x: T.t_h, xlabel: "hours", xname: "t (h)", series: tempTraces(T) },
        "<p>The chamber never stops. It ramps at 1 °C/min and dwells for an hour at each extreme, so the die catches up and the dT/dt term decays to zero while the hysteresis state holds. The table cycles the six tumble positions (each case axis up and down), 60 s each, the whole time.</p>");
      chartCard(main, "Die temperature rate", "°C/min · causal 60 s difference",
        { x: T.t_h, xlabel: "hours", xname: "t (h)", series: AXES.map((a, i) => ({ label: `gyro ${a}`, data: T.rate[i], color: color(i), width: 1.2 })) },
        `<p>On the ramps the die settles at the chamber rate after a few time constants. That is the only excitation the dT/dt coefficient gets. The regressors for dT/dt and hysteresis are correlated (r = ${m.rate_hyst_corr.toFixed(2)}): both flip sign with the ramp direction. The dwells, where dT/dt goes to zero but the hysteresis state does not, are what separate them.</p>`);
      const Lg = D.lag;
      chartCard(main, "Die lag behind the chamber", `°C · gyro X die − air − ${m.lag.self_heating_c.toFixed(1)} °C self-heating · gray: left out of the fit`,
        { x: Lg.t_h, xlabel: "hours", xname: "t (h)", series: [{ label: "used", data: Lg.lag, color: color(0), points: true, size: 3 },
          { label: "left out", data: Lg.lag_out, color: css("--text2"), points: true, size: 3 }] },
        `<p>At 1 °C/min the die runs ${m.lag.max_lag_c.toFixed(0)} °C behind the air (τ ≈ 10 min). That is why every fit uses the die's own temperature sensor. Windows within ${m.excl_c} °C of a reversal are left out (${m.n_out} of ${m.n_rows}), because the hysteresis is still switching there.</p>`);
      return;
    }
    add(main, statusRows(D.checks));
    add(main, `<div class="card small muted">The gyro bias WARN on the check run is the same as in the step test: ±${m.spec_limits.gyro_bias_deg_per_hr} °/h is tighter than this sensor's bias random walk allows. The gyro scale-factor WARN is by design: a static test cannot see gyro scale factor, so the ramp borrows it from the step cal. Every accel term, Y included, comes from the ramp itself.</div>`);
  },

  signals(main) {
    seg(main, [["bias", "Bias"], ["resid", "Residual"], ["terms", "Terms"]], S.rCal,
      (v) => { S.rCal = v; history.replaceState(null, "", `#signals/${v}`); rerender(); });
    const row = add(main, '<div class="seg-row"></div>');
    sensorSeg(row);
    if (S.rCal !== "terms") axisSeg(row);
    const s = S.tSensor, j = S.tAxis, Cs = D.cal[s], u = TU[s], a = AXES[j];
    if (S.rCal === "bias") {
      const V = Cs.axes[j], vt = Cs.vs_truth;
      chartCard(main, `${s} ${a} bias vs die temperature`, `${u} · blue: cooling · red: heating · line: ramp fit · dash-dot: step cal fit · dashed: truth`,
        { x: V.x, xlabel: "die temperature (°C)", xname: "T (°C)", series: rampBiasSeries(V, j) },
        `<p>Each point is one 60 s static window. The fitted dT/dt, hysteresis and slow drift${s === "accel" ? ", plus the scale factor and misalignment from the ±1 g positions," : ""} have been removed, so what is left is the bias as a function of temperature.
        There are ${D.meta.n_rows} windows instead of 17 plateaus, spread continuously over the range.${vt && vt.ramp ? ` Largest error of the curve's shape against the truth: ramp ${vt.ramp.shape[j].toFixed(s === "gyro" ? 1 : 0)} ${u}, steps ${vt.step.shape[j].toFixed(s === "gyro" ? 1 : 0)} ${u}.` : ""}</p>`);
    } else if (S.rCal === "resid") {
      const V = Cs.axes[j];
      chartCard(main, `${s} ${a} fit residual`, `${u} vs time · rms ${Cs.terms.ramp.rms[j].toFixed(1)} · gray: left out near reversals`,
        { x: D.lag.t_h, xlabel: "hours", xname: "t (h)", series: [{ label: "used", data: V.resid, color: color(j), points: true, size: 3 },
          { label: "left out", data: V.resid_out, color: css("--text2"), points: true, size: 3 }] },
        "<p>What the model leaves: white noise averaged over 60 s, bias wander, and the hysteresis switching right after each reversal (the gray points, which sit off zero because the model's ±h step is still only partly true there).</p>");
    } else {
      const t = Cs.terms, R = t.ramp, P = t.step, X = t.truth || {};
      const d = s === "gyro" ? 1 : 0;
      const tbl = (name, k, sdk, dd) => AXES.map((ax, i) => `<tr><td>${ax} ${name}</td><td class="num">${pm(R[k][i], R[sdk] ? R[sdk][i] : null, dd)}</td>
        <td class="num">${P[k][i].toFixed(dd)}</td><td class="num">${X[k] ? (+X[k][i]).toFixed(dd) : "–"}</td></tr>`).join("");
      add(main, `<section class="card"><h2>${s === "gyro" ? "Gyroscopes" : "Accelerometers"}: ramp vs steps</h2><div class="sub">± = 1σ from bias wander (Monte Carlo through the same fit)</div>
        <div class="table-wrap"><table><thead><tr><th>Term</th><th class="num">Ramp</th><th class="num">Steps</th><th class="num">Truth</th></tr></thead><tbody>
        ${tbl(`bias @25 °C (${u})`, "b25", "b25_sd", d)}${tbl(`bias slope (${u}/°C)`, "tc1", "tc1_sd", d + 1)}
        ${tbl(`dT/dt (${u} per °C/min)`, "rate", "rate_sd", d)}${tbl(`hysteresis ± (${u})`, "hyst", "hyst_sd", d)}</tbody></table></div>
        ${about(`<p>Bias offset, slope, dT/dt and hysteresis all come from the same ${D.meta.n_rows} windows in one least-squares fit. The ±1σ is what bias wander alone would scatter them by.
        ${s === "gyro" ? "Gyro scale factor and misalignment are not in this table: a static IMU sees only Earth rate (15 °/h), about 10⁻⁵ of the ±300 °/s steps. The ramp coefficient file borrows them from the step calibration." : "Accel scale factor and misalignment for all three axes come from the six ±1 g positions, like the step test."}</p>`)}</section>`);
      if (s === "accel" && t.sf) {
        add(main, `<section class="card"><h2>Accel scale factor</h2><div class="sub">ppm at 25 °C / ppm per °C / ppm per °C²</div><div class="table-wrap"><table>
          <thead><tr><th>Axis</th><th class="num">Ramp</th><th class="num">Steps</th><th class="num">Truth</th></tr></thead><tbody>
          ${[0, 1, 2].map((i) => `<tr><td>${AXES[i]}</td>${["ramp", "step", "truth"].map((n) => `<td class="num">${t.sf[n] && t.sf[n][i] ? [2, 1, 0].map((k) => t.sf[n][i][k].toFixed(k === 0 ? 2 : 1)).join(" / ") : "–"}</td>`).join("")}</tr>`).join("")}
          </tbody></table></div></section>`);
      }
    }
  },

  noise(main) {
    const row = add(main, '<div class="seg-row"></div>');
    sensorSeg(row);
    axisSeg(row);
    const s = S.tSensor, j = S.tAxis, K = D.compare[s], u = TU[s];
    const L = D.meta.spec_limits[s === "gyro" ? "gyro_bias_deg_per_hr" : "accel_bias_ug"];
    const fr = K.ramp.floor ? K.ramp.floor.worst_p95[j] : null, fs = K.step.floor ? K.step.floor.worst_p95[j] : null;
    const to = D.compare.turn_on ? D.compare.turn_on[s] : null;
    chartCard(main, `Check run, ${s} ${AXES[j]}: compensated bias`, `${u} · solid: ramp coefficients · dashed: step coefficients · green: spec ±${L}`,
      { x: K.T[j], xlabel: "die temperature (°C)", xname: "T (°C)", series: [
        { label: "ramp cal", data: K.ramp.bias[j], color: color(j), width: 1.4, points: true, size: 7 },
        { label: "step cal", data: K.step.bias[j], color: css("--text2"), width: 1.2, dash: [5, 3], points: true, size: 6 },
        { label: "spec", data: konst(K.T[j], L), color: css("--pass"), dash: [5, 3], width: 1.2 },
        { label: "−spec", data: konst(K.T[j], -L), color: css("--pass"), dash: [5, 3], width: 1.2, toggle: "spec" },
        ...(to ? [{ label: "turn-on offset", data: konst(K.T[j], to[j]), color: css("--ref"), dash: [2, 3], width: 1 }] : [])] },
      `<p>The same ${(D.meta.check_s / 3600).toFixed(1)} h check run, at temperatures neither calibration visited, compensated twice. The two sets of points differ mostly by a constant: each calibration absorbed a different amount of bias wander into its offset.
      Noise floor (95 % worst, Monte Carlo with a perfect thermal model): ramp ±${fr ? fr.toFixed(0) : "–"}, steps ±${fs ? fs.toFixed(0) : "–"} ${u}. The ramp's floor is lower because its calibration is shorter, so less random walk builds up inside it.</p>`);
    const w = (n, i) => Math.max(...K[n].bias[i].map(Math.abs));
    const ws = (n, i) => Math.max(...K[n].sf[i].filter((v) => v != null).map(Math.abs));
    add(main, `<section class="card"><h2>Worst compensated residual</h2><div class="sub">${s} · check run · spec ±${L} ${u}${s === "gyro" ? ` and ±${D.meta.spec_limits.gyro_sf_ppm} ppm` : ` and ±${D.meta.spec_limits.accel_sf_ppm} ppm`}</div>
      <div class="table-wrap"><table><thead><tr><th>Axis</th><th class="num">Bias<br>ramp</th><th class="num">Bias<br>steps</th><th class="num">SF ppm<br>ramp</th><th class="num">SF ppm<br>steps</th></tr></thead><tbody>
      ${AXES.map((a, i) => K.ramp.sf[i].every((v) => v == null) ? `<tr><td>${a}</td><td class="num">${w("ramp", i).toFixed(s === "gyro" ? 1 : 0)}</td><td class="num">${w("step", i).toFixed(s === "gyro" ? 1 : 0)}</td><td class="num">–</td><td class="num">–</td></tr>`
        : `<tr><td>${a}</td><td class="num">${w("ramp", i).toFixed(s === "gyro" ? 1 : 0)}</td><td class="num">${w("step", i).toFixed(s === "gyro" ? 1 : 0)}</td>
        <td class="num">${ws("ramp", i).toFixed(0)}</td><td class="num">${ws("step", i).toFixed(0)}</td></tr>`).join("")}</tbody></table></div>
      ${about(s === "gyro" ? "<p>The gyro scale factor matches exactly because the ramp coefficient file uses the step calibration's gyro scale factor and misalignment: a static ramp cannot measure them. A ramp-only program needs a separate room-temperature rate test, or accepts the scale factor's temperature slope as uncalibrated.</p>" : "<p>Accel scale factor comes from the ±1 g positions in both tests, so both calibrations compensate it to a similar level.</p>")}</section>`);
  },
};
