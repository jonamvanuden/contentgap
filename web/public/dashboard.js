// contentgap dashboard: 1 Live -> 2 Topics -> 3 Analysis -> 4 Plan.
// Same data as the galaxy view (galaxy.html): WebSocket messages {type: "state"|"pipeline", data}.

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-US"));
const compact = (n) => (n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n));
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

let state = null;        // Bluesky run (live/state.json)
let pipeline = null;     // gap analysis (live/pipeline.json)
let step = "live";
let stepPinned = false;  // user clicked a step -> don't auto-switch until something new happens
const selected = new Set();
const MAX_PICK = 3;
let categoryFilter = null;
const openRows = new Set();

const RUNNING = ["starting", "demand", "classifying", "advising"];
const pipelineRunning = () => pipeline && RUNNING.includes(pipeline.phase) && Date.now() / 1000 - (pipeline.updated_at || 0) < 600;
const listening = () => state && ["listening", "labeling"].includes(state.phase) && Date.now() / 1000 - state.updated_at < 30;

// ---------- steps ----------

function setStep(s, pinned = false) {
  step = s;
  stepPinned = pinned;
  document.querySelectorAll(".steps button").forEach((b) => b.classList.toggle("active", b.dataset.step === s));
  for (const id of ["live", "topics", "analysis", "plan"]) $("step-" + id).hidden = id !== s;
}
document.querySelectorAll(".steps button").forEach((b) =>
  b.addEventListener("click", () => !b.disabled && setStep(b.dataset.step, true)));

function enableSteps() {
  const btn = (s) => document.querySelector(`[data-step="${s}"]`);
  btn("topics").disabled = !state?.topics;
  btn("analysis").disabled = !pipeline;
  btn("plan").disabled = !pipeline?.advice;
}

// ---------- top bar ----------

function renderStatus() {
  const el = $("status");
  if (listening()) { el.className = "pill run"; el.textContent = state.phase === "labeling" ? "Labeling topics" : `Listening · ${Math.round(state.left)}s`; }
  else if (pipelineRunning()) { el.className = "pill run"; el.textContent = "Analyzing gaps"; }
  else if (state?.phase === "done") { el.className = "pill ok"; el.textContent = "Run ready"; }
  else { el.className = "pill"; el.textContent = "Idle"; }
  const busy = listening() || pipelineRunning();
  $("run-new").disabled = $("run-load").disabled = busy;
}

function showError(msg) {
  $("bar-error").textContent = msg;
  $("bar-error").hidden = !msg;
}

async function loadRuns() {
  const r = await fetch("/api/runs").then((x) => x.json()).catch(() => null);
  if (!r) return;
  $("run-history").innerHTML = `<option value="">History (${r.runs.length})</option>` + r.runs.map((run) => {
    const d = run.id.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d).*/, "$3.$2. $4:$5");
    return `<option value="${run.id}" ${run.id === r.current ? "selected" : ""}>${d} · ${run.lang} · ${run.topics} topics · ${esc(run.top.join(", "))}</option>`;
  }).join("");
}

$("run-new").addEventListener("click", async () => {
  showError("");
  const res = await post("/api/listen", { seconds: Number($("run-seconds").value), lang: state?.lang || "en" });
  if (!res.ok) return showError((await res.json().catch(() => ({}))).error || `Error ${res.status}`);
  selected.clear();
  setStep("live");
});

$("run-load").addEventListener("click", async () => {
  const id = $("run-history").value;
  if (!id) return;
  showError("");
  const res = await post("/api/runs/load", { id });
  if (!res.ok) return showError((await res.json().catch(() => ({}))).error || `Error ${res.status}`);
  selected.clear();
  categoryFilter = null;
  setStep("topics");
});

// ---------- 1 live ----------

function moveCell(m) {
  if (m === "new") return `<span class="new">new</span>`;
  if (m > 0) return `<span class="up">▲${m}</span>`;
  if (m < 0) return `<span class="down">▼${-m}</span>`;
  return `<span class="muted">–</span>`;
}

