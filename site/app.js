/* IMU Noise Lab — renders site/data/results.json (built by tools/build_site.py) with uPlot. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const AXES = ["X", "Y", "Z"];
let DATA = null;
let charts = [];
let signalSel = "gyro_X";

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");

fetch("data/results.json")
  .then((r) => r.json())
  .then((d) => { DATA = d; route(); })
  .catch(() => { $("#app").innerHTML = '<p class="loading">Could not load results.json.</p>'; });

window.addEventListener("hashchange", route);
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", route);

// ------------------------------------------------------------------ helpers
const seriesColor = (i) => css(["--s1", "--s2", "--s3"][i]);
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
// Log axes get a tick at every 1..9 × 10^n: label only the decades.
function tickLabel(x, log, d) {
  if (x == null) return "";
  if (!log) return fmt(x, d);
  const e = Math.log10(x);
  return Math.abs(e - Math.round(e)) < 1e-6 ? fmt(x, d) : "";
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
function mean(a) { let s = 0, n = 0; for (const v of a) if (v != null) { s += v; n++; } return s / n; }

/**
 * Line chart with optional bands, log axes, shaded x-range and reference lines.
 * series: [{label, data, color, width, dash, band: "hi"|"lo", key}]
 */
function chart(el, cfg) {
  const text2 = css("--text2"), grid = css("--grid"), axis = css("--axis");
  const sers = cfg.series;
  const data = [cfg.x, ...sers.map((s) => s.data)];
  const bands = [];
  sers.forEach((s, i) => {
    if (s.band === "hi") {
      const lo = sers.findIndex((t) => t.band === "lo" && t.key === s.key);
      bands.push({ series: [i + 1, lo + 1], fill: rgba(s.color, s.alpha ?? 0.28) });
    }
  });
  const axisCommon = { stroke: text2, grid: { stroke: grid, width: 1 }, ticks: { stroke: axis, width: 1, size: 4 },
    font: "12px system-ui, sans-serif", labelFont: "12px system-ui, sans-serif" };
  const opts = {
    width: el.clientWidth || 600,
    height: cfg.height || 260,
    title: cfg.title,
    scales: {
      x: { time: false, distr: cfg.logx ? 3 : 1, log: 10 },
      y: { distr: cfg.logy ? 3 : 1, log: 10, ...(cfg.yrange ? { range: cfg.yrange } : {}) },
    },
    axes: [
      { ...axisCommon, label: cfg.xlabel, values: (u, v) => v.map((x) => tickLabel(x, cfg.logx, 3)) },
      { ...axisCommon, label: cfg.ylabel, size: 62, values: (u, v) => v.map((x) => tickLabel(x, cfg.logy, 4)) },
    ],
    series: [
      { label: cfg.xlabel, value: (u, v) => fmt(v) },
      ...sers.map((s) => ({
        label: s.label, stroke: s.band ? rgba(s.color, 0.0) : s.color, width: s.band ? 0 : (s.width ?? 1.6),
        dash: s.dash, points: { show: false }, show: s.show !== false,
        value: (u, v) => (v == null ? "–" : fmt(v)),
      })),
    ],
    bands,
    legend: { live: true },
    cursor: { drag: { x: true, y: false }, points: { size: 6 } },
    hooks: {
      drawClear: [(u) => {
        if (!cfg.shadeX) return;
        const [a, b] = cfg.shadeX;
        const x0 = u.valToPos(a, "x", true), x1 = u.valToPos(b, "x", true);
        u.ctx.save();
        u.ctx.fillStyle = rgba(css("--warn"), 0.1);
        u.ctx.fillRect(x0, u.bbox.top, x1 - x0, u.bbox.height);
        u.ctx.restore();
      }],
    },
  };
  const u = new uPlot(opts, data, el);
  // legend marker for bands
  sers.forEach((s, i) => {
    if (s.band) {
      const m = u.root.querySelectorAll(".u-legend .u-series")[i + 1]?.querySelector(".u-marker");
      if (m) { m.style.background = rgba(s.color, 0.35); m.style.borderColor = "transparent"; }
    }
  });
  const ro = new ResizeObserver(() => u.setSize({ width: el.clientWidth, height: cfg.height || 260 }));
  ro.observe(el);
  charts.push({ u, ro });
  return u;
}

