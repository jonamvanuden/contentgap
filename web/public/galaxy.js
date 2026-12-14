// contentgap // bluesky live — Three.js galaxy of bursting phrases.
//
// LIVE view:   every phrase is a glowing node. Closer to the core = higher rank, bigger = more people,
//              color = momentum (cyan steady -> orange -> pink hot, gold = NEW, blue = falling).
//              Lines connect phrases that share a word. Hot/new phrases send out a shockwave.
// TOPICS view: after labeling, topics regroup into glowing category clusters. Pick up to 3 to analyze.
// GAPS view:   the gap pipeline runs for the picked topics; ends in a course-of-action screen.

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";

const CATEGORY_COLORS = {
  tech_ai: "#4fd8ff", software_dev: "#7c5cff", gaming: "#ff3d8b", science: "#4dffa6",
  business_finance: "#ffd23d", crypto: "#ff9f1c", politics: "#ff5470", news_world: "#ff8a5c",
  sports: "#3dff7a", entertainment: "#ff6ad5", music: "#c86bff", art_design: "#ff9ecf",
  health_fitness: "#5cffd8", food: "#ffb35c", lifestyle: "#9ad1ff", education: "#b4ff5c", other: "#8aa0b8",
};
const COLD = new THREE.Color("#4fd8ff"), WARM = new THREE.Color("#ff6a3d"), HOT = new THREE.Color("#ff3d8b");
const NEW = new THREE.Color("#ffd23d"), FALLING = new THREE.Color("#2f5bff");
const LABELS_LIVE = 22, LABELS_TOPICS = 40;

// ---------- renderer, scene, camera ----------

const container = document.getElementById("scene");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.setSize(innerWidth, innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
container.appendChild(renderer.domElement);

const labelRenderer = new CSS2DRenderer();
labelRenderer.setSize(innerWidth, innerHeight);
Object.assign(labelRenderer.domElement.style, { position: "absolute", top: "0", pointerEvents: "none" });
container.appendChild(labelRenderer.domElement);

const scene = new THREE.Scene();
scene.fog = new THREE.FogExp2(0x03060d, 0.0085);
const camera = new THREE.PerspectiveCamera(55, innerWidth / innerHeight, 0.1, 2000);
camera.position.set(0, 22, 58);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.autoRotate = true;
controls.autoRotateSpeed = 0.35;
controls.minDistance = 15;
controls.maxDistance = 160;

const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.85, 0.5, 0.18);
composer.addPass(bloom);
composer.addPass(new OutputPass());

addEventListener("resize", () => {
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
  composer.setSize(innerWidth, innerHeight);
  labelRenderer.setSize(innerWidth, innerHeight);
});

// ---------- ambience: stars, galaxy dust, core ----------

function glowTexture() {
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const g = c.getContext("2d");
  const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, "rgba(255,255,255,1)");
  grd.addColorStop(0.25, "rgba(255,255,255,0.45)");
  grd.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grd;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}
const GLOW = glowTexture();

(function stars() {
  const n = 3000, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const v = new THREE.Vector3().randomDirection().multiplyScalar(250 + Math.random() * 450);
    pos.set([v.x, v.y, v.z], i * 3);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  scene.add(new THREE.Points(geo, new THREE.PointsMaterial({ color: 0x6f8aa6, size: 0.9, fog: false })));
})();

