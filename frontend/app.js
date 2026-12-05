// J.A.R.V.I.S frontend: the circuit sphere, a conversation log, and voice.
// With the offline voice packages installed, the Python backend listens for
// "Hey Jarvis", transcribes and speaks on its own, and streams what happens to
// this page over /ws. Without them, the browser's Web Speech API is used.

import { CoreSphere } from "/sphere.js";

const $ = (id) => document.getElementById(id);
const els = {
  core: $("core"), coreHit: $("core-hit"),
  youCap: $("caption-you"), jarvisCap: $("caption-jarvis"),
  statusLine: $("status-line"), stateText: $("state-text"), stateMeta: $("state-meta"), meter: $("meter-fill"),
  form: $("composer"), input: $("input"), mic: $("mic"),
  wake: $("wake-toggle"), voice: $("voice-toggle"),
  log: $("log"), examples: $("examples"), clearLog: $("clear-log"),
  logPanel: $("log-panel"), logToggle: $("log-toggle"),
  timers: $("timers"), notice: $("notice"),
  roServer: $("ro-server"), roAI: $("ro-ai"), roVoice: $("ro-voice"), clock: $("clock"),
};

const ICON = {
  x: '<svg viewBox="0 0 24 24"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
  external: '<svg viewBox="0 0 24 24"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>',
};

const session = localStorage.getItem("jarvis-session") || crypto.randomUUID();
localStorage.setItem("jarvis-session", session);
els.wake.checked = localStorage.getItem("jarvis-wake") === "1";
els.voice.checked = localStorage.getItem("jarvis-voice") !== "0";

const sphere = new CoreSphere(els.core);

// Jarvis's mood tints the core
const MOOD_COLOR = {
  happy: [255, 172, 92], calm: [255, 172, 92], amused: [255, 150, 70], excited: [255, 205, 95],
  proud: [255, 200, 110], curious: [110, 210, 225], sassy: [255, 110, 165], affectionate: [255, 135, 175],
  sad: [110, 150, 255], worried: [185, 160, 255], annoyed: [255, 85, 65], bored: [175, 165, 145],
};
// Each form has a base colour (and shape); moods pull it toward the mood's colour
let baseColor = [255, 172, 92];
let lastMood = "calm";
function applyMood(mood) {
  if (mood && MOOD_COLOR[mood]) lastMood = mood;
  const t = MOOD_COLOR[lastMood] || baseColor;
  const pull = lastMood === "calm" || lastMood === "happy" ? 0 : 0.45;
  sphere.setColor(baseColor.map((c, i) => Math.round(c + (t[i] - c) * pull)));
  els.core.title = `Feeling ${lastMood}`;
}
window.jarvisCore = sphere; // handy from the devtools console

// ---------- State ----------
const STATE_TEXT = {
  idle: "Standing by",
  wake: "Waiting for “Jarvis”",
  offline: "Say “Hey Jarvis”",
  loading: "Loading voice models",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};
let state = "idle";
let offlineVoice = false; // true when the backend runs the wake word and Whisper
let serverState = "off";
let pulseRAF = 0;
let serverVoice = false; // the backend speaks with its own (neural) voice
const SPHERE_STATE = { offline: "wake", loading: "thinking" };
function setState(next) {
  state = next;
  sphere.setState(SPHERE_STATE[next] || next);
  els.statusLine.dataset.state = SPHERE_STATE[next] || next;
  if (next !== "speaking") cancelAnimationFrame(pulseRAF);
  els.stateText.textContent = STATE_TEXT[next];
  els.mic.setAttribute("aria-pressed", String(next === "listening"));
  if (next !== "listening" && next !== "speaking") setLevel(0);
}
function setLevel(v) {
  sphere.setLevel(v);
  els.meter.style.transform = `scaleX(${Math.min(1, v * 1.4).toFixed(3)})`;
}

function notify(text) {
  els.notice.textContent = text;
  els.notice.classList.add("show");
  clearTimeout(notify.t);
  notify.t = setTimeout(() => els.notice.classList.remove("show"), 3200);
}

// ---------- Clock & status ----------
const timeFmt = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit" });
function tick() { els.clock.textContent = timeFmt.format(new Date()); }
tick();
setInterval(tick, 10_000);

