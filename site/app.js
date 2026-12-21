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
}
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
      dash: s.dash, points: { show: false }, show: s.show !== false,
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
  const toggles = cfg.toggles ?? entries.map((e) => {
    const s = sers[e.idx[0] - 1];
    return { name: e.label, color: e.color, style: s.band ? "box" : s.dash ? (s.dash[0] <= 2 ? "dot" : "dash") : "line" };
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
  if (sub && tab === "health") S.health = sub;
  if (sub && tab === "noise") S.noise = sub;
  S.tab = tab;
  render();
}

function render(keep = false) {
  const tab = S.tab, main = $("#app");
  const changed = tab !== lastTab;
  const y = scrollY;
  live.forEach(({ u, ro }) => { ro.disconnect(); u.destroy(); });
  live = [];
  $("#title").textContent = TITLES[tab];
  document.querySelectorAll(".tabbar a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab));
  main.innerHTML = "";
  if (changed) { main.style.animation = "none"; void main.offsetWidth; main.style.animation = ""; }
  VIEWS[tab](main);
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
    add(main, `<div class="list">
      <a class="row" href="learn/noise_test_guide.html"><span class="ic blue">${book}</span><span class="body"><div class="t">The static noise test</div>
        <div class="d">Procedure, units (°/√h, the √2 trap), Allan variance math, every noise term and its other names, IEEE references</div></span>${chev}</a>
      <a class="row" href="learn/mems_gyro_primer.html"><span class="ic orange">${gyro}</span><span class="body"><div class="t">MEMS gyroscope primer</div>
        <div class="d">Input, drive and output axes; the proof mass; comb drives; Coriolis equations; error sources; IPG vs. OPG</div></span>${chev}</a>
    </div>`);
    add(main, '<div class="section-label">The gyro triad</div>');
    const el = D.meta.gyro.elements || [];
    add(main, `<div class="list">${el.map((e, i) => `<div class="row"><span class="ic ${["blue", "orange", "green"][i]}">${e.axis}</span>
      <span class="body"><div class="t">${e.axis} axis: ${e.type} (chip ${esc(e.chip || "")})</div><div class="d">${esc(e.note || "")}</div></span></div>`).join("")}</div>`);
    add(main, '<div class="section-label">Figures</div>');
    add(main, `<div class="card"><img class="figure" src="learn/figures/gyro_axes.png" alt="Axes of the in-plane and out-of-plane gyros"></div>`);
    add(main, `<div class="grid2"><div class="card"><img class="figure" src="learn/figures/combs.png" alt="Comb drive and differential sense comb"></div>
      <div class="card"><img class="figure" src="learn/figures/sense_response.png" alt="Sense-mode response: mode-split vs mode-matched"></div></div>`);
    const m = D.meta;
    add(main, '<div class="section-label">About this app</div>');
    add(main, `<div class="card small muted">
      <p style="margin-top:0">This is a demonstration built from <b>simulated</b> data. No real sensor was measured. The simulation injects known
      noise (the answer key), so every estimate can be scored.</p>
      <p>Scenario <b>${esc(m.scenario)}</b>: ${esc(m.description)}</p>
      <p>Site latitude ${m.site.latitude_deg}°, g = ${m.site.gravity_m_s2.toFixed(5)} m/s². ${esc(m.table.type)} rate table, zero heading ${m.table.zero_heading_deg}°.
      Streams: IMU 1000 Hz, housekeeping 10 Hz, table truth 100 Hz.</p>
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
  if (DS.index.length > 1) compareRuns(add(main, '<section class="card"><h2>Run length</h2><div class="sub">Loading…</div></section>'));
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
  const sets = await Promise.all(DS.index.map(async (d) => ({ d, data: await loadDS(d.id) })));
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
