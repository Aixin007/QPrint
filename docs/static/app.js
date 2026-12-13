// QPrint Lab front end. No framework, just fetch + a bit of DOM work.

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = { status: null, labels: {} };

const FEATURE_TEXT = {
  readout0: (q) => `Reads 1 when set to 0, qubit ${q}`,
  readout1: (q) => `Reads 0 when set to 1, qubit ${q}`,
  echo: (q) => `Leftover flips after 16 X gates, qubit ${q}`,
  entangler: (q) => `Leftover flips after 8 CZ gates, qubit ${q}`,
  bell01_odd: () => "Broken Bell pair, qubits 0 and 1",
  bell23_odd: () => "Broken Bell pair, qubits 2 and 3",
  ghz_fidelity: () => "GHZ state fidelity (higher is cleaner)",
  ghz_odd: () => "GHZ results with odd parity",
  random_hellinger: () => "Random circuit: Hellinger distance from ideal",
  random_tvd: () => "Random circuit: total variation distance from ideal",
};

function describeFeature(name) {
  const m = name.match(/^(readout0|readout1|echo|entangler)_q(\d)$/);
  if (m) return FEATURE_TEXT[m[1]](m[2]);
  return FEATURE_TEXT[name] ? FEATURE_TEXT[name]() : name;
}

const pct = (v, digits = 1) => `${(v * 100).toFixed(digits)}%`;