const dust = (function galaxyDust() {
  const n = 6000, pos = new Float32Array(n * 3), col = new Float32Array(n * 3);
  const c1 = new THREE.Color("#1b6cff"), c2 = new THREE.Color("#ff3d8b");
  for (let i = 0; i < n; i++) {
    const arm = i % 3, r = 6 + Math.pow(Math.random(), 0.7) * 48;
    const a = arm * (Math.PI * 2 / 3) + r * 0.11 + (Math.random() - 0.5) * 0.7;
    pos.set([Math.cos(a) * r, (Math.random() - 0.5) * (3 - r * 0.03), Math.sin(a) * r], i * 3);
    const c = c1.clone().lerp(c2, Math.random() * 0.5 * (1 - r / 60));
    col.set([c.r, c.g, c.b], i * 3);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const pts = new THREE.Points(geo, new THREE.PointsMaterial({
    size: 0.22, vertexColors: true, transparent: true, opacity: 0.55,
    blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  scene.add(pts);
  return pts;
})();

const core = new THREE.Group();
const coreShell = new THREE.Mesh(new THREE.IcosahedronGeometry(2.6, 1),
  new THREE.MeshBasicMaterial({ color: 0x4fd8ff, wireframe: true, transparent: true, opacity: 0.6 }));
const coreInner = new THREE.Mesh(new THREE.SphereGeometry(1.3, 32, 16), new THREE.MeshBasicMaterial({ color: 0xbfefff }));
const coreGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: GLOW, color: 0x4fd8ff, blending: THREE.AdditiveBlending, depthWrite: false }));
coreGlow.scale.setScalar(9);
const rings = [0, 1].map((i) => {
  const ring = new THREE.Mesh(new THREE.TorusGeometry(4.2 + i * 1.4, 0.03, 8, 120),
    new THREE.MeshBasicMaterial({ color: i ? 0xff6a3d : 0x4fd8ff, transparent: true, opacity: 0.7 }));
  ring.rotation.x = Math.PI / 2 + (i ? 0.5 : -0.3);
  core.add(ring);
  return ring;
});
core.add(coreShell, coreInner, coreGlow);
scene.add(core);

// ---------- nodes ----------

const nodes = new Map();          // key -> node
const nodeGeo = new THREE.SphereGeometry(1, 24, 16);
const pickables = [];
let maxRate = 1, coreRate = 0;

function hash(str, seed = 0) {
  let h = 2166136261 ^ seed;
  for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
  return ((h >>> 0) % 100000) / 100000;
}

function makeNode(key, labelText, isCategory = false) {
  const mat = new THREE.MeshBasicMaterial({ color: COLD.clone(), transparent: true });
  const mesh = new THREE.Mesh(nodeGeo, mat);
  mesh.scale.setScalar(0.001);
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: GLOW, color: COLD.clone(), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: 0.6,
  }));
  halo.scale.setScalar(2.1);
  mesh.add(halo);
  const div = document.createElement("div");
  div.className = "label3d" + (isCategory ? " cat" : "");
  div.textContent = labelText;
  const label = new CSS2DObject(div);
  mesh.add(label);
  scene.add(mesh);
  const node = {
    key, mesh, halo, label, div, data: {},
    target: new THREE.Vector3(), targetScale: 0.5, targetColor: COLD.clone(), alive: true,
  };
  mesh.userData.node = node;
  if (!isCategory) pickables.push(mesh);
  nodes.set(key, node);
  return node;
}

function removeNode(node) {
  scene.remove(node.mesh);
  node.label.element.remove();
  const i = pickables.indexOf(node.mesh);
  if (i >= 0) pickables.splice(i, 1);
  nodes.delete(node.key);
}

// shockwave rings for hot/new phrases
const waves = [];
function shockwave(pos, color) {
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.8, 1.0, 48), new THREE.MeshBasicMaterial({
    color, transparent: true, opacity: 0.9, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false,
  }));
  ring.position.copy(pos);
  ring.lookAt(camera.position);
  scene.add(ring);
  waves.push({ ring, age: 0 });
}

// ---------- links between phrases that share a word ----------

const linkGeo = new THREE.BufferGeometry();
const links = new THREE.LineSegments(linkGeo, new THREE.LineBasicMaterial({
  vertexColors: true, transparent: true, opacity: 0.35, blending: THREE.AdditiveBlending, depthWrite: false,
}));
scene.add(links);
let linkPairs = [];

