// contentgap web dashboard: login + live push of live/state.json (written by `python -m gap.bluesky`).
//
// .env (in C:\contentgap, the same file Python uses):
//   WEB_USER=jonam
//   WEB_PASSWORD=something-long
//   WEB_PORT=3000                 (optional)
//   WEB_SESSION_SECRET=random     (optional; without it you're logged out on every server restart)
//
// Run:  cd web && npm install && npm start   ->  http://localhost:3000
//
// The dashboard can also start the gap pipeline (POST /api/pipeline) for up to 3 topics from the last
// Bluesky run. It runs `python -m gap.pipeline` from the project's .venv (or PYTHON from .env) and
// streams live/pipeline.json to the browser.

const path = require("path");
const fs = require("fs");
const crypto = require("crypto");
const { spawn } = require("child_process");
require("dotenv").config({ path: path.join(__dirname, "..", ".env") });

const express = require("express");
const session = require("express-session");
const { WebSocketServer } = require("ws");

const USER = process.env.WEB_USER;
const PASSWORD = process.env.WEB_PASSWORD;
const PORT = Number(process.env.WEB_PORT || 3000);
const ROOT = path.join(__dirname, "..");
const STATE_FILE = process.env.STATE_FILE || path.join(ROOT, "live", "state.json");
const PIPELINE_FILE = path.join(ROOT, "live", "pipeline.json");
const CONTEXT_FILE = path.join(ROOT, "live", "selection.json");
const POLL_MS = 1000;
const MAX_TOPICS = 3;
const COUNTRY = { en: "US", de: "DE", nl: "NL", fr: "FR", es: "ES" };

if (!USER || !PASSWORD) {
  console.error("WEB_USER and WEB_PASSWORD missing in ../.env");
  process.exit(1);
}

// ---------- auth ----------

function safeEqual(a, b) {
  const ha = crypto.createHash("sha256").update(String(a)).digest();
  const hb = crypto.createHash("sha256").update(String(b)).digest();
  return crypto.timingSafeEqual(ha, hb);
}

// max 5 wrong logins per IP per 10 minutes
const failures = new Map();
function tooManyFailures(ip) {
  const now = Date.now();
  const recent = (failures.get(ip) || []).filter((t) => now - t < 10 * 60 * 1000);
  failures.set(ip, recent);
  return recent.length >= 5;
}

const sessionParser = session({
  secret: process.env.WEB_SESSION_SECRET || crypto.randomBytes(32).toString("hex"),
  resave: false,
  saveUninitialized: false,
  cookie: { httpOnly: true, sameSite: "lax", maxAge: 12 * 60 * 60 * 1000 },
});

const app = express();
app.disable("x-powered-by");
app.use(sessionParser);
app.use(express.urlencoded({ extended: false }));

const pub = path.join(__dirname, "public");
app.get("/favicon.ico", (req, res) => res.status(204).end());
app.get("/login", (req, res) => res.sendFile(path.join(pub, "login.html")));
app.get("/login.css", (req, res) => res.sendFile(path.join(pub, "dashboard.css")));

app.post("/login", (req, res) => {
  const ip = req.ip;
  if (tooManyFailures(ip)) return res.redirect("/login?error=locked");
  const okUser = safeEqual(req.body.username || "", USER);
  const okPass = safeEqual(req.body.password || "", PASSWORD);
  if (okUser && okPass) {
    return req.session.regenerate(() => {
      req.session.user = USER;
      res.redirect("/");
    });
  }
  failures.get(ip).push(Date.now());
  res.redirect("/login?error=1");
});

app.get("/logout", (req, res) => req.session.destroy(() => res.redirect("/login")));

// everything below needs a login
app.use((req, res, next) => (req.session.user ? next() : res.redirect("/login")));
app.use("/vendor/three", express.static(path.join(__dirname, "node_modules", "three")));
app.use(express.static(pub));

// ---------- live files -> browser ----------

const watched = {
  state: { file: STATE_FILE, mtime: 0, data: null },        // Bluesky listener (gap.bluesky)
  pipeline: { file: PIPELINE_FILE, mtime: 0, data: null },  // gap pipeline + course of action
};
const lastState = () => watched.state.data;