async function api(path, body) {
  if (window.QPRINT_STATIC) return staticApi(path, body);   // GitHub Pages build
  const res = await fetch(path, body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : undefined);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

// ---------- colour helpers ----------

const JADE = [47, 191, 138];
const LIME = [195, 240, 107];

function bandColour(i, n = 20) {
  const t = i / (n - 1);
  const c = JADE.map((a, k) => Math.round(a + (LIME[k] - a) * t));
  return `rgb(${c.join(",")})`;
}

// ---------- tooltip ----------

const tip = $("#tooltip");

function showTip(evt, html) {
  tip.innerHTML = html;
  tip.hidden = false;
  const pad = 14;
  let x = evt.clientX + pad;
  let y = evt.clientY + pad;
  const r = tip.getBoundingClientRect();
  if (x + r.width > innerWidth - 8) x = evt.clientX - r.width - pad;
  if (y + r.height > innerHeight - 8) y = evt.clientY - r.height - pad;
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}

const hideTip = () => { tip.hidden = true; };

// ---------- spectrum ----------

function renderSpectrum(el, spectrum, values, { scan = false } = {}) {
  const features = state.status.features;
  el.innerHTML = "";
  spectrum.forEach((v, i) => {
    const band = document.createElement("div");
    band.className = "band";
    band.style.setProperty("--c", bandColour(i));
    band.style.setProperty("--o", (0.07 + 0.93 * v).toFixed(3));
    band.style.setProperty("--i", i);
    band.addEventListener("mousemove", (e) =>
      showTip(e, `<b>${describeFeature(features[i])}</b><span>${values ? pct(values[i]) : ""}</span>`));
    band.addEventListener("mouseleave", hideTip);
    el.appendChild(band);
  });
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", "Noise spectrum");
  if (scan) {
    el.classList.remove("scan");
    void el.offsetWidth; // restart the animation
    el.classList.add("scan");
  }
}

function renderAxis(el) {
  const { features, groups } = state.status;
  el.innerHTML = "<span></span>";
  const row = document.createElement("div");
  row.className = "axis-groups";
  for (const [name, members] of Object.entries(groups)) {
    const first = features.indexOf(members[0]);
    const cell = document.createElement("div");
    cell.className = "axis-group";
    cell.style.gridColumn = `${first + 1} / span ${members.length}`;
    cell.textContent = name;
    cell.title = name;
    row.appendChild(cell);
  }
  el.appendChild(row);
}

// ---------- status + navigation ----------

function updateStatusLine() {
  const s = state.status;
  const line = $("#model-status");
  if (!s.enrolled) {
    line.textContent = "No machines enrolled yet";
    return;
  }
  const n = s.report.labels.length;
  line.innerHTML = `<strong>${n} machines</strong> enrolled, <strong>${pct(s.report.accuracy)}</strong> held-out accuracy`;
}

function fillSelect(sel, devices, chosen) {
  sel.innerHTML = devices.map((d) => `<option value="${d.id}">${d.label}</option>`).join("");
  if (chosen) sel.value = chosen;
}

async function loadStatus() {
  state.status = await api("/api/status");
  state.status.devices.forEach((d) => { state.labels[d.id] = d.label; });
  updateStatusLine();

  const devices = state.status.devices;
  fillSelect($("#claimed"), devices, "fez");
  fillSelect($("#actual"), devices, "fez");
  fillSelect($("#drift-device"), devices.filter((d) => d.id !== "simulator"), "fez");

  if (state.status.report) renderEnrolResult(state.status.report);
}

const loaded = {};

// The opening screen: shown on first visit (no #step in the address) and
// from the QPrint mark in the top bar.
const INTRO_PRINT = [0.07, 0.07, 0.1, 0.57, 0.07, 0.07, 0.1, 0.6, 0.16, 0.38,
  0.23, 0.24, 0.12, 0.08, 0.14, 0.66, 0.16, 0.37, 0.32, 0.31];   // IBM Fez, enrolled

function showIntro(on) {
  $("#intro").hidden = !on;
  document.body.classList.toggle("at-intro", on);
  const strip = $("#intro-print");
  if (on && !strip.childElementCount) {
    strip.innerHTML = INTRO_PRINT.map((v, i) =>
      `<span style="--i:${i};--o:${(0.25 + 0.75 * v / 0.66).toFixed(2)};background:${bandColour(i)}"></span>`).join("");
  }
}

async function show(view) {
  if (!view || view === "home") return showIntro(true);
  showIntro(false);
  if (!$(`#view-${view}`)) view = state.status.enrolled ? "fingerprints" : "enrol";

  $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  $$(".rail a").forEach((a) => {
    if (a.dataset.view === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });

  const section = $(`#view-${view}`);
  const gated = $(".needs-model", section);
  const empty = $("#empty");
  if (gated) {
    gated.hidden = !state.status.enrolled;
    if (!state.status.enrolled) {
      section.appendChild(empty);
      empty.hidden = false;
      return;
    }
  }
  empty.hidden = true;

  if (view === "fingerprints" && !loaded.fingerprints) await loadFingerprints();
  if (view === "real") await loadReal();
}

window.addEventListener("hashchange", () => show(location.hash.slice(1)));

// ---------- 1. enrol ----------

function renderEnrolResult(report) {
  $("#enrol-result").hidden = false;
  $("#acc-value").textContent = pct(report.accuracy);
  $("#acc-sub").textContent =
    `${report.fingerprints ?? "–"} fingerprints from ${report.epochs ?? "–"} calibration cycles`;

  const labels = report.labels;
  const grid = $("#confusion");
  grid.style.gridTemplateColumns = `7rem repeat(${labels.length}, minmax(0, 1fr))`;
  const short = (id) => state.labels[id]?.replace("IBM ", "").replace("Noiseless simulator", "Simulator") ?? id;

  let html = `<div></div>` + labels.map((l) => `<div class="head col-head">${short(l)}</div>`).join("");
  report.confusion.forEach((row, i) => {
    const total = row.reduce((a, b) => a + b, 0) || 1;
    html += `<div class="head row-head">${short(labels[i])}</div>`;
    row.forEach((v, j) => {
      const share = v / total;
      const colour = i === j ? `rgba(47,191,138,${0.12 + 0.78 * share})`
        : v ? `rgba(255,92,138,${0.25 + 0.75 * share})` : "rgba(29,74,61,.35)";
      html += `<div class="cell" style="background:${colour}" title="${state.labels[labels[i]]} named as ${state.labels[labels[j]]}: ${v}">${v || ""}</div>`;
    });
  });
  grid.innerHTML = html;
}

if (window.QPRINT_STATIC) {
  // The online version shows the saved enrolment; training runs in the full app.
  const form = $("#enrol-form");
  const note = document.createElement("p");
  note.className = "note";
  note.innerHTML = 'This online version shows a saved enrolment (8 cycles, 5 runs each, 6% wobble). '
    + 'To enrol again, run the lab locally or open the '
    + '<a href="https://colab.research.google.com/github/Aixin007/QPrint/blob/main/notebooks/QPrint.ipynb">Colab notebook</a>.';
  form.replaceWith(note);
}

$("#enrol-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const body = {
    epochs: Number(f.get("epochs")),
    runs_per_epoch: Number(f.get("runs_per_epoch")),
    jitter: Number(f.get("jitter")) / 100,
  };

  const btn = $("#enrol-btn");
  const err = $("#enrol-error");
  err.hidden = true;
  btn.disabled = true;
  btn.textContent = "Enrolling…";
  $("#enrol-progress").hidden = false;

  try {
    await api("/api/enrol", body);
    await pollEnrol();
    loaded.fingerprints = false;
    await loadStatus();
    btn.textContent = "Enrol again";
  } catch (ex) {
    err.textContent = ex.message;
    err.hidden = false;
    btn.textContent = "Enrol machines";
  } finally {
    btn.disabled = false;
    $("#enrol-progress").hidden = true;
  }
});