function buildLinks(keys, textOf) {
  const words = keys.map((k) => new Set(textOf(k).split(/\s+/).filter((w) => w.length > 3)));
  linkPairs = [];
  for (let i = 0; i < keys.length; i++)
    for (let j = i + 1; j < keys.length; j++)
      for (const w of words[i]) if (words[j].has(w)) { linkPairs.push([keys[i], keys[j]]); break; }
  linkGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(linkPairs.length * 6), 3));
  linkGeo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(linkPairs.length * 6), 3));
}

function updateLinks() {
  const pos = linkGeo.getAttribute("position"), col = linkGeo.getAttribute("color");
  if (!pos) return;
  linkPairs.forEach(([a, b], i) => {
    const na = nodes.get(a), nb = nodes.get(b);
    if (!na || !nb) return;
    pos.setXYZ(i * 2, ...na.mesh.position.toArray());
    pos.setXYZ(i * 2 + 1, ...nb.mesh.position.toArray());
    col.setXYZ(i * 2, ...na.mesh.material.color.toArray());
    col.setXYZ(i * 2 + 1, ...nb.mesh.material.color.toArray());
  });
  pos.needsUpdate = col.needsUpdate = true;
}

// ---------- layouts ----------

let view = "live";
let state = null;

function layoutLive(top) {
  const maxPeople = Math.max(1, ...top.map((t) => t.people));
  const maxGain = Math.max(1, ...top.map((t) => t.gained));
  const seen = new Set();
  top.forEach((t, i) => {
    const key = "p:" + t.phrase;
    seen.add(key);
    let node = nodes.get(key);
    const isNew = !node;
    if (isNew) {
      node = makeNode(key, t.phrase);
      node.mesh.position.set(0, 0, 0);  // born from the core
    }
    node.data = t;
    const r = 9 + Math.sqrt(i + 1) * 4.2;
    const a = hash(t.phrase) * Math.PI * 2;
    node.target.set(Math.cos(a) * r, (hash(t.phrase, 7) - 0.5) * 7 * (r / 36), Math.sin(a) * r);
    node.targetScale = 0.3 + 1.5 * Math.sqrt(t.people / maxPeople);

    const heat = t.gained / maxGain;
    if (t.move === "new") node.targetColor.copy(NEW);
    else if (typeof t.move === "number" && t.move < 0 && heat < 0.2) node.targetColor.copy(FALLING);
    else if (heat < 0.5) node.targetColor.copy(COLD).lerp(WARM, heat * 2);
    else node.targetColor.copy(WARM).lerp(HOT, (heat - 0.5) * 2);

    node.label.visible = i < LABELS_LIVE;
    node.div.style.opacity = i < 5 ? 1 : 0.75;
    node.div.textContent = t.phrase;
    const now = performance.now();
    if (((t.move === "new" && i < 40) || (heat > 0.85 && i < 30)) && now - (node.lastWave || 0) > 8000) {
      node.lastWave = now;  // max one shockwave per phrase every 8s
      shockwave(node.target, node.targetColor.clone());
    }
  });
  fadeOutExcept(seen);
  buildLinks([...seen], (k) => k.slice(2));
}