function renderLive(s) {
  $("live-empty").hidden = Boolean(s);
  if (!s) return;
  $("k-posts").textContent = fmt(s.posts);
  $("k-rate").textContent = s.rate_history?.length ? Math.round(s.rate_history.at(-1)) : fmt(s.posts_per_sec);
  $("k-authors").textContent = fmt(s.authors);
  $("k-phrases").textContent = fmt(s.phrases);
  $("k-left").textContent = listening() ? Math.round(s.left) + "s" : "–";
  $("progress").style.width = Math.min(100, (s.elapsed / s.seconds) * 100) + "%";
  $("window").textContent = `last ${s.window_seconds}s`;

  const v = s.rate_history || [];
  const max = Math.max(1, ...v);
  $("spark-line").setAttribute("points", v.map((x, i) => `${(i / Math.max(1, v.length - 1)) * 200},${31 - (x / max) * 29}`).join(" "));

  $("rising").innerHTML = (s.rising || []).slice(0, 12).map((r) =>
    `<tr><td>${esc(r.phrase)}</td><td class="r up">+${r.gained}</td></tr>`).join("")
    || `<tr><td colspan="2" class="muted">–</td></tr>`;
  $("top").innerHTML = (s.top || []).slice(0, 15).map((t) =>
    `<tr><td class="r muted">${t.rank}</td><td>${moveCell(t.move)}</td><td>${esc(t.phrase)}</td><td class="r">${t.people}</td></tr>`).join("")
    || `<tr><td colspan="4" class="muted">–</td></tr>`;
}

// ---------- 2 topics ----------

function renderTopics(s) {
  const topics = s?.topics || [];
  const cats = [...new Set(topics.map((t) => t.category || "other"))].sort();
  $("filters").innerHTML = [`<button class="chip ${categoryFilter ? "" : "on"}" data-cat="">All ${topics.length}</button>`]
    .concat(cats.map((c) => {
      const n = topics.filter((t) => (t.category || "other") === c).length;
      return `<button class="chip ${categoryFilter === c ? "on" : ""}" data-cat="${esc(c)}">${esc(c.replace("_", " "))} ${n}</button>`;
    })).join("");
  $("topics-meta").textContent = s?.posts ? `${fmt(s.posts)} posts · ${s.seconds}s · ${s.lang}` : "";

  const maxPeople = Math.max(1, ...topics.map((t) => t.people));
  $("topics").innerHTML = topics
    .filter((t) => !categoryFilter || (t.category || "other") === categoryFilter)
    .map((t) => `<tr data-topic="${esc(t.topic)}" class="${selected.has(t.topic) ? "on" : ""}">
      <td style="width:28px"><input type="checkbox" ${selected.has(t.topic) ? "checked" : ""}></td>
      <td>${esc(t.topic)}</td>
      <td class="muted">${esc((t.category || "").replace("_", " "))}</td>
      <td class="muted">${esc(t.kind)}</td>
      <td class="r"><div class="bar-cell"><i style="width:${Math.round((t.people / maxPeople) * 60)}px"></i>${t.people}</div></td>
      <td class="muted">${esc(t.audience_hint)}</td></tr>`).join("");
  renderSelection();
}

function renderSelection() {
  const n = selected.size;
  $("sel-text").textContent = n ? `${n} of ${MAX_PICK} selected: ${[...selected].join(", ")}` : `Select up to ${MAX_PICK} topics`;
  const per = Number($("per-seed").value);
  const slow = $("deep").checked ? ` · deep: ~${n * 3} min extra` : "";
  $("quota").textContent = n ? `max ~${fmt(n * per * 204)} of 10,000 daily quota units${slow}` : "";
  $("analyze").disabled = !n || pipelineRunning();
  $("analyze").textContent = pipelineRunning() ? "Analysis running…" : "Analyze";
}