function setReadout(el, cls, label, title) {
  el.className = `readout ${cls}`;
  el.querySelector("span").textContent = label;
  el.title = title;
}
async function checkStatus() {
  try {
    const t0 = performance.now();
    const data = await (await fetch("/api/status")).json();
    setReadout(els.roServer, "ok", `Online ${Math.round(performance.now() - t0)} ms`, "Backend connected");
    if (data.brain === "local") setReadout(els.roAI, "ok", "AI local", `Offline model ${data.model} (Ollama)`);
    else if (data.ai) setReadout(els.roAI, "ok", "AI cloud", `Claude model ${data.model}`);
    else setReadout(els.roAI, "warn", "AI off", "Start Ollama for an offline brain, or add an Anthropic API key");
    setOfflineVoice(data.voice || {});
    serverVoice = Boolean(data.tts);
    if (!checkStatus.moodSet) { applyMood(data.mood); checkStatus.moodSet = true; }
  } catch {
    setReadout(els.roServer, "bad", "Offline", "Backend not reachable");
    setReadout(els.roAI, "bad", "AI off", "Backend not reachable");
    setReadout(els.roVoice, "bad", "Voice", "Backend not reachable");
  }
}
checkStatus();
setInterval(checkStatus, 30_000);

// ---------- Log ----------
const stamp = () => timeFmt.format(new Date());
function addEntry(who, text, opts = {}) {
  els.examples.hidden = true;
  const entry = document.createElement("div");
  entry.className = `entry ${who === "You" ? "you" : "jarvis"}${opts.error ? " error" : ""}`;
  const head = document.createElement("div");
  head.className = "entry-head";
  const name = document.createElement("span");
  name.textContent = who;
  if (who !== "You") name.className = "who-jarvis";
  const meta = document.createElement("span");
  meta.textContent = opts.meta ? `${opts.meta} · ${stamp()}` : stamp();
  head.append(name, meta);
  const body = document.createElement("div");
  body.className = "entry-body";
  body.textContent = text;
  entry.append(head, body);
  els.log.append(entry);
  els.log.scrollTop = els.log.scrollHeight;
  return entry;
}

function renderCard(entry, card) {
  if (!card) return;
  const el = document.createElement("div");
  el.className = "card";
  if (card.type === "weather") {
    const temp = document.createElement("div");
    temp.className = "weather-temp";
    temp.textContent = `${card.temp}°`;
    const info = document.createElement("div");
    info.textContent = card.place;
    const sub = document.createElement("span");
    sub.className = "sub mono";
    sub.textContent = `${card.sky} · H\u00a0${card.high}°\u00a0L\u00a0${card.low}° · ${card.wind}\u00a0km/h`;
    info.append(sub);
    el.append(temp, info);
  } else if (card.type === "wiki") {
    if (card.image) {
      const img = document.createElement("img");
      img.src = card.image;
      img.alt = "";
      el.append(img);
    }
    const info = document.createElement("div");
    const link = document.createElement("a");
    link.href = card.url || "#";
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = card.title;
    link.insertAdjacentHTML("beforeend", ICON.external);
    const sub = document.createElement("span");
    sub.className = "sub";
    sub.textContent = "Wikipedia";
    info.append(link, sub);
    el.append(info);
  } else if (card.type === "notes") {
    const list = document.createElement("ol");
    list.className = "notes-list";
    for (const n of card.notes) {
      const li = document.createElement("li");
      li.textContent = n.text;
      list.append(li);
    }
    el.append(list);
  } else {
    return;
  }
  entry.append(el);
}