function layoutTopics(topics) {
  const cats = [...new Set(topics.map((t) => t.category || "other"))];
  const maxPeople = Math.max(1, ...topics.map((t) => t.people));
  const centers = {};
  cats.forEach((c, i) => {
    const a = (i / cats.length) * Math.PI * 2;
    const r = cats.length > 1 ? 30 : 0;
    centers[c] = new THREE.Vector3(Math.cos(a) * r, (i % 2 ? 1 : -1) * 3, Math.sin(a) * r);
  });
  const seen = new Set(), perCat = {};
  topics.forEach((t, i) => {
    const cat = t.category || "other";
    const k = (perCat[cat] = (perCat[cat] || 0) + 1) - 1;
    const key = "t:" + t.topic;
    seen.add(key);
    let node = nodes.get(key);
    if (!node) {
      node = makeNode(key, t.topic);
      node.mesh.position.copy(centers[cat]);
    }
    node.data = t;
    // golden-angle sphere around the category center
    const phi = Math.acos(1 - 2 * ((k + 0.5) / 30)), theta = k * 2.39996;
    const rad = 3 + Math.sqrt(k) * 2.4;
    node.target.copy(centers[cat]).add(new THREE.Vector3(
      Math.sin(phi) * Math.cos(theta) * rad, Math.cos(phi) * rad * 0.6, Math.sin(phi) * Math.sin(theta) * rad));
    const isPicked = selected.has(t.topic);
    node.targetScale = (0.35 + 1.4 * Math.sqrt(t.people / maxPeople)) * (isPicked ? 1.45 : 1);
    node.targetColor.set(isPicked ? "#ff6a3d" : CATEGORY_COLORS[cat] || CATEGORY_COLORS.other);
    node.label.visible = isPicked || i < LABELS_TOPICS;
    node.div.classList.toggle("picked3d", isPicked);
    if (isPicked && !node.wasPicked) shockwave(node.target, new THREE.Color("#ff6a3d"));
    node.wasPicked = isPicked;
  });
  cats.forEach((c) => {
    const key = "c:" + c;
    seen.add(key);
    const node = nodes.get(key) || makeNode(key, c.replace("_", " "), true);
    node.target.copy(centers[c]).add(new THREE.Vector3(0, 6, 0));
    node.targetScale = 0.05;
    node.targetColor.set(CATEGORY_COLORS[c] || CATEGORY_COLORS.other);
    node.div.style.color = CATEGORY_COLORS[c] || CATEGORY_COLORS.other;
    node.halo.visible = false;
  });
  fadeOutExcept(seen);
  buildLinks([...seen].filter((k) => k.startsWith("t:")), (k) => k.slice(2));
}

function fadeOutExcept(seen) {
  for (const node of nodes.values()) {
    node.alive = seen.has(node.key);
    if (!node.alive) { node.targetScale = 0; node.label.visible = false; }
  }
}

function relayout() {
  if (!state) return;
  if (view !== "live" && state.topics) layoutTopics(state.topics);
  else layoutLive(state.top || []);
}

// ---------- hover tooltip ----------

const raycaster = new THREE.Raycaster(), mouse = new THREE.Vector2();
const tooltip = document.getElementById("tooltip");
addEventListener("pointermove", (e) => {
  mouse.set((e.clientX / innerWidth) * 2 - 1, -(e.clientY / innerHeight) * 2 + 1);
  raycaster.setFromCamera(mouse, camera);
  const hit = raycaster.intersectObjects(pickables, false)[0];
  if (!hit) { tooltip.hidden = true; return; }
  const d = hit.object.userData.node.data;
  tooltip.innerHTML = d.topic
    ? `<b>${esc(d.topic)}</b><br>${d.people} people · ${esc(d.category)} · ${esc(d.kind)}<br><span class="dim">${esc(d.audience_hint || "")}</span><br><span class="dim">“${esc(d.example || "")}”</span>`
    : `<b>${esc(d.phrase)}</b><br>#${d.rank} · ${d.people} people · <span class="gain">+${d.gained}</span> in ${state.window_seconds}s`;
  tooltip.style.left = e.clientX + 14 + "px";
  tooltip.style.top = e.clientY + 14 + "px";
  tooltip.hidden = false;
});
addEventListener("click", (e) => {
  if (view === "live" || e.target !== renderer.domElement) return;
  raycaster.setFromCamera(mouse, camera);
  const hit = raycaster.intersectObjects(pickables, false)[0];
  if (hit?.object.userData.node.data.topic) togglePick(hit.object.userData.node.data.topic);
});
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------- animation ----------