async function pollEnrol() {
  for (;;) {
    const { job } = await api("/api/status");
    $("#enrol-fill").style.width = pct(job.fraction, 0);
    $("#enrol-step").textContent = job.device === "evaluating"
      ? "Testing accuracy on unseen calibration cycles…"
      : job.device ? `Probing ${state.labels[job.device]}…` : "Starting…";
    if (job.error) throw new Error(`Enrolment failed: ${job.error}`);
    if (!job.running) return;
    await new Promise((r) => setTimeout(r, 600));
  }
}

// ---------- 2. fingerprints ----------

async function loadFingerprints() {
  const { devices } = await api("/api/fingerprints");
  const list = $("#spectra");
  list.innerHTML = "";
  devices.forEach((d) => {
    const row = document.createElement("div");
    row.className = "spectrum-row";
    const note = d.id === "simulator" ? "a perfect machine" : "simulated twin";
    row.innerHTML = `<div class="spectrum-name">${d.label}<small>${note}</small></div><div class="spectrum"></div>`;
    list.appendChild(row);
    renderSpectrum($(".spectrum", row), d.spectrum, d.values, { scan: true });
  });
  renderAxis($("#axis"));
  loaded.fingerprints = true;
}

// ---------- 3. verify ----------

const driftInput = $('#verify-form input[name="drift"]');
driftInput.addEventListener("input", () => { $("#drift-out").textContent = `${Number(driftInput.value).toFixed(1)}×`; });

const VERDICT_TEXT = {
  verified: "Verified",
  drifted: "Drifted",
  mismatch: "Mismatch",
};

$("#verify-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  const btn = $("#verify-btn");
  btn.disabled = true;
  btn.textContent = "Running probes…";
  try {
    const res = await api("/api/verify", {
      claimed: f.get("claimed"),
      actual: f.get("actual"),
      drift: Number(f.get("drift")),
    });
    renderVerdict(res);
  } catch (ex) {
    alertInline(ex.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "Run probes";
  }
});

function alertInline(message) {
  let p = $("#verify-error");
  if (!p) {
    p = document.createElement("p");
    p.id = "verify-error";
    p.className = "error";
    $("#verify-form").after(p);
  }
  p.textContent = message;
}

function renderVerdict({ verdict: v, run, reference, deviation }) {
  $("#verify-error")?.remove();
  $("#verdict").hidden = false;

  const word = $("#verdict-word");
  word.textContent = VERDICT_TEXT[v.status];
  word.className = `verdict-word ${v.status}`;

  const claimed = state.labels[v.claimed];
  const predicted = state.labels[v.predicted];
  $("#verdict-line").textContent = {
    verified: `The results match ${claimed}, and it was in normal health.`,
    drifted: `The results match ${claimed}, but it was noisier than usual. Treat these results with care.`,
    mismatch: `The provider said ${claimed}, but the results look like ${predicted}.`,
  }[v.status];

  const arc = $("#gauge-fill");
  const length = arc.getTotalLength();
  arc.style.strokeDasharray = length;
  arc.style.strokeDashoffset = length * (1 - v.trust / 100);
  arc.style.stroke = v.trust >= 70 ? "var(--ok)" : v.trust >= 40 ? "var(--warn)" : "var(--alert)";
  $("#trust-value").textContent = Math.round(v.trust);

  $("#verdict-facts").innerHTML = `
    <dt>Most likely machine</dt><dd>${predicted}</dd>
    <dt>Model confidence</dt><dd>${pct(v.confidence, 0)}</dd>
    <dt>Drift score</dt><dd>${v.drift.toFixed(2)} (limit ${v.drift_limit.toFixed(2)})</dd>`;

  $("#ref-label").textContent = `${reference.label}, enrolled`;
  renderSpectrum($("#ref-spectrum"), reference.spectrum, null);
  renderSpectrum($("#run-spectrum"), run.spectrum, run.values, { scan: true });

  const ticks = $("#ticks");
  const features = state.status.features;
  ticks.innerHTML = "";
  deviation.forEach((z, i) => {
    const t = document.createElement("div");
    // grey within normal wobble, increasingly pink beyond two standard deviations
    t.className = z > 2 ? "tick off" : "tick";
    t.style.setProperty("--o", Math.min(1, 0.35 + (z - 2) / 6).toFixed(2));
    t.addEventListener("mousemove", (e) =>
      showTip(e, `<b>${describeFeature(features[i])}</b><span>${z.toFixed(1)} standard deviations from the enrolled value</span>`));
    t.addEventListener("mouseleave", hideTip);
    ticks.appendChild(t);
  });
  renderAxis($("#verify-axis"));

  const probs = Object.entries(v.probabilities).sort((a, b) => b[1] - a[1]);
  $("#probs").innerHTML = probs.map(([id, p], i) => `
    <li class="${i === 0 ? "top" : ""} ${id === v.claimed ? "claimed" : ""}">
      <span>${state.labels[id]}${id === v.claimed ? " (claimed)" : ""}</span>
      <span class="bar"><span style="width:${(p * 100).toFixed(1)}%"></span></span>
      <span class="pct">${pct(p, 0)}</span>
    </li>`).join("");
}