$("filters").addEventListener("click", (e) => {
  const b = e.target.closest("[data-cat]");
  if (!b) return;
  categoryFilter = b.dataset.cat || null;
  renderTopics(state);
});
$("topics").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-topic]");
  if (!tr) return;
  const t = tr.dataset.topic;
  if (selected.has(t)) selected.delete(t);
  else if (selected.size < MAX_PICK) selected.add(t);
  renderTopics(state);
});
$("per-seed").addEventListener("change", renderSelection);
$("deep").addEventListener("change", renderSelection);

$("analyze").addEventListener("click", async () => {
  showError("");
  const res = await post("/api/pipeline", {
    topics: [...selected], perSeed: Number($("per-seed").value), pick: $("pick").value, deep: $("deep").checked,
  });
  if (!res.ok) return showError((await res.json().catch(() => ({}))).error || `Error ${res.status}`);
  openRows.clear();
  setStep("analysis");
});

// ---------- 3 analysis ----------

const GAP_LABEL = { short_missing: "Short missing", short_thin: "Short thin", content_gap: "Content gap", covered: "Covered" };

function renderAnalysis(p) {
  const running = pipelineRunning();
  const phase = running || !RUNNING.includes(p.phase) ? p.phase : "stopped";
  $("a-phase").textContent = { starting: "Starting", demand: "Finding searches", classifying: "Checking YouTube",
    advising: "Writing plan", done: "Done", error: "Error", stopped: "Stopped" }[phase] || phase;
  $("a-phase").className = "pill " + (running ? "run" : phase === "done" ? "ok" : ["error", "stopped"].includes(phase) ? "bad" : "");
  const pickLabel = { top: "top", spread: "spread", tail: "long tail" }[p.pick] || "";
  $("a-seeds").textContent = (p.seeds || []).join(" · ") + (pickLabel ? ` — ${pickLabel}${p.deep ? ", deep" : ""}` : "");
  $("a-count").textContent = p.total ? `${p.done || 0} / ${p.total} phrases` : "";
  $("a-stop").hidden = !running;
  $("a-progress").style.width = (p.phase === "done" ? 100 : p.total ? ((p.done || 0) / p.total) * 90 : 4) + "%";

  const icon = { pending: "○", running: "●", done: "✓" };
  $("queue").innerHTML = (p.queue || []).map((q) => `<tr class="${q.status}">
      <td class="state">${icon[q.status] || ""}</td><td>${esc(q.phrase)}</td><td class="muted">${esc(q.seed)}</td>
      <td class="r muted">${q.pos ? `${q.pos} / ${q.of}` : ""}</td>
      <td>${q.gap_type ? `<span class="tag ${q.gap_type}">${GAP_LABEL[q.gap_type]}</span>` : ""}</td></tr>`).join("")
    + (p.no_demand || []).map((s) => `<tr class="pending"><td class="state">–</td><td class="muted">no YouTube searches yet</td>
      <td class="muted">${esc(s)}</td><td></td><td><span class="tag content_gap">Early buzz</span></td></tr>`).join("")
    || `<tr><td colspan="5" class="muted">Finding search suggestions…</td></tr>`;
  $("log").textContent = (p.log || []).join("\n");
  $("a-error").hidden = !p.error;
  $("a-error").textContent = p.error || "";
}

$("a-stop").addEventListener("click", () => post("/api/pipeline/stop"));

// ---------- 4 plan ----------

const ACTION = { make_now: "Make now", consider: "Consider", watch: "Watch", skip: "Skip" };
const WHEN = { today: "Today", this_week: "This week", anytime: "Anytime", "-": "–" };