const clock = new THREE.Clock();
function animate() {
  requestAnimationFrame(animate);
  const dt = Math.min(clock.getDelta(), 0.05), t = clock.elapsedTime;

  const pulse = 1 + 0.08 * Math.sin(t * (2 + coreRate * 4)) + coreRate * 0.25;
  coreShell.rotation.y += dt * (0.2 + coreRate);
  coreShell.rotation.x += dt * 0.07;
  coreShell.scale.setScalar(pulse);
  coreGlow.scale.setScalar((view === "topics" ? 5 : 8) + coreRate * 5 + Math.sin(t * 3) * 0.4);
  rings[0].rotation.z += dt * 0.4;
  rings[1].rotation.z -= dt * 0.25;
  dust.rotation.y += dt * 0.015;

  for (const node of [...nodes.values()]) {
    const m = node.mesh;
    m.position.lerp(node.target, 1 - Math.pow(0.04, dt));
    const s = THREE.MathUtils.lerp(m.scale.x, node.targetScale, 1 - Math.pow(0.02, dt));
    m.scale.setScalar(Math.max(s, 0.0001));
    m.material.color.lerp(node.targetColor, 1 - Math.pow(0.05, dt));
    node.halo.material.color.copy(m.material.color);
    node.halo.material.opacity = 0.3 + 0.12 * Math.sin(t * 2 + hash(node.key) * 6);
    if (!node.alive && s < 0.01) removeNode(node);
  }
  updateLinks();

  for (let i = waves.length - 1; i >= 0; i--) {
    const w = waves[i];
    w.age += dt;
    w.ring.scale.setScalar(1 + w.age * 5);
    w.ring.material.opacity = Math.max(0, 0.6 - w.age * 0.6);
    if (w.age > 1) { scene.remove(w.ring); w.ring.geometry.dispose(); waves.splice(i, 1); }
  }

  controls.update();
  composer.render();
  labelRenderer.render(scene, camera);
}
animate();

// ---------- HUD ----------

const $ = (id) => document.getElementById(id);
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("en-US"));

function drawSpark(values) {
  const cv = $("spark"), g = cv.getContext("2d"), w = cv.width, h = cv.height;
  g.clearRect(0, 0, w, h);
  if (!values || values.length < 2) return;
  const max = Math.max(...values, 1);
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 4 - (v / max) * (h - 10)]);
  const grad = g.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, "rgba(79,216,255,.45)");
  grad.addColorStop(1, "rgba(79,216,255,0)");
  g.beginPath();
  g.moveTo(0, h);
  pts.forEach(([x, y]) => g.lineTo(x, y));
  g.lineTo(w, h);
  g.fillStyle = grad;
  g.fill();
  g.beginPath();
  pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.strokeStyle = "#4fd8ff";
  g.lineWidth = 1.5;
  g.shadowColor = "#4fd8ff";
  g.shadowBlur = 8;
  g.stroke();
  g.shadowBlur = 0;
}

function moveCell(move) {
  if (move === "new") return `<span class="new">NEW</span>`;
  if (move > 0) return `<span class="up">▲${move}</span>`;
  if (move < 0) return `<span class="down">▼${-move}</span>`;
  return `<span class="dim">·</span>`;
}