els.clearLog.addEventListener("click", () => {
  els.log.querySelectorAll(".entry").forEach((e) => e.remove());
  els.examples.hidden = false;
  fetch("/api/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "reset", session }) });
});
els.examples.addEventListener("click", (e) => {
  if (e.target.matches("button")) send(e.target.textContent);
});
els.logToggle.addEventListener("click", () => {
  const open = els.logPanel.classList.toggle("open");
  els.logToggle.setAttribute("aria-expanded", String(open));
});

// ---------- Actions from the backend ----------
function runAction(action, entry) {
  if (!action) return;
  if (action.type === "open_url") {
    const host = new URL(action.url).hostname.replace(/^www\./, "");
    const win = window.open(action.url, "_blank", "noopener");
    if (!win) {
      const a = document.createElement("a");
      a.className = "link-btn";
      a.href = action.url;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = `Open ${host}`;
      a.insertAdjacentHTML("beforeend", ICON.external);
      entry.append(a);
      notify(`The browser blocked the new tab. Use “Open ${host}” in the log`);
    }
  } else if (action.type === "timer") {
    startTimer(action.seconds, action.label);
  }
}

// ---------- Timers ----------
function fmt(secs) {
  const h = Math.floor(secs / 3600), m = Math.floor((secs % 3600) / 60), s = secs % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(s).padStart(2, "0")}`;
}
function startTimer(seconds, label, { silent = false } = {}) {
  const end = Date.now() + seconds * 1000;
  const el = document.createElement("div");
  el.className = "timer";
  const time = document.createElement("b");
  const name = document.createElement("span");
  name.textContent = `Timer ${label}`;
  const close = document.createElement("button");
  close.setAttribute("aria-label", "Cancel timer");
  close.innerHTML = ICON.x;
  el.append(time, name, close);
  els.timers.append(el);
  const iv = setInterval(update, 250);
  close.onclick = () => { clearInterval(iv); el.remove(); };
  update();
  if (window.Notification && Notification.permission === "default") Notification.requestPermission();

  function update() {
    const left = Math.max(0, Math.round((end - Date.now()) / 1000));
    time.textContent = fmt(left);
    if (left > 0) return;
    clearInterval(iv);
    el.classList.add("done");
    name.textContent = `Timer ${label} done`;
    chime();
    const msg = `Boss, your ${label} timer is done.`;
    addEntry("Jarvis", msg, { meta: "timer" });
    showCaption("", msg);
    if (!silent) speak(msg); // offline voice: the server says it
    if (window.Notification?.permission === "granted") new Notification("J.A.R.V.I.S", { body: msg });
    setTimeout(() => el.remove(), 60_000);
  }
}
function chime() {
  try {
    const ctx = new AudioContext();
    [0, 0.18].forEach((t, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine";
      o.frequency.value = i ? 1174.7 : 880;
      g.gain.setValueAtTime(0.0001, ctx.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.12, ctx.currentTime + t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t + 0.6);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + t);
      o.stop(ctx.currentTime + t + 0.65);
    });
  } catch { /* audio not allowed yet */ }
}

// ---------- Captions ----------
function showCaption(you, jarvis) {
  els.youCap.textContent = you;
  els.jarvisCap.textContent = jarvis;
}

// ---------- Talking to the backend ----------
let busy = false;
async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  busy = true;
  stopSpeaking();
  stopRecognition();
  addEntry("You", text);
  showCaption(text, "");
  setState("thinking");
  els.stateMeta.textContent = "";
  try {
    const res = await fetch("/api/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, session, speak: serverVoice && els.voice.checked }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    els.stateMeta.textContent = `${data.skill} ${data.ms} ms`;
    applyMood(data.mood);
    const entry = addEntry("Jarvis", data.reply, { meta: data.mood ? `feeling ${data.mood}` : `${data.skill} ${data.ms} ms`, error: data.skill === "error" });
    renderCard(entry, data.card);
    runAction(data.action, entry);
    showCaption(text, data.reply);
    if (!serverVoice) await speak(data.reply); // otherwise the server speaks it
  } catch (err) {
    const msg = "I can't reach my server. Is the backend running?";
    addEntry("Jarvis", msg, { error: true, meta: String(err.message || err) });
    showCaption(text, msg);
    setReadout(els.roServer, "bad", "Offline", "Backend not reachable");
  } finally {
    busy = false;
    resumeListening();
  }
}

els.form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = els.input.value;
  els.input.value = "";
  send(text);
});

// ---------- Voice out ----------
let voice = null;
function pickVoice() {
  const voices = speechSynthesis.getVoices().filter((v) => v.lang.startsWith("en"));
  const prefs = ["Google UK English Male", "Daniel", "Microsoft Ryan", "Microsoft George", "Arthur", "Google UK English", "en-GB"];
  voice = prefs.map((p) => voices.find((v) => v.name.includes(p) || v.lang === p)).find(Boolean) || voices[0] || null;
}
if ("speechSynthesis" in window) {
  pickVoice();
  speechSynthesis.onvoiceschanged = pickVoice;
}

// speechSynthesis gives no audio samples, so the speaking level follows word
// boundaries: each word kicks the level up and it decays between words.
let speakRAF = 0;
function speak(text) {
  return new Promise((resolve) => {
    if (!els.voice.checked || !("speechSynthesis" in window) || !text) return resolve();
    pauseListening();
    const u = new SpeechSynthesisUtterance(text);
    if (voice) u.voice = voice;
    u.rate = 1.02;
    u.pitch = 0.92;
    let level = 0, kick = 0;
    const loop = () => {
      kick *= 0.88;
      level += (Math.min(1, 0.35 + kick + Math.random() * 0.15) - level) * 0.3;
      setLevel(level * 0.8);
      speakRAF = requestAnimationFrame(loop);
    };
    u.onstart = () => { setState("speaking"); loop(); };
    u.onboundary = () => { kick = 0.6 + Math.random() * 0.3; };
    const done = () => { cancelAnimationFrame(speakRAF); setLevel(0); resolve(); };
    u.onend = done;
    u.onerror = done;
    speechSynthesis.speak(u);
  });
}
function stopSpeaking() {
  if (serverVoice && state === "speaking") fetch("/api/stop", { method: "POST" }).catch(() => {});
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  cancelAnimationFrame(speakRAF);
}

// ---------- Microphone level (drives the sphere while listening) ----------
let micStream = null, micCtx = null, micRAF = 0;
async function startMeter() {
  if (micStream) return;
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    micCtx = new AudioContext();
    const analyser = micCtx.createAnalyser();
    analyser.fftSize = 512;
    micCtx.createMediaStreamSource(micStream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    let smooth = 0;
    const loop = () => {
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (const v of data) sum += v * v;
      const rms = Math.sqrt(sum / data.length);
      smooth += (Math.min(1, rms * 9) - smooth) * 0.35;
      if (state === "listening") setLevel(smooth);
      micRAF = requestAnimationFrame(loop);
    };
    loop();
  } catch { /* level meter is a nicety; recognition still works */ }
}
function stopMeter() {
  cancelAnimationFrame(micRAF);
  micStream?.getTracks().forEach((t) => t.stop());
  micCtx?.close();
  micStream = micCtx = null;
}

// ---------- Voice in ----------
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
let mode = "off"; // off | command | wake

if (!Recognition) {
  els.wake.disabled = true; // re-enabled for the offline wake word in setOfflineVoice
  els.mic.disabled = true;
  els.mic.title = "Voice input needs Chrome, Edge or Safari";
}

function startRecognition(nextMode) {
  if (!Recognition) return notify("Voice input needs Chrome, Edge or Safari. You can still type");
  stopRecognition();
  mode = nextMode;
  rec = new Recognition();
  rec.lang = navigator.language?.startsWith("en") ? navigator.language : "en-IN";
  rec.interimResults = true;
  rec.continuous = nextMode === "wake";

  rec.onstart = () => {
    setState(nextMode === "wake" ? "wake" : "listening");
    if (nextMode === "command") startMeter();
  };
  rec.onresult = (e) => {
    let interim = "", final = "";
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript;
      if (e.results[i].isFinal) final += t; else interim += t;
    }
    if (mode === "command") {
      showCaption(final || interim, "");
      if (final) { stopRecognition(); send(final); }
    } else if (mode === "wake" && final && /\bjarvis\b/i.test(final)) {
      const rest = final.replace(/^.*?\bjarvis\b[,.!?]?\s*/i, "").trim();
      stopRecognition();
      if (rest.split(/\s+/).length >= 2) send(rest);
      else acknowledge().then(() => startRecognition("command"));
    }
  };
  rec.onerror = (e) => {
    if (e.error === "not-allowed" || e.error === "service-not-allowed") {
      notify("Microphone access is blocked. Allow it in the site settings");
      els.wake.checked = false;
      localStorage.setItem("jarvis-wake", "0");
      mode = "off";
    } else if (e.error === "no-speech" && mode === "command") {
      notify("I didn't hear anything");
    }
  };
  rec.onend = () => {
    rec = null;
    stopMeter();
    if (mode === "command") mode = "off";
    if (!busy && state !== "speaking") resumeListening();
  };
  try { rec.start(); } catch { /* already started */ }
}

function stopRecognition() {
  stopMeter();
  if (!rec) return;
  const r = rec;
  rec = null;
  r.onend = null;
  try { r.abort(); } catch { /* ignore */ }
}
function pauseListening() { stopRecognition(); }
function resumeListening() {
  if (busy) return;
  if (offlineVoice) { setState(serverState === "loading" ? "loading" : "offline"); return; }
  if (els.wake.checked && Recognition) startRecognition("wake");
  else { mode = "off"; setState("idle"); }
}
async function acknowledge() {
  const lines = ["Yes, Boss?", "At your service.", "Go ahead."];
  const line = lines[Math.floor(Math.random() * lines.length)];
  showCaption("", line);
  await speak(line);
}

function toggleTalk() {
  if (offlineVoice) { listenOffline(); return; }
  if (state === "speaking") { stopSpeaking(); resumeListening(); return; }
  if (state === "thinking") return;
  if (mode === "command") { stopRecognition(); resumeListening(); return; }
  startRecognition("command");
}

els.coreHit.addEventListener("click", toggleTalk);
els.mic.addEventListener("click", toggleTalk);
document.addEventListener("keydown", (e) => {
  const typing = document.activeElement === els.input;
  if (e.code === "Space" && !typing && !e.repeat && !(e.target instanceof HTMLButtonElement)) {
    e.preventDefault();
    toggleTalk();
  }
  if (e.key === "Escape") { stopSpeaking(); stopRecognition(); resumeListening(); }
  if (e.key === "/" && !typing) { e.preventDefault(); els.input.focus(); }
});
els.wake.addEventListener("change", () => {
  localStorage.setItem("jarvis-wake", els.wake.checked ? "1" : "0");
  resumeListening();
});
els.voice.addEventListener("change", () => {
  localStorage.setItem("jarvis-voice", els.voice.checked ? "1" : "0");
  if (!els.voice.checked) stopSpeaking();
});

// ---------- Start ----------
setState("idle");
if (els.wake.checked) resumeListening();

// ---------- Offline voice (runs in the Python backend) ----------
function setOfflineVoice(v) {
  const was = offlineVoice;
  offlineVoice = Boolean(v.enabled);
  if (v.enabled) {
    setReadout(els.roVoice, "ok", "Voice offline", `Wake word “Hey Jarvis”, speech recognition with Whisper ${v.whisper}, all on this computer`);
  } else if (v.state === "error") {
    setReadout(els.roVoice, "bad", "Voice error", v.error || "Offline voice failed to start");
  } else {
    setReadout(els.roVoice, "warn", "Voice browser", `Offline voice is off: ${v.error || "not installed"}. Using the browser's speech recognition`);
  }
  els.wake.closest("label").hidden = offlineVoice; // the server always listens for the wake word
  if (offlineVoice) {
    els.mic.disabled = false;
    els.mic.title = "Talk (Space). Or just say “Hey Jarvis”";
    if (!was) { stopRecognition(); if (!busy && state !== "speaking") resumeListening(); }
  }
}