// ---------- 5. real hardware ----------

const shortTime = (ts) => ts.replace("T", " ").slice(0, 16);

async function loadReal() {
  let data;
  try {
    data = await api("/api/real");
  } catch (ex) {
    $("#real-body").hidden = true;
    $("#real-empty").hidden = false;
    $("#real-empty").innerHTML = `<p class="error">Could not load the real-hardware results: ${ex.message}.</p>
      <p>If you just updated the project, stop the server with Ctrl + C and start it again.</p>`;
    return;
  }
  $("#real-empty").hidden = data.has_runs;
  $("#real-body").hidden = !data.has_runs;
  if (!data.has_runs) return;

  const ev = data.evaluation;
  $("#real-score").textContent = ev && ev.total ? `${ev.correct} / ${ev.total}` : "–";
  $("#real-machines").textContent = data.machines.length;
  $("#real-jobs").textContent = ev ? ev.jobs.length : data.machines.reduce((a, m) => a + m.jobs, 0);

  const list = $("#real-spectra");
  list.innerHTML = "";
  data.machines.forEach((m) => {
    const row = document.createElement("div");
    row.className = "spectrum-row";
    const jobs = m.jobs === 1 ? "1 job" : `${m.jobs} jobs`;
    const prints = m.fingerprints === 1 ? "1 fingerprint" : `${m.fingerprints} fingerprints`;
    row.innerHTML = `<div class="spectrum-name">${m.label}<small>${prints}, ${jobs}</small></div><div class="spectrum"></div>`;
    list.appendChild(row);
    renderSpectrum($(".spectrum", row), m.spectrum, m.values, { scan: true });
  });
  renderAxis($("#real-axis"));

  const jobRows = (ev ? ev.jobs : []).map((j) => {
    const result = !j.tested
      ? `<span class="muted">Not tested yet: only job for this machine</span>`
      : j.correct === j.fingerprints
        ? `<span class="ok">${j.correct} of ${j.fingerprints} named ${j.label}</span>`
        : `<span class="miss">${j.correct} of ${j.fingerprints} correct</span>`;
    return `<tr><td>${j.label}</td><td>${j.job_id.slice(0, 8)}…</td><td>${shortTime(j.timestamp)}</td><td>${result}</td></tr>`;
  });
  $("#real-jobs-table tbody").innerHTML = jobRows.join("");

  const cd = data.cross_day;
  $("#real-crossday").hidden = !cd;
  if (cd) {
    const trained = cd.train_days.length === 1 ? cd.train_days[0] : `${cd.train_days.slice(0, -1).join(", ")} and ${cd.train_days[cd.train_days.length - 1]}`;
    $("#real-crossday-note").textContent =
      `Trained on runs from ${trained}, then tested on ${cd.test_day}, after IBM had recalibrated the chips. ${cd.correct} of ${cd.total} fingerprints recognised. A machine enrolled with too few fingerprints is harder to recognise once its noise moves.`;
    $("#real-crossday-table tbody").innerHTML = cd.machines.map((m) => {
      const cls = m.correct === m.total ? "ok" : "miss";
      const days = m.enrolled_days === 1 ? "1 day" : `${m.enrolled_days} days`;
      const prints = (m.enrolled_with === 1 ? "1 fingerprint" : `${m.enrolled_with} fingerprints`) + ` over ${days}`;
      return `<tr><td>${m.label}</td><td>${prints}</td><td class="${cls}">${m.correct} of ${m.total}</td></tr>`;
    }).join("");
  }

  $("#real-twins").hidden = !data.twins.length;
  $("#real-twins-table tbody").innerHTML = data.twins.map((t) => `
    <tr>
      <td>${t.label}</td>
      <td class="${t.drift > t.limit ? "miss" : "ok"}">${t.drift.toFixed(1)}</td>
      <td>${t.limit.toFixed(1)}</td>
      <td>${t.guess_label}${t.twin_recognised ? ` (right ${Math.round(t.twin_recognised * 100)}%)` : ""}</td>
    </tr>`).join("");
}