function renderHud(s) {
  const stale = s.phase === "listening" && Date.now() / 1000 - s.updated_at > 20;
  const phase = stale ? "idle" : s.phase;
  $("phase").textContent = phase;
  $("phase").className = "phase " + phase;
  $("lang").textContent = `lang=${s.lang} · ${s.seconds}s run`;
  $("progress-bar").style.width = Math.min(100, (s.elapsed / s.seconds) * 100) + "%";
  $("s-posts").textContent = fmt(s.posts);
  $("s-rate").textContent = s.rate_history?.length ? s.rate_history.at(-1).toFixed(0) : fmt(s.posts_per_sec);
  $("s-authors").textContent = fmt(s.authors);
  $("s-phrases").textContent = fmt(s.phrases);
  $("s-left").textContent = s.phase === "listening" ? Math.round(s.left) + "s" : "0s";
  $("s-bots").textContent = s.bots == null ? "–" : fmt(s.bots);
  $("window").textContent = `(+people in ${s.window_seconds}s)`;
  drawSpark(s.rate_history);

  const maxGain = Math.max(1, ...(s.rising || []).map((r) => r.gained));
  $("rising").innerHTML = (s.rising || []).map((r) =>
    `<li><div class="bar" style="width:${(r.gained / maxGain) * 100}%"></div>
       <span>${esc(r.phrase)}</span><span class="g">+${r.gained}</span></li>`).join("");
  $("top").innerHTML = (s.top || []).slice(0, 25).map((t) =>
    `<tr><td class="num">${t.rank}</td><td>${moveCell(t.move)}</td><td class="num">${t.people}</td>
       <td class="num gain">+${t.gained}</td><td class="phrase">${esc(t.phrase)}</td></tr>`).join("");

  const topicsTab = document.querySelector('[data-view="topics"]');
  topicsTab.disabled = !s.topics;
  if (s.topics) {
    $("topic-count").textContent = `(${s.topics.length})`;
    const cats = [...new Set(s.topics.map((t) => t.category || "other"))];
    $("legend").innerHTML = cats.map((c) => `<span style="--c:${CATEGORY_COLORS[c] || CATEGORY_COLORS.other}">${c}</span>`).join("");
    $("topics").innerHTML = s.topics.map((t, i) => {
      const c = CATEGORY_COLORS[t.category] || CATEGORY_COLORS.other;
      return `<tr data-topic="${esc(t.topic)}" class="${selected.has(t.topic) ? "selected" : ""}"><td class="num">${i + 1}</td><td><span class="chip" style="--c:${c}">${esc(t.category)}</span></td>
        <td class="dim">${esc(t.kind)}</td><td class="num">${t.people}</td><td class="phrase">${esc(t.topic)}</td></tr>`;
    }).join("");
  }
}

function setView(v) {
  view = v;
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $("panel-live").hidden = v !== "live";
  $("panel-topics").hidden = v !== "topics";
  $("panel-gaps").hidden = v !== "gaps";
  relayout();
}
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => !b.disabled && setView(b.dataset.view)));

// ---------- websocket ----------

let lastPhase = null, failures = 0;
function connect() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host);
  const conn = $("conn");
  ws.onopen = () => { failures = 0; conn.textContent = "live"; conn.className = "conn ok"; };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === "pipeline") return onPipeline(msg.data);
    state = msg.data;
    const latest = state.rate_history?.at(-1) ?? 0;
    maxRate = Math.max(maxRate * 0.995, latest, 1);
    coreRate = latest / maxRate;
    renderHud(state);
    if (state.phase !== lastPhase) loadRuns();
    if (state.phase === "done" && lastPhase !== "done" && view !== "gaps") setView("topics");
    else if (state.phase === "listening" && view !== "live") setView("live");
    else relayout();
    lastPhase = state.phase;
  };
  ws.onclose = () => {
    conn.textContent = "disconnected, retrying…";
    conn.className = "conn bad";
    if (++failures > 3) location.reload();  // session expired -> server sends the login page
    setTimeout(connect, 2000);
  };
}
connect();

// ---------- pick topics -> run the gap pipeline ----------

const selected = new Set();
const MAX_PICK = 3;

function togglePick(topic) {
  if (selected.has(topic)) selected.delete(topic);
  else if (selected.size < MAX_PICK) selected.add(topic);
  renderPicker();
  if (state) renderHud(state);
  relayout();
}

function renderPicker() {
  $("picked").innerHTML = [...selected].map((t) => `<span data-topic="${esc(t)}">${esc(t)}</span>`).join("")
    || `<span class="dim small" style="border:0;background:none;cursor:default">nothing picked yet</span>`;
  const perSeed = Number($("per-seed").value);
  const maxUnits = selected.size * perSeed * 204;
  $("quota").textContent = selected.size ? `max ~${maxUnits.toLocaleString()} of 10,000 daily units` : "";
  $("analyze").disabled = !selected.size || pipelineRunning();
  $("analyze").textContent = pipelineRunning() ? "Analysis running…" : `Analyze ${selected.size || ""} topic${selected.size === 1 ? "" : "s"}`;
}