// The server's voice has no audio samples here, so fake a talking rhythm
function pulseSpeech() {
  cancelAnimationFrame(pulseRAF);
  const t0 = performance.now();
  const loop = (t) => {
    const k = (t - t0) / 1000;
    setLevel(0.35 + 0.25 * Math.abs(Math.sin(k * 7.3)) * (0.6 + 0.4 * Math.sin(k * 2.1)));
    pulseRAF = requestAnimationFrame(loop);
  };
  pulseRAF = requestAnimationFrame(loop);
}

async function listenOffline() {
  stopSpeaking();
  const res = await fetch("/api/voice/listen", { method: "POST" }).then((r) => r.json()).catch(() => null);
  if (!res?.ok) notify(res?.error || "Offline voice isn't ready yet");
}

function onServerEvent(ev) {
  if (ev.type === "state") {
    serverState = ev.state;
    if (busy && ev.source !== "typed") return; // a typed command is in flight; the browser owns the sphere
    if (ev.state === "idle") setState(offlineVoice ? "offline" : "idle");
    else if (ev.state === "loading") setState("loading");
    else if (ev.state === "error") { notify(ev.error || "Offline voice stopped"); checkStatus(); }
    else if (STATE_TEXT[ev.state]) {
      if (ev.state === "listening") {
        sphere.surge?.();
        if (ev.why !== "follow-up") showCaption("", "");
        els.stateMeta.textContent = { "follow-up": "Go on, no need to say Jarvis", interrupted: "Interrupted, go ahead", confirm: "Say yes or no" }[ev.why] || "";
      }
      setState(ev.state);
      if (ev.state === "speaking") { sphere.surge?.(); pulseSpeech(); }
    }
  } else if (ev.type === "level") {
    if (state === "speaking") cancelAnimationFrame(pulseRAF); // real voice levels beat the fake rhythm
    if (state === "listening" || state === "speaking") setLevel(ev.level);
  } else if (ev.type === "heard") {
    addEntry("You", ev.text, { meta: "voice" });
    showCaption(ev.text, "");
  } else if (ev.type === "reply") {
    els.stateMeta.textContent = `${ev.skill} ${ev.ms} ms`;
    applyMood(ev.mood);
    const entry = addEntry("Jarvis", ev.reply, { meta: ev.mood ? `feeling ${ev.mood}` : `${ev.skill} ${ev.ms} ms`, error: ev.skill === "error" });
    renderCard(entry, ev.card);
    if (ev.action?.type === "timer") startTimer(ev.action.seconds, ev.action.label, { silent: true });
    showCaption(ev.heard, ev.reply);
  }
}

function connectEvents() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (m) => { try { onServerEvent(JSON.parse(m.data)); } catch { /* ignore bad frames */ } };
  ws.onopen = () => checkStatus();
  ws.onclose = () => setTimeout(connectEvents, 2000);
}
connectEvents();