function card(html) {
  const d = document.createElement("section");
  d.className = "card";
  d.innerHTML = html;
  $("#app").appendChild(d);
  return d;
}
function chartCard(title, note, cfg) {
  const c = card(`<h2>${title}</h2>${note ? `<p>${note}</p>` : ""}<div class="chart"></div>`);
  chart($(".chart", c), cfg);
  return c;
}
const HINT = '<div class="charthint">Hover or touch for values · drag to zoom · double-click to reset · tap a legend item to hide it</div>';

// ------------------------------------------------------------------ router
function route() {
  if (!DATA) return;
  const tab = (location.hash || "#overview").slice(1) || "overview";
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab));
  charts.forEach(({ u, ro }) => { ro.disconnect(); u.destroy(); });
  charts = [];
  $("#app").innerHTML = "";
  (VIEWS[tab] || VIEWS.overview)();
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ views
const VIEWS = {
  overview() {
    const m = DATA.meta, R = DATA.results, H = DATA.health;
    const pick = (sensor, term) => R.filter((r) => r.sensor === sensor && r.term === term).map((r) => fmt(r.estimate, 3)).join(" · ");
    const nPass = H.checks.filter((c) => c.status === "PASS").length;
    const el = m.gyro.elements || [];
    $("#app").insertAdjacentHTML("beforeend", `
      <h1>A 6-hour static noise test of a simulated MEMS IMU</h1>
      <p class="lede">A 3-axis gyro and 3-axis accelerometer sampled at ${m.fs} Hz for ${(m.duration_s / 3600).toFixed(0)} h,
      parked on a 2-axis rate table in a 25 °C chamber. This app walks through how the data is checked and how the noise
      is characterized: Allan deviation, PSD and the IEEE noise terms. The answer key lets every estimate be scored.</p>
      <div class="tiles">
        <div class="tile"><div class="k">Health checks</div><div class="v" style="color:var(--pass)">${nPass}/${H.checks.length}<span class="u">PASS</span></div><div class="s">counters, timing, temperatures, |f| = g …</div></div>
        <div class="tile"><div class="k">Gyro ARW (X · Y · Z)</div><div class="v" style="font-size:19px">${pick("gyro", "N")}</div><div class="s">deg/√h</div></div>
        <div class="tile"><div class="k">Gyro bias instability</div><div class="v" style="font-size:19px">${pick("gyro", "B")}</div><div class="s">deg/h (Allan floor)</div></div>
        <div class="tile"><div class="k">Accel VRW (X · Y · Z)</div><div class="v" style="font-size:19px">${pick("accel", "N")}</div><div class="s">m/s/√h</div></div>
        <div class="tile"><div class="k">Accel bias instability</div><div class="v" style="font-size:19px">${pick("accel", "B")}</div><div class="s">µg (Allan floor)</div></div>
        <div class="tile"><div class="k">Record</div><div class="v">${(m.duration_s / 3600).toFixed(0)}<span class="u">h</span></div><div class="s">${(m.duration_s * m.fs / 1e6).toFixed(1)} M samples per channel</div></div>
      </div>`);
    card(`<h2>The gyro triad: two in-plane gyros + one out-of-plane gyro</h2>
      <p>Three separate single-axis MEMS chips, all mounted flat on one board. The two IPGs are the same design
      (one rotated 90°); the OPG is a separate design so that no chip has to stand on its edge.</p>
      <div class="arch">${el.map((e, i) => `<div class="chipbox"><div class="t"><span class="swatch" style="background:${seriesColor(i)}"></span> ${e.axis} — ${e.type}</div>
        <div class="small muted">${esc(e.note || "")}</div></div>`).join("")}</div>
      <img class="figure" src="learn/figures/gyro_axes.png" alt="Axes of the in-plane and out-of-plane gyros: input axis, drive axis, output axis">`);
    card(`<h2>How to read this app</h2>
      <ol class="small">
        <li><a href="#health">Health</a>: is the data trustworthy? Counters, timing, temperatures, supply, and physics checks (|f| equals local g).</li>
        <li><a href="#signals">Signals</a>: the raw 1 kHz output of each channel, with a triangular moving average showing what hides under the noise.</li>
        <li><a href="#spectrum">Spectrum</a>: where in frequency the noise lives (white, flicker, random walk, tones).</li>
        <li><a href="#allan">Allan</a>: noise vs. averaging time, the standard way to read ARW, bias instability and rate random walk.</li>
        <li><a href="#results">Results</a>: the estimated noise parameters scored against the simulation's answer key.</li>
        <li><a href="#learn">Learn</a>: the full explanations: procedure, math, units, conventions, and how MEMS gyros work.</li>
      </ol>`);
    card(`<h2>Test setup</h2><table><tbody>
      <tr><td>Scenario</td><td>${esc(m.scenario)}</td></tr>
      <tr><td>Description</td><td class="small">${esc(m.description)}</td></tr>
      <tr><td>Site</td><td>latitude ${m.site.latitude_deg}°, height ${m.site.height_m} m, g = ${m.site.gravity_m_s2.toFixed(5)} m/s²</td></tr>
      <tr><td>Rate table</td><td>${esc(m.table.type)}; outer axis ${esc(m.table.outer_axis)}; zero heading ${m.table.zero_heading_deg}°</td></tr>
      <tr><td>Streams</td><td>IMU 1000 Hz · housekeeping 10 Hz · table truth 100 Hz · one shared clock</td></tr>
      </tbody></table>`);
  },

  health() {
    const H = DATA.health;
    $("#app").insertAdjacentHTML("beforeend", `<h1>Health &amp; sanity checks</h1>
      <p class="lede">Checks run on the IMU downlink stream before any performance number is computed. If these fail,
      nothing downstream can be trusted.</p>`);
    card(`<h2>Checks</h2><ul class="checks">${H.checks.map((c) => `<li><span class="ic ${c.status === "PASS" ? "pass" : "warn"}">${c.status === "PASS" ? "✓" : "!"}</span>
      <span><b>${esc(c.check)}</b> <span class="${c.status === "PASS" ? "pass" : "warn"} small">${c.status}</span><br><span class="d">${esc(c.detail)}</span></span></li>`).join("")}</ul>`);
    $("#app").insertAdjacentHTML("beforeend", HINT);
    const T = H.timing;
    chartCard("Sample interval", "Min and max time between consecutive IMU samples in each display bin. A gap or jitter would show as a spike.", {
      x: T.t, xlabel: "time since power-on (h)", ylabel: "Δt (ms)", height: 200, yrange: [T.nominal_ms * 0.9, T.nominal_ms * 1.1],
      series: [{ label: "nominal", data: T.t.map(() => T.nominal_ms), color: css("--ref"), dash: [6, 4], width: 1 },
        { label: "max per bin", data: T.dt_hi, color: seriesColor(0) }, { label: "min per bin", data: T.dt_lo, color: seriesColor(1), dash: [4, 3] }],
    });
    chartCard("Status flags", "1 = flagged. IMU status word non-zero, or the rate table not in position.", {
      x: T.t, xlabel: "time since power-on (h)", ylabel: "flag", height: 180, yrange: [-0.1, 1.1],
      series: [{ label: "IMU status ≠ 0", data: T.status, color: seriesColor(1) },
        { label: "table not in position", data: interp(T.table_t, T.table_not_inpos, T.t), color: seriesColor(2), dash: [5, 3] }],
    });
    const tp = H.temps, env = H.env;
    const keys = Object.keys(tp).filter((k) => k !== "t");
    chartCard("Temperatures", "One die temperature per gyro and accelerometer, plus board, chamber air and lab ambient. The IMU self-heats by about 8 °C in the first hour.", {
      x: tp.t, xlabel: "time since power-on (h)", ylabel: "°C", height: 300,
      series: [
        ...keys.map((k) => {
          const i = AXES.indexOf(k.split(" ")[1]?.[0]);
          return { label: k, data: tp[k], color: k === "board" ? css("--ref") : seriesColor(Math.max(0, i)), dash: k.startsWith("accel") ? [2, 3] : k === "board" ? [8, 3, 2, 3] : undefined, width: 1.4 };
        }),
        { label: "chamber air", data: interp(env.t, env.chamber, tp.t), color: css("--text2"), width: 1.4 },
        { label: "lab ambient", data: interp(env.t, env.ambient, tp.t), color: css("--ref"), dash: [6, 4], width: 1.2 },
      ],
    });
    const rt = H.rates;
    const rk = Object.keys(rt).filter((k) => k !== "t");
    chartCard("Temperature rate of change",
      `60 s triangular smoothing. Dashed lines: ±${H.rate_limit} °C/min stability limit. Shaded: warm-up, which ends at ${(H.t_stable_s / 60).toFixed(0)} min.`, {
        x: rt.t, xlabel: "time since power-on (h)", ylabel: "°C/min", height: 240, yrange: [-0.25, 0.6], shadeX: [0, H.t_stable_s / 3600],
        series: [...rk.map((k) => ({ label: k, data: rt[k], color: seriesColor(Math.max(0, AXES.indexOf(k.split(" ")[1][0]))), dash: k.startsWith("accel") ? [2, 3] : undefined, width: 1.3 })),
          { label: "+limit", data: rt.t.map(() => H.rate_limit), color: css("--ref"), dash: [6, 4], width: 1 },
          { label: "−limit", data: rt.t.map(() => -H.rate_limit), color: css("--ref"), dash: [6, 4], width: 1 }],
      });
    const S = H.supply;
    chartCard("IMU supply voltage", "Min–max per bin, with a 60 s triangular moving average.", {
      x: S.t, xlabel: "time since power-on (h)", ylabel: "V", height: 200,
      series: [{ label: "max", data: S.hi, color: seriesColor(0), band: "hi", key: "v" }, { label: "min", data: S.lo, color: seriesColor(0), band: "lo", key: "v" },
        { label: "60 s TMA", data: S.tma, color: seriesColor(0) }],
    });
    const N = H.norms;
    chartCard("|f| − local g", "The magnitude of specific force doesn't depend on how the IMU is mounted. A static IMU must read local gravity, so this checks the accelerometers before any frame math. (10 s means)", {
      x: N.t, xlabel: "time since power-on (h)", ylabel: "µg", height: 220,
      series: [{ label: "|f̄| − g", data: N.fnorm_minus_g_ug, color: seriesColor(0), width: 1.2 },
        { label: "zero", data: N.t.map(() => 0), color: css("--ref"), dash: [6, 4], width: 1 }],
    });
    chartCard("|ω| vs. Earth rate", "A static gyro triad must read about Earth rate. With MEMS biases the match is rough, but a units error would be off by orders of magnitude.", {
      x: N.t, xlabel: "time since power-on (h)", ylabel: "deg/h", height: 220,
      series: [{ label: "|ω̄| (10 s)", data: N.wnorm_dph, color: seriesColor(0), width: 1 },
        { label: "10 min TMA", data: N.wnorm_tma_dph, color: seriesColor(1), width: 2 },
        { label: "Earth rate", data: N.t.map(() => N.earth_rate_dph), color: css("--ref"), dash: [6, 4], width: 1.2 }],
    });
    const E = H.encoder;
    chartCard("Rate table: encoder position − command", "Min–max per bin for each table axis. The truth used for the IMU-frame transform is only as good as this.", {
      x: E.t, xlabel: "time since power-on (h)", ylabel: "arcsec", height: 200,
      series: [{ label: "outer max", data: E.outer_hi, color: seriesColor(0), band: "hi", key: "o" }, { label: "outer min", data: E.outer_lo, color: seriesColor(0), band: "lo", key: "o" },
        { label: "inner max", data: E.inner_hi, color: seriesColor(1), width: 1 }, { label: "inner min", data: E.inner_lo, color: seriesColor(1), width: 1 }],
    });
  },

  signals() {
    const R = DATA.raw;
    $("#app").insertAdjacentHTML("beforeend", `<h1>Raw signals</h1>
      <p class="lede">The raw 1 kHz output (Earth rate + gravity + bias + noise; nothing subtracted), drawn as a min–max
      envelope, with a ${R.tma_s} s <b>triangular moving average</b> on top. That's a ${R.tma_s / 2} s boxcar applied twice: its
      sidelobes are −26.5 dB instead of −13.3 dB, so the average doesn't ring.</p>
      <div class="chips" role="group" aria-label="channel">${R.channels.map((c) => {
        const i = AXES.indexOf(c.id.slice(-1));
        return `<button class="chip" data-ch="${c.id}" aria-pressed="${c.id === signalSel}"><span class="swatch" style="background:${seriesColor(i)}"></span>${c.sensor} ${esc(c.label)}</button>`;
      }).join("")}</div>${HINT}<div id="sig"></div>`);
    document.querySelectorAll(".chip[data-ch]").forEach((b) => b.addEventListener("click", () => {
      signalSel = b.dataset.ch;
      document.querySelectorAll(".chip[data-ch]").forEach((x) => x.setAttribute("aria-pressed", x.dataset.ch === signalSel));
      drawSignal();
    }));
    drawSignal();
  },

  spectrum() {
    $("#app").insertAdjacentHTML("beforeend", `<h1>Power spectral density</h1>
      <p class="lede">Welch's method (Hann windows, ~1000 s segments, 50 % overlap), averaged into log-spaced bins.
      It's one-sided, so the flat white-noise level sits at √2·N. Shapes: <b>flat</b> = white noise · <b>rising as 1/√f</b> = flicker (bias instability) ·
      <b>rising as 1/f</b> = random walk · <b>a sharp line</b> = a tone, such as a beat between the two IPG chips. Dashed lines: the simulation's true noise model.</p>${HINT}`);
    const grid = document.createElement("div");
    grid.className = "grid2";
    $("#app").appendChild(grid);
    for (const sensor of ["gyro", "accel"]) {
      const ch = DATA.psd.channels.filter((c) => c.sensor === sensor);
      const c = document.createElement("section");
      c.className = "card";
      c.innerHTML = `<h2>${sensor === "gyro" ? "Gyroscopes" : "Accelerometers"}</h2><div class="chart"></div>`;
      grid.appendChild(c);
      chart($(".chart", c), {
        x: ch[0].f, xlabel: "frequency (Hz)", ylabel: ch[0].unit, logx: true, logy: true, height: 340,
        series: ch.flatMap((s, i) => [{ label: `${s.label} measured`, data: s.asd, color: seriesColor(i), width: 1.8 },
          ...(s.model ? [{ label: `${s.label} truth`, data: s.model, color: seriesColor(i), dash: [6, 4], width: 1 }] : [])]),
      });
    }
  },

  allan() {
    $("#app").insertAdjacentHTML("beforeend", `<h1>Allan deviation</h1>
      <p class="lede">Noise vs. averaging time τ. Each noise type is a straight line: <b>slope −½</b> = white noise
      (read N at τ = 1 s) · <b>flat floor</b> = bias instability (floor = 0.664 B) · <b>slope +½</b> = rate random walk
      (read K at τ = 3 s). Dashed: the true model. The fitted model is hidden by default; tap it in the legend to show it.
      The last decade has few independent samples, so it wiggles.</p>${HINT}`);
    const grid = document.createElement("div");
    grid.className = "grid2";
    $("#app").appendChild(grid);
    for (const sensor of ["gyro", "accel"]) {
      const ch = DATA.adev.channels.filter((c) => c.sensor === sensor);
      const c = document.createElement("section");
      c.className = "card";
      c.innerHTML = `<h2>${sensor === "gyro" ? "Gyroscopes" : "Accelerometers"} (${ch[0].unit})</h2><div class="chart"></div>`;
      grid.appendChild(c);
      chart($(".chart", c), {
        x: ch[0].tau, xlabel: "averaging time τ (s)", ylabel: ch[0].unit, logx: true, logy: true, height: 360,
        series: ch.flatMap((s, i) => [{ label: `${s.label} measured`, data: s.adev, color: seriesColor(i), width: 2 },
          ...(s.model ? [{ label: `${s.label} truth`, data: s.model, color: seriesColor(i), dash: [6, 4], width: 1 }] : []),
          { label: `${s.label} fit`, data: s.fit, color: seriesColor(i), dash: [2, 3], width: 1.2, show: false }]),
      });
    }
  },

  results() {
    $("#app").insertAdjacentHTML("beforeend", `<h1>Results vs. answer key</h1>
      <p class="lede">Estimated noise parameters against the values the simulation actually injected.
      White noise and bias instability are recovered well. Two rows are <i>expected</i> to miss, and why is the lesson:</p>`);
    card(`<ul class="small" style="margin:0;padding-left:18px">
      <li><b>Rate random walk</b> only rises above the bias-instability floor at τ ≳ 1 h. Six hours holds too few independent
      samples there. Estimating it needs 24–72 h of data.</li>
      <li><b>Mean residual</b> isn't the sensor bias. In one static position it also absorbs fixture misalignment × g
      (0.5 mrad ≈ 490 µg on a horizontal accelerometer), and the bias wanders through flicker and random walk.
      A multi-position test separates them.</li></ul>`);
    for (const sensor of ["gyro", "accel"]) {
      const rows = DATA.results.filter((r) => r.sensor === sensor);
      const cls = (e) => e == null ? "" : Math.abs(e) < 10 ? "err-good" : Math.abs(e) < 35 ? "err-ok" : "err-bad";
      const SHORT = { bias: "Mean residual", N: sensor === "gyro" ? "ARW (white)" : "VRW (white)", B: "Bias instability", K: "Rate random walk" };
      const icon = (e) => e == null ? "" : Math.abs(e) < 10 ? "✓ " : Math.abs(e) < 35 ? "~ " : "✗ ";
      card(`<h2>${sensor === "gyro" ? "Gyroscopes" : "Accelerometers"}</h2><div class="table-wrap"><table>
        <thead><tr><th>Axis</th><th>Term</th><th class="num">Est.</th><th class="num">Truth</th><th class="num">Error</th></tr></thead>
        <tbody>${rows.map((r) => `<tr><td>${esc(r.label.split(" ")[0])}</td><td>${esc(SHORT[r.term])}<br><span class="small muted">${esc(r.unit)}</span></td><td class="num">${fmt(r.estimate, 3)}</td>
          <td class="num">${fmt(r.truth)}</td><td class="num ${cls(r.err_pct)}">${icon(r.err_pct)}${r.err_pct == null ? "–" : (Math.round(r.err_pct) || 0) + "%"}</td></tr>`).join("")}</tbody>
        </table></div><p class="small muted">✓ within 10 % · ~ within 35 % · ✗ outside. Error = (estimate − truth) / truth.</p>`);
    }
  },

  learn() {
    $("#app").insertAdjacentHTML("beforeend", `<h1>Learn</h1>
      <p class="lede">The full explanations behind this app. Both work offline once opened.</p>
      <div class="grid2">
        <a class="card learn-card" href="learn/noise_test_guide.html"><h2>The static noise test</h2>
          <p>Test procedure and why each step matters; units from first principles (°/√h, µg/√Hz, the √2 trap);
          Allan variance math; every noise term with its physics, formula and the many names it goes by; how to read
          these plots; best practices; IEEE references.</p></a>
        <a class="card learn-card" href="learn/mems_gyro_primer.html"><h2>MEMS gyroscope primer</h2>
          <p>Input, drive and output axes; the vibrating proof mass and its suspension; comb drives and sense combs;
          Coriolis equations of motion; mode-split vs. mode-matched; readout and demodulation; where every error comes from;
          IPG vs. OPG.</p></a>
      </div>`);
    card(`<h2>Figures</h2><div class="grid2">
      <img class="figure" src="learn/figures/combs.png" alt="Comb drive and differential sense comb">
      <img class="figure" src="learn/figures/sense_response.png" alt="Sense mode response, mode-split vs mode-matched"></div>`);
  },
};