function poll() {
  for (const [type, w] of Object.entries(watched)) {
    fs.stat(w.file, (err, st) => {
      if (err || st.mtimeMs === w.mtime) return;
      fs.readFile(w.file, "utf8", (err2, text) => {
        if (err2) return;
        try {
          w.data = JSON.parse(text);
          w.mtime = st.mtimeMs;
          broadcast({ type, data: w.data });
        } catch {
          // file was being replaced, next poll picks it up
        }
      });
    });
  }
}

// ---------- run the gap pipeline from the dashboard ----------

let child = null;

function pythonExe() {
  if (process.env.PYTHON) return process.env.PYTHON;
  const win = path.join(ROOT, ".venv", "Scripts", "python.exe");
  const nix = path.join(ROOT, ".venv", "bin", "python");
  return fs.existsSync(win) ? win : fs.existsSync(nix) ? nix : "python";
}

function writePipeline(obj) {
  fs.mkdirSync(path.dirname(PIPELINE_FILE), { recursive: true });
  fs.writeFileSync(PIPELINE_FILE, JSON.stringify({ updated_at: Date.now() / 1000, ...obj }));
}

app.use(express.json({ limit: "10kb" }));

app.post("/api/pipeline", (req, res) => {
  if (child) return res.status(409).json({ error: "A pipeline run is already in progress." });
  const state = lastState();
  // only topics from the last Bluesky run can be picked -> nothing arbitrary reaches the command line
  const known = new Map((state?.topics || []).map((t) => [t.topic, t]));
  const picked = [...new Set(Array.isArray(req.body?.topics) ? req.body.topics : [])]
    .filter((t) => known.has(t)).slice(0, MAX_TOPICS);
  if (!picked.length) return res.status(400).json({ error: "Pick 1-3 topics from the last Bluesky run." });
  const perSeed = Math.min(5, Math.max(1, parseInt(req.body.perSeed, 10) || 3));
  const pick = ["top", "spread", "tail"].includes(req.body.pick) ? req.body.pick : "spread";
  const deep = req.body.deep === true;
  const lang = state.lang || "en";

  const context = Object.fromEntries(picked.map((t) => {
    const { category, kind, people, audience_hint } = known.get(t);
    return [t, { category, kind, people, audience_hint }];
  }));
  fs.mkdirSync(path.dirname(CONTEXT_FILE), { recursive: true });
  fs.writeFileSync(CONTEXT_FILE, JSON.stringify(context));
  writePipeline({ phase: "starting", seeds: picked, per_seed: perSeed, started_at: Date.now() / 1000,
                  log: [`starting gap analysis for: ${picked.join(", ")}`] });

  const args = ["-m", "gap.pipeline", ...picked, "--per-seed", String(perSeed), "--max-phrases", "15",
    "--lang", lang, "--country", COUNTRY[lang] || "US", "--advise", "--pick", pick, ...(deep ? ["--deep"] : []),
    "--context-file", CONTEXT_FILE, "--progress-file", PIPELINE_FILE, "--out", path.join(ROOT, "gaps.csv")];
  let errTail = "";
  child = spawn(pythonExe(), args, { cwd: ROOT, env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
  child.stdout.on("data", () => {});
  child.stderr.on("data", (d) => (errTail = (errTail + d).slice(-3000)));
  child.on("error", (e) => {
    writePipeline({ phase: "error", seeds: picked, error: `Could not start Python (${pythonExe()}): ${e.message}` });
    child = null;
  });
  child.on("close", (code, signal) => {
    let current = {};
    try { current = JSON.parse(fs.readFileSync(PIPELINE_FILE, "utf8")); } catch {}
    if (signal) writePipeline({ ...current, phase: "stopped" });
    else if (code !== 0 && current.phase !== "error") writePipeline({ ...current, phase: "error", error: errTail.trim().split("\n").slice(-6).join("\n") });
    child = null;
  });
  res.json({ ok: true, seeds: picked, perSeed, pick, deep });
});

app.post("/api/pipeline/stop", (req, res) => {
  if (child) child.kill();
  res.json({ ok: true });
});

// ---------- Bluesky runs: start fresh or reload one from history ----------

const RUNS_DIR = path.join(ROOT, "live", "runs");
let listener = null;

function runIdFor(state) {
  // older runs have no run_id: derive one from finished_at (local time, like Python's)
  if (state.run_id) return state.run_id;
  const d = new Date((state.finished_at || state.updated_at || Date.now() / 1000) * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

function archiveCurrentRun() {
  // keeps runs that finished before history existed
  try {
    const state = JSON.parse(fs.readFileSync(STATE_FILE, "utf8"));
    if (state.phase !== "done" || !state.topics) return;
    const file = path.join(RUNS_DIR, runIdFor(state) + ".json");
    if (!fs.existsSync(file)) {
      fs.mkdirSync(RUNS_DIR, { recursive: true });
      fs.writeFileSync(file, JSON.stringify({ ...state, run_id: runIdFor(state) }));
    }
  } catch {}
}
archiveCurrentRun();

app.get("/api/runs", (req, res) => {
  let runs = [];
  try {
    runs = fs.readdirSync(RUNS_DIR).filter((f) => /^[\d-]+\.json$/.test(f)).sort().reverse().slice(0, 50)
      .map((f) => {
        try {
          const s = JSON.parse(fs.readFileSync(path.join(RUNS_DIR, f), "utf8"));
          return { id: f.slice(0, -5), lang: s.lang, seconds: s.seconds, posts: s.posts,
                   topics: (s.topics || []).length, top: (s.topics || []).slice(0, 3).map((t) => t.topic) };
        } catch { return null; }
      }).filter(Boolean);
  } catch {}
  res.json({ runs, listening: Boolean(listener), current: lastState()?.run_id || null });
});

app.post("/api/runs/load", (req, res) => {
  const id = String(req.body?.id || "");
  if (!/^[\d-]+$/.test(id)) return res.status(400).json({ error: "Bad run id." });
  if (listener) return res.status(409).json({ error: "A Bluesky run is in progress." });
  const file = path.join(RUNS_DIR, id + ".json");
  if (!fs.existsSync(file)) return res.status(404).json({ error: "Run not found." });
  fs.copyFileSync(file, STATE_FILE);  // the poller picks it up and pushes it to every browser
  res.json({ ok: true });
});

app.post("/api/listen", (req, res) => {
  if (listener) return res.status(409).json({ error: "A Bluesky run is already in progress." });
  const seconds = Math.min(600, Math.max(30, parseInt(req.body?.seconds, 10) || 300));
  const lang = ["en", "de", "nl", "fr", "es"].includes(req.body?.lang) ? req.body.lang : "en";
  let errTail = "";
  // MODE="" -> no console table (there is no console here); stats still go to live/state.json
  listener = spawn(pythonExe(), ["-m", "gap.bluesky", "--seconds", String(seconds), "--lang", lang],
    { cwd: ROOT, env: { ...process.env, MODE: "", PYTHONIOENCODING: "utf-8" } });
  listener.stdout.on("data", () => {});
  listener.stderr.on("data", (d) => (errTail = (errTail + d).slice(-3000)));
  listener.on("error", (e) => { console.error("could not start the listener:", e.message); listener = null; });
  listener.on("close", (code) => {
    if (code) console.error("Bluesky run failed:\n" + errTail.trim().split("\n").slice(-6).join("\n"));
    listener = null;
  });
  res.json({ ok: true, seconds, lang });
});

const server = app.listen(PORT, () => {
  console.log(`contentgap dashboard on http://localhost:${PORT}  (state: ${STATE_FILE})`);
});

const wss = new WebSocketServer({ noServer: true });
server.on("upgrade", (req, socket, head) => {
  sessionParser(req, {}, () => {
    if (!req.session || !req.session.user) {
      socket.write("HTTP/1.1 401 Unauthorized\r\n\r\n");
      return socket.destroy();
    }
    wss.handleUpgrade(req, socket, head, (ws) => {
      for (const [type, w] of Object.entries(watched)) if (w.data) ws.send(JSON.stringify({ type, data: w.data }));
    });
  });
});

function broadcast(msg) {
  const text = JSON.stringify(msg);
  for (const client of wss.clients) if (client.readyState === 1) client.send(text);
}

setInterval(poll, POLL_MS);
poll();