$("topics").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-topic]");
  if (tr) togglePick(tr.dataset.topic);
});
$("picked").addEventListener("click", (e) => {
  const chip = e.target.closest("span[data-topic]");
  if (chip) togglePick(chip.dataset.topic);
});
$("per-seed").addEventListener("change", renderPicker);

$("analyze").addEventListener("click", async () => {
  $("analyze-error").textContent = "";
  const res = await fetch("/api/pipeline", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topics: [...selected], perSeed: Number($("per-seed").value) }),
  });
  if (!res.ok) {
    $("analyze-error").textContent = (await res.json().catch(() => ({}))).error || `Error ${res.status}`;
    return;
  }
  planDismissed = false;
  document.querySelector('[data-view="gaps"]').disabled = false;
  setView("gaps");
});
$("p-stop").addEventListener("click", () => fetch("/api/pipeline/stop", { method: "POST" }));
$("p-show").addEventListener("click", () => { planDismissed = false; renderPlan(pipeline); });
$("plan-close").addEventListener("click", () => { planDismissed = true; $("plan").hidden = true; });

// ---------- pipeline progress + course of action ----------

let pipeline = null, planDismissed = false;
const RUNNING = ["starting", "demand", "classifying", "advising"];
const pipelineRunning = () => pipeline && RUNNING.includes(pipeline.phase)
  && Date.now() / 1000 - (pipeline.updated_at || 0) < 600;

function onPipeline(p) {
  const wasRunning = pipelineRunning();
  pipeline = p;
  document.querySelector('[data-view="gaps"]').disabled = false;
  if (pipelineRunning() && !wasRunning && view !== "gaps") setView("gaps");
  renderPipeline(p);
  renderPicker();
  if (p.advice && !planDismissed) renderPlan(p);
}

function renderPipeline(p) {
  const phase = pipelineRunning() || !RUNNING.includes(p.phase) ? p.phase : "stopped";
  $("p-phase").textContent = phase;
  $("p-phase").className = "phase " + phase;
  $("p-seeds").textContent = (p.seeds || []).join(" · ");
  const pct = p.phase === "done" ? 100 : p.total ? ((p.done || 0) / p.total) * 90 : 5;
  $("p-bar").style.width = pct + "%";
  $("p-stop").hidden = !pipelineRunning();
  $("p-show").hidden = !p.advice;
  const icon = { pending: "·", running: "◉", done: "✓" };
  $("p-queue").innerHTML = (p.queue || []).map((q) =>
    `<li class="${q.status}"><span><span class="st">${icon[q.status] || ""}</span>${esc(q.phrase)}</span>
       ${q.gap_type ? `<span class="gt ${q.gap_type}">${q.gap_type.replace("_", " ")}</span>` : ""}</li>`).join("")
    + (p.no_demand || []).map((s) => `<li class="pending"><span><span class="st">○</span>${esc(s)}</span><span class="gt content_gap">no searches yet</span></li>`).join("");
  const lines = [...(p.log || [])];
  if (p.error) lines.push("ERROR: " + p.error);
  $("p-log").textContent = lines.join("\n");
  $("p-log").scrollTop = 1e9;
}

const ACTION_LABEL = { make_now: "make now", consider: "consider", watch: "watch", skip: "skip" };
const URGENCY_LABEL = { today: "today", this_week: "this week", anytime: "anytime", "recheck daily": "recheck daily" };