function drawSignal() {
  charts.forEach(({ u, ro }) => { ro.disconnect(); u.destroy(); });
  charts = [];
  const host = $("#sig");
  host.innerHTML = "";
  const c = DATA.raw.channels.find((x) => x.id === signalSel);
  const i = AXES.indexOf(c.id.slice(-1));
  const col = seriesColor(i), text = css("--text");
  const mu = mean(c.tma);
  const yr = [mu - 6 * c.raw_std, mu + 6 * c.raw_std];
  const add = (title, note, cfg) => {
    const s = document.createElement("section");
    s.className = "card";
    s.innerHTML = `<h2>${title}</h2>${note ? `<p>${note}</p>` : ""}<div class="chart"></div>`;
    host.appendChild(s);
    chart($(".chart", s), cfg);
  };
  add(`${c.sensor} ${esc(c.label)}: full record`, `Raw σ per sample = ${fmt(c.raw_std, 3)} ${c.unit}. That's the white noise at 1 kHz (N·√f<sub>s</sub>).`, {
    x: c.t, xlabel: "time since power-on (h)", ylabel: c.unit, height: 280, yrange: yr,
    series: [{ label: "raw max", data: c.hi, color: col, band: "hi", key: "r", alpha: 0.3 }, { label: "raw min", data: c.lo, color: col, band: "lo", key: "r" },
      { label: `${DATA.raw.tma_s} s TMA`, data: c.tma, color: text, width: 1.6 }],
  });
  add("Triangular moving average only (zoomed)", `TMA σ = ${fmt(c.tma_std, 3)} ${c.unit}. The slow wander under the noise is flicker (bias instability) plus random walk. The offset is Earth rate or gravity plus bias.`, {
    x: c.t, xlabel: "time since power-on (h)", ylabel: c.unit, height: 240,
    series: [{ label: `${DATA.raw.tma_s} s TMA`, data: c.tma, color: col, width: 1.6 }],
  });
  add(`2 s of raw samples at t = ${c.zoom_at_h.toFixed(1)} h`, "Every second sample shown. The neutral line is the triangular moving average.", {
    x: c.zt, xlabel: "seconds", ylabel: c.unit, height: 240, yrange: yr,
    series: [{ label: "raw", data: c.zraw, color: col, width: 0.8 }, { label: "TMA", data: c.ztma, color: text, width: 1.8 }],
  });
}