// ---------- 4. drift ----------

function lineChart(el, points, { yMax, limit, colour, format, xLabel, yLabel }) {
  const W = 460, H = 240, L = 44, R = 12, T = 12, B = 40;
  const xs = points.map((p) => p.x);
  const x0 = Math.min(...xs), x1 = Math.max(...xs);
  const X = (x) => L + ((x - x0) / (x1 - x0)) * (W - L - R);
  const Y = (y) => T + (1 - y / yMax) * (H - T - B);

  const step = yMax >= 100 ? 25 : Math.max(1, Math.ceil(yMax / 5));
  const yTicks = [];
  for (let t = 0; t <= yMax + 1e-9; t += step) yTicks.push(t);
  const xTicks = points.filter((_, i) => i % 2 === 0).map((p) => p.x);

  let svg = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${yLabel} by ${xLabel}">`;
  yTicks.forEach((t) => {
    svg += `<line class="gridline" x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}"/>`;
    svg += `<text x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${format(t)}</text>`;
  });
  xTicks.forEach((t) => {
    svg += `<text x="${X(t)}" y="${H - B + 18}" text-anchor="middle">${t.toFixed(1)}×</text>`;
  });
  svg += `<text x="${(L + W - R) / 2}" y="${H - 4}" text-anchor="middle">${xLabel}</text>`;

  if (limit != null) {
    svg += `<line class="limit" x1="${L}" x2="${W - R}" y1="${Y(limit)}" y2="${Y(limit)}"/>`;
    svg += `<text x="${W - R}" y="${Y(limit) - 6}" text-anchor="end" style="fill:var(--alert)">limit</text>`;
  }

  const d = points.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)} ${Y(Math.min(p.y, yMax)).toFixed(1)}`).join(" ");
  svg += `<path class="line" d="${d}" stroke="${colour}"/>`;
  points.forEach((p) => {
    const over = limit != null && p.y > limit;
    svg += `<circle class="dot" cx="${X(p.x)}" cy="${Y(Math.min(p.y, yMax))}" r="4" fill="${over ? "var(--alert)" : colour}"><title>${p.x.toFixed(1)}×: ${format(p.y)}</title></circle>`;
  });
  el.innerHTML = svg + "</svg>";
}

$("#drift-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#drift-btn");
  btn.disabled = true;
  btn.textContent = "Measuring…";
  try {
    const { curve } = await api("/api/drift", { device: new FormData(e.target).get("device") });
    $("#drift-charts").hidden = false;
    const maxDrift = Math.ceil(Math.max(...curve.map((c) => c.drift), curve[0].limit) * 1.1);
    lineChart($("#chart-drift"), curve.map((c) => ({ x: c.level, y: c.drift })), {
      yMax: maxDrift, limit: curve[0].limit, colour: "var(--jade)",
      format: (v) => v.toFixed(1), xLabel: "error rates vs. normal", yLabel: "Drift score",
    });
    lineChart($("#chart-trust"), curve.map((c) => ({ x: c.level, y: c.trust })), {
      yMax: 100, colour: "var(--lime)",
      format: (v) => Math.round(v), xLabel: "error rates vs. normal", yLabel: "Trust",
    });
  } catch (ex) {
    $("#drift-charts").hidden = true;
    $("#drift-form").insertAdjacentHTML("afterend", `<p class="error">${ex.message}</p>`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Measure drift";
  }
});

// ---------- start ----------

(async function start() {
  try {
    await loadStatus();
  } catch (ex) {
    $("#model-status").textContent = "Cannot reach the QPrint server. Is it running?";
    if (!location.hash.slice(1)) showIntro(true);
    return;
  }
  show(location.hash.slice(1));
})();