function renderPlan(p) {
  const a = p.advice;
  if (!a) return;
  $("plan").hidden = false;
  $("plan-title").textContent = `What to make from: ${(p.seeds || []).join(", ")}`;
  $("plan-summary").textContent = a.summary;
  $("plan-cards").innerHTML = a.recommendations.map((r) => {
    const ev = r.evidence || {};
    return `<div class="card ${r.action}">
      <div class="top"><span class="badge ${r.action}">${ACTION_LABEL[r.action]}</span>
        ${r.urgency && r.urgency !== "-" ? `<span class="urg">${URGENCY_LABEL[r.urgency] || esc(r.urgency)}</span>` : ""}
        <span class="gt ${r.gap_type}">${esc(r.gap_type.replace("_", " "))}</span></div>
      <div class="phrase">${esc(r.phrase)}</div>
      <div class="meta">from topic “${esc(r.seed)}”${r.category ? " · " + esc(r.category) : ""}${r.bluesky_people ? ` · ${r.bluesky_people} people on Bluesky` : ""}</div>
      <div class="ev">
        <div><b>${ev.relevant_shorts ?? "–"}</b><i>shorts</i></div>
        <div><b>${ev.relevant_shortish ?? "–"}</b><i>1-3 min</i></div>
        <div><b>${ev.relevant_long ?? "–"}</b><i>long</i></div>
        <div><b>${ev.best_long_views == null ? "–" : compact(ev.best_long_views)}</b><i>best long</i></div>
        <div><b>#${(ev.best_rank ?? 0) + 1}</b><i>suggest pos</i></div>
      </div>
      <p class="why">${esc(r.why)}</p>
      ${r.short_title ? `<div class="idea"><b>Short idea:</b> ${esc(r.short_title)}<br><q>${esc(r.hook)}</q></div>` : ""}
    </div>`;
  }).join("");
  $("plan-watch").innerHTML = a.watch?.length
    ? `<div class="watchlist"><h3>Watch list — early buzz, no searches yet</h3><ul>${a.watch.map((w) =>
        `<li><span class="badge watch">watch</span> <b>${esc(w.seed)}</b> <span class="dim">${esc(w.why)}</span></li>`).join("")}</ul></div>`
    : "";
}

const compact = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n));
renderPicker();

// ---------- runs: start fresh or load one from history ----------

async function loadRuns() {
  const r = await fetch("/api/runs").then((x) => x.json()).catch(() => null);
  if (!r) return;
  const sel = $("run-history");
  sel.innerHTML = r.runs.length
    ? r.runs.map((run) => {
        const d = run.id.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d).*/, "$3.$2. $4:$5");
        const label = `${d} · ${run.lang} · ${run.topics} topics · ${run.top.join(", ")}`;
        return `<option value="${run.id}" ${run.id === r.current ? "selected" : ""}>${esc(label)}</option>`;
      }).join("")
    : `<option value="">no saved runs yet</option>`;
  const busy = r.listening || state?.phase === "listening" || state?.phase === "labeling";
  $("run-new").disabled = $("run-load").disabled = busy;
  $("run-new").textContent = busy ? "Run in progress…" : "Start new run";
}

$("run-new").addEventListener("click", async () => {
  $("run-error").textContent = "";
  const res = await fetch("/api/listen", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seconds: Number($("run-seconds").value), lang: state?.lang || "en" }),
  });
  if (!res.ok) $("run-error").textContent = (await res.json().catch(() => ({}))).error || `Error ${res.status}`;
  selected.clear(); renderPicker();
  planDismissed = true; $("plan").hidden = true;  // the old plan belongs to another run
  loadRuns();
});

$("run-load").addEventListener("click", async () => {
  const id = $("run-history").value;
  if (!id) return;
  $("run-error").textContent = "";
  const res = await fetch("/api/runs/load", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id }),
  });
  if (!res.ok) { $("run-error").textContent = (await res.json().catch(() => ({}))).error || `Error ${res.status}`; return; }
  selected.clear(); renderPicker();
  planDismissed = true; $("plan").hidden = true;  // the old plan belongs to another run
  lastPhase = null;  // so the loaded (finished) run opens in the Topics view
});

loadRuns();
setInterval(loadRuns, 10000);