function renderPlan(p) {
  const a = p?.advice;
  if (!a) return;
  $("summary").textContent = a.summary;
  $("plan").innerHTML = a.recommendations.map((r, i) => {
    const ev = r.evidence || {};
    const open = openRows.has(i);
    const row = `<tr class="row ${r.action}" data-i="${i}">
      <td><span class="act ${r.action}">${ACTION[r.action]}</span></td>
      <td class="muted">${WHEN[r.urgency] || esc(r.urgency)}</td>
      <td class="phrase">${esc(r.phrase)}</td>
      <td><span class="tag ${r.gap_type}">${GAP_LABEL[r.gap_type]}</span></td>
      <td class="r">${ev.relevant_shorts ?? "–"}</td><td class="r">${ev.relevant_shortish ?? "–"}</td>
      <td class="r">${ev.relevant_long ?? "–"}</td><td class="r">${compact(ev.best_long_views)}</td>
      <td class="r muted">${ev.pos ? `${ev.pos} / ${ev.of}` : "–"}</td><td class="caret">${open ? "▾" : "▸"}</td></tr>`;
    const detail = open ? `<tr class="detail"><td colspan="10"><div class="detail-grid">
        <div><h4>Why</h4><p>${esc(r.why)}</p>
          <h4 style="margin-top:10px">Topic</h4><p>${esc(r.seed)}${r.category ? " · " + esc(r.category.replace("_", " ")) : ""}${r.bluesky_people ? ` · ${r.bluesky_people} people on Bluesky` : ""}</p></div>
        <div>${r.short_title ? `<h4>Short idea</h4><p><b>${esc(r.short_title)}</b></p><h4 style="margin-top:10px">Hook (first 2 seconds)</h4><p>“${esc(r.hook)}”</p>` : `<h4>Rule</h4><p>${esc(r.rule)}</p>`}</div>
      </div></td></tr>` : "";
    return row + detail;
  }).join("");
  $("watch").innerHTML = a.watch?.length ? `<div class="card"><h2>Watch list <small>talked about on Bluesky, not searched on YouTube yet. Recheck daily</small></h2>
      <table><tbody>${a.watch.map((w) => `<tr><td><span class="act watch">Watch</span></td><td>${esc(w.seed)}</td>
      <td class="muted">${w.category ? esc(w.category.replace("_", " ")) : ""}</td><td class="r muted">${w.bluesky_people ? w.bluesky_people + " people" : ""}</td></tr>`).join("")}</tbody></table></div>` : "";
}

$("plan").addEventListener("click", (e) => {
  const tr = e.target.closest("tr.row");
  if (!tr) return;
  const i = Number(tr.dataset.i);
  openRows.has(i) ? openRows.delete(i) : openRows.add(i);
  renderPlan(pipeline);
});

// ---------- live data ----------

function render() {
  renderStatus();
  enableSteps();
  renderLive(state);
  renderTopics(state);
  if (pipeline) renderAnalysis(pipeline);
  if (pipeline?.advice) renderPlan(pipeline);
}

let lastStatePhase = null, lastPipelinePhase = null, failures = 0;

function onState(s) {
  const phaseChanged = s.phase !== lastStatePhase;
  state = s;
  if (phaseChanged) {
    loadRuns();
    if (s.phase === "listening") { selected.clear(); setStep("live"); }
    else if (s.phase === "done" && !stepPinned && !pipelineRunning()) setStep(lastStatePhase === null && pipeline?.advice ? "plan" : "topics");
  }
  lastStatePhase = s.phase;
}

function onPipeline(p) {
  const phaseChanged = p.phase !== lastPipelinePhase;
  pipeline = p;
  if (phaseChanged && lastPipelinePhase !== null) {
    if (pipelineRunning()) setStep("analysis");
    else if (p.advice) setStep("plan");
  }
  lastPipelinePhase = p.phase;
}

function connect() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host);
  ws.onopen = () => { failures = 0; };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "pipeline") onPipeline(msg.data);
    else onState(msg.data);
    render();
  };
  ws.onclose = () => {
    $("status").className = "pill bad";
    $("status").textContent = "Disconnected";
    if (++failures > 3) location.reload();  // session expired -> login page
    setTimeout(connect, 2000);
  };
}

render();
loadRuns();
connect();
setInterval(renderStatus, 1000);
