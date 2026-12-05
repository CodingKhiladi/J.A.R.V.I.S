// The Jarvis core: a sphere of amber circuit traces drawn on a canvas.
//
// Four parts, each with its own motion: a pulsing inner core (the energy
// signature), two rings orbiting it, the main shell of PCB-style traces, and
// outer half-bands with semicircle arcs. Geometry is generated once from a
// seed. Each frame the
// points are rotated, projected with perspective, faded by depth and stroked
// in a few batches. A blurred low-resolution copy is added on top for bloom.

const TAU = Math.PI * 2;

function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function fromLatLon(lat, lon, r) {
  const c = Math.cos(lat);
  return [r * c * Math.cos(lon), r * Math.sin(lat), r * c * Math.sin(lon)];
}

// A trace that walks over a sphere in 45° steps, like a route on a circuit board.
function walkTrace(rand, { r, lat, lon, steps, step, dirs, turn = 0.28, latMin = -1.45, latMax = 1.45 }) {
  const pts = [];
  let d = Math.floor(rand() * dirs.length);
  pts.push(fromLatLon(lat, lon, r));
  for (let i = 0; i < steps; i++) {
    if (rand() < turn) d = (d + (rand() < 0.5 ? 1 : dirs.length - 1)) % dirs.length;
    const [dl, dn] = dirs[d];
    const nlat = lat + dl * step;
    if (nlat < latMin || nlat > latMax) { d = (d + dirs.length / 2) % dirs.length; continue; }
    lat = nlat;
    lon += (dn * step) / Math.max(0.25, Math.cos(lat));
    pts.push(fromLatLon(lat, lon, r));
  }
  return pts;
}

const DIRS8 = [[0, 1], [1, 1], [1, 0], [1, -1], [0, -1], [-1, -1], [-1, 0], [-1, 1]];
const DIRS6 = [0, 1, 2, 3, 4, 5].map((k) => [Math.sin((k * TAU) / 6), Math.cos((k * TAU) / 6)]);

function buildGeometry(seed = 7) {
  const rand = rng(seed);
  const traces = []; // { pts: Float32Array, layer, phase, reveal, pad }

  const add = (pts, layer, pad = true) => {
    if (pts.length < 2) return;
    traces.push({
      pts: Float32Array.from(pts.flat()),
      layer,
      phase: rand() * TAU,
      group: Math.floor(rand() * 4),
      reveal: rand() * 0.75,
      pad,
      spark: (layer === "shell" || layer === "outer" || layer === "core") && rand() < 0.22,
      speed: 0.25 + rand() * 0.5,
    });
  };

  // Main shell: dense circuit routes
  for (let i = 0; i < 300; i++) {
    add(walkTrace(rand, {
      r: 1, lat: Math.asin(rand() * 2 - 1), lon: rand() * TAU,
      steps: 6 + Math.floor(rand() * 26), step: 0.032 + rand() * 0.02, dirs: DIRS8,
    }), "shell");
  }

  // Outer shell, part 4: two half-bands (top and bottom, on opposite sides)
  // and semicircle arcs running pole to pole. They turn against the main shell.
  for (let band = 0; band < 2; band++) {
    const sign = band === 0 ? 1 : -1;
    const base = band === 0 ? 0 : Math.PI;
    for (let i = 0; i < 70; i++) {
      const lat = sign * (0.62 + rand() * 0.42);
      add(walkTrace(rand, {
        r: 1.13 + rand() * 0.07, lat, lon: base + rand() * Math.PI * 0.85,
        steps: 10 + Math.floor(rand() * 30), step: 0.03,
        dirs: [[0, 1], [0.35, 1], [0, 1], [-0.35, 1]], turn: 0.45,
        latMin: sign > 0 ? 0.5 : -1.2, latMax: sign > 0 ? 1.2 : -0.5,
      }), "outer");
    }
  }
  for (let i = 0; i < 12; i++) {
    const r = 1.08 + rand() * 0.14;
    const lon = (i < 6 ? -0.5 : Math.PI - 0.5) + rand() * 1.0;
    const lat0 = -1.35 + rand() * 0.3, lat1 = 1.05 + rand() * 0.3;
    const pts = [];
    for (let a = lat0; a <= lat1; a += 0.04) pts.push(fromLatLon(a, lon, r));
    add(pts, "outer", false);
  }

  // Inner core: a tight hexagonal mesh
  for (let i = 0; i < 240; i++) {
    add(walkTrace(rand, {
      r: 0.44 + rand() * 0.04, lat: Math.asin(rand() * 2 - 1), lon: rand() * TAU,
      steps: 5 + Math.floor(rand() * 14), step: 0.07, dirs: DIRS6, turn: 0.5,
    }), "core", false);
  }

  // Gimbal rings: two rings close around the core, each a few strands with
  // gauge ticks, on their own precessing axes. They hold the core in place.
  for (const layer of ["orbitA", "orbitB"]) {
    const base = layer === "orbitA" ? 0.6 : 0.7;
    for (let i = 0; i < 4; i++) {
      const r = base + i * 0.014;
      let a = rand() * TAU;
      const end = a + TAU * (0.82 + rand() * 0.18);
      while (a < end) {
        const len = 0.9 + rand() * 2.4;
        const pts = [];
        for (let t = 0; t <= len; t += 0.03) pts.push([r * Math.cos(a + t), 0, r * Math.sin(a + t)]);
        add(pts, layer, false);
        a += len + 0.06 + rand() * 0.2;
      }
    }
    const outer = base + 3 * 0.014;
    for (let k = 0; k < 48; k++) {
      const a = (k / 48) * TAU;
      const len = k % 6 === 0 ? 0.07 : 0.03;
      add([[outer * Math.cos(a), 0, outer * Math.sin(a)],
           [(outer + len) * Math.cos(a), 0, (outer + len) * Math.sin(a)]], layer, false);
    }
  }

  // Rings, part 2. Both lie in their local XZ plane; the rotor sets their tilt.
  // Ring A: a wide band of parallel arcs around the equator.
  for (let i = 0; i < 16; i++) {
    const r = 1.0 + i * 0.019 + rand() * 0.01;
    let a = rand() * TAU;
    const end = a + TAU * (0.55 + rand() * 0.45);
    while (a < end) {
      const len = 0.3 + rand() * 1.6;
      const pts = [];
      for (let t = 0; t <= len; t += 0.035) {
        const wob = rand() < 0.04 ? (rand() - 0.5) * 0.04 : 0;
        pts.push([(r + wob) * Math.cos(a + t), (rand() - 0.5) * 0.012, (r + wob) * Math.sin(a + t)]);
      }
      add(pts, "ringA", false);
      a += len + 0.05 + rand() * 0.4;
    }
  }

  return traces;
}

// Embers: faint motes in a loose shell around the sphere, each on its own slow orbit.
function buildEmbers(seed = 11, count = 90) {
  const rand = rng(seed);
  return Array.from({ length: count }, () => ({
    lat: Math.asin(rand() * 2 - 1), lon: rand() * TAU,
    r: 1.1 + rand() * 0.45, drift: (rand() - 0.5) * 0.25,
    tw: rand() * TAU, twRate: 0.8 + rand() * 2.2, size: 0.6 + rand() * 1.1,
  }));
}

const LAYER = {
  core:  { alpha: 1, width: 0.9 },
  orbitA: { alpha: 1, width: 1.5 },
  orbitB: { alpha: 1, width: 1.5 },
  ringA: { alpha: 0.95, width: 1 },
  ringB: { alpha: 1, width: 1.1 },
  shell: { alpha: 0.68, width: 1 },
  outer: { alpha: 0.75, width: 1 },
};

// Per state: brightness, the speed of each of the four parts, and the core's pulse.
const STATES = {
  idle:      { energy: 0.62, spin: 0.06, outerSpin: 0.05, ringSpin: 0.22, ring2Spin: -0.30, coreSpin: 0.10, pulseRate: 1.6, pulseAmt: 0.03, flicker: 0.10, expand: 0, gimbal: 0.35, precess: 0.12, surge: 6.0, flow: 0.35 },
  wake:      { energy: 0.72, spin: 0.08, outerSpin: 0.07, ringSpin: 0.32, ring2Spin: -0.45, coreSpin: 0.18, pulseRate: 2.2, pulseAmt: 0.04, flicker: 0.14, expand: 0, gimbal: 0.55, precess: 0.18, surge: 3.5, flow: 0.5 },
  listening: { energy: 0.95, spin: 0.10, outerSpin: 0.09, ringSpin: 0.45, ring2Spin: -0.60, coreSpin: 0.30, pulseRate: 3.0, pulseAmt: 0.05, flicker: 0.20, expand: 0.02, gimbal: 0.8, precess: 0.25, surge: 2.6, flow: 0.8 },
  thinking:  { energy: 0.90, spin: 0.45, outerSpin: 0.30, ringSpin: 1.60, ring2Spin: -2.20, coreSpin: 1.40, pulseRate: 5.0, pulseAmt: 0.06, flicker: 0.35, expand: 0, gimbal: 2.4, precess: 0.7, surge: 0.9, flow: 2.2 },
  speaking:  { energy: 1.00, spin: 0.12, outerSpin: 0.10, ringSpin: 0.50, ring2Spin: -0.70, coreSpin: 0.40, pulseRate: 2.4, pulseAmt: 0.04, flicker: 0.18, expand: 0.01, gimbal: 0.9, precess: 0.3, surge: 2.0, flow: 1.0 },
};

export class CoreSphere {
  constructor(canvas, { color = [255, 172, 92] } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.glow = document.createElement("canvas");
    this.gctx = this.glow.getContext("2d");
    this.lines = document.createElement("canvas");
    this.lctx = this.lines.getContext("2d");
    this.color = [...color];
    this.colorTarget = [...color];
    this.traces = buildGeometry();
    this.embers = buildEmbers();
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.state = "idle";
    this.p = { ...STATES.idle };
    this.level = 0;
    this.levelTarget = 0;
    this.angles = { flow: 0, spin: 0.6, outer: 0, ring: 0, ring2: 1.3, core: 0, pulse: 0, gA: 0, gB: 2, prec: 0 };
    // The core's stability is a damped spring: surges knock it off balance and
    // it fights its way back to rest. x is the displacement, v the velocity.
    this.spring = { x: 0, v: 0 };
    this.jitter = [0, 0, 0];
    this.nextSurge = 2.6;
    this.waves = []; // shockwaves released when the core surges
    this.start = performance.now();
    this.last = this.start;
    this.canFilter = "filter" in this.gctx;
    this.buf = new Float32Array(4096 * 3);

    // The cursor: the sphere leans toward it, glows when it's over the core and
    // takes a hit when clicked. mx/my run from -1 to 1 across the canvas.
    this.mouse = { x: 0, y: 0, tx: 0, ty: 0, hover: 0, hoverT: 0 };
    if (!this.reduced) {
      window.addEventListener("pointermove", (e) => this.pointer(e));
      document.addEventListener("pointerleave", () => { this.mouse.tx = this.mouse.ty = 0; this.mouse.hoverT = 0; });
    }
    canvas.parentElement?.addEventListener("pointerdown", (e) => {
      this.pointer(e);
      if (this.mouse.hoverT) this.surge(0.9);
    });

    new ResizeObserver(() => this.resize()).observe(canvas);
    this.resize();
    this.frame = this.frame.bind(this);
    requestAnimationFrame(this.frame);
  }

  setState(state) { if (STATES[state]) this.state = state; }
  // Fade the whole sphere to a new colour (Jarvis's mood)
  setColor(rgb) { this.colorTarget = [...rgb]; }
  setLevel(v) {
    v = Math.max(0, Math.min(1, v));
    if (v - this.levelTarget > 0.35) this.surge(0.5 * v);
    this.levelTarget = v;
  }

  pointer(e) {
    const r = this.canvas.getBoundingClientRect();
    const dx = (e.clientX - (r.left + r.width / 2)) / (r.width / 2);
    const dy = (e.clientY - (r.top + r.height / 2)) / (r.height / 2);
    const m = this.mouse;
    m.tx = Math.max(-1, Math.min(1, dx));
    m.ty = Math.max(-1, Math.min(1, dy));
    const radius = 0.62 * Math.min(r.width, r.height) / Math.max(r.width, r.height);
    m.hoverT = Math.hypot(dx * (r.width / Math.max(r.width, r.height)), dy * (r.height / Math.max(r.width, r.height))) < radius ? 1 : 0;
  }

  // Knock the core off balance; it settles on its own.
  surge(strength = 1) {
    if (this.reduced) return;
    this.spring.v += (Math.random() < 0.5 ? -1 : 1) * 1.6 * strength;
    this.waves.push({ age: 0, power: Math.min(1, 0.4 + strength * 0.6) });
  }

  resize() {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const { width, height } = this.canvas.getBoundingClientRect();
    this.w = Math.max(1, Math.round(width * dpr));
    this.h = Math.max(1, Math.round(height * dpr));
    this.dpr = dpr;
    for (const c of [this.canvas, this.lines]) { c.width = this.w; c.height = this.h; }
    this.glow.width = Math.ceil(this.w / 4);
    this.glow.height = Math.ceil(this.h / 4);
  }

  frame(now) {
    const dt = Math.min(0.05, (now - this.last) / 1000);
    this.last = now;
    const t = (now - this.start) / 1000;
    const target = STATES[this.state];
    const k = 1 - Math.exp(-dt * 3.2);
    for (const key in target) this.p[key] += (target[key] - this.p[key]) * k;
    this.level += (this.levelTarget - this.level) * (1 - Math.exp(-dt * 14));
    const kc = 1 - Math.exp(-dt * 1.5);
    for (let i = 0; i < 3; i++) this.color[i] += (this.colorTarget[i] - this.color[i]) * kc;
    const m = this.mouse, km = 1 - Math.exp(-dt * 4);
    m.x += (m.tx - m.x) * km;
    m.y += (m.ty - m.y) * km;
    m.hover += (m.hoverT - m.hover) * (1 - Math.exp(-dt * 6));

    const motion = this.reduced ? 0.25 : 1;
    this.angles.spin += this.p.spin * dt * motion;
    this.angles.outer += this.p.outerSpin * dt * motion;
    this.angles.ring += this.p.ringSpin * dt * motion;
    this.angles.ring2 += this.p.ring2Spin * dt * motion;
    this.angles.core += this.p.coreSpin * dt * motion;
    this.angles.pulse += this.p.pulseRate * dt * motion;
    this.angles.gA += this.p.gimbal * dt * motion;
    this.angles.gB -= this.p.gimbal * 1.3 * dt * motion;
    this.angles.prec += this.p.precess * dt * motion;
    this.angles.flow += this.p.flow * dt * motion;

    // Stability spring: stiff, under-damped, so the core shudders and then locks.
    const sp = this.spring;
    const a = -55 * sp.x - 3.2 * sp.v;
    sp.v += a * dt;
    sp.x += sp.v * dt;
    const unrest = Math.min(1, Math.abs(sp.x) * 4 + Math.abs(sp.v) * 0.25);
    this.unrest = unrest;
    for (let i = 0; i < 3; i++) this.jitter[i] = (Math.random() - 0.5) * unrest * 0.12;
    if (t > this.nextSurge) {
      this.surge(0.6 + Math.random() * 0.6);
      const every = this.p.surge;
      this.nextSurge = t + every * (0.6 + Math.random() * 0.8);
    }
    for (const w of this.waves) w.age += dt;
    this.waves = this.waves.filter((w) => w.age < 1.6);

    this.draw(t);
    requestAnimationFrame(this.frame);
  }

  draw(t) {
    const { w, h, lctx, ctx, gctx, glow } = this;
    const [cr, cg, cb] = this.color.map(Math.round);
    const size = Math.min(w, h) * 0.31 * (1 + this.p.expand + this.level * 0.045);
    const mo = this.mouse;
    const cx = w / 2 + mo.x * w * 0.012, cy = h / 2 + mo.y * h * 0.012;
    const f = 4.2; // perspective distance in sphere radii
    const intro = this.reduced ? 1 : Math.min(1, t / 2.2);
    const energy = this.p.energy + this.level * 0.35 + mo.hover * 0.22;

    lctx.setTransform(1, 0, 0, 1, 0, 0);
    lctx.clearRect(0, 0, w, h);
    lctx.globalCompositeOperation = "lighter";
    lctx.lineCap = "round";
    lctx.lineJoin = "round";

    // Four parts, four motions:
    //   core   pulses (scale and brightness) and tumbles on its own axis
    //   gimbals two rings around the core; surges shove them, they pull it back
    //   rings  spin in their own planes; their tilt wobbles like a gyroscope
    //   shell  turns slowly on a tilted axis
    //   outer  half-bands turn the other way and breathe in and out
    const tilt = 0.32;
    const beat = Math.sin(this.angles.pulse);
    const corePulse = 0.5 + 0.5 * beat;
    const wobble = this.reduced ? 0 : 1;
    const sx = this.spring.x, unrest = this.unrest || 0, jit = this.jitter;
    const rot = {
      core: this.rotor(this.angles.core + jit[0], tilt + 0.4 + jit[1], 0.3 + jit[2]),
      // Gimbals: spin in-plane, precess around the core, and get shoved by surges.
      orbitA: this.rotor(this.angles.gA, 1.1 + sx * 0.6 + jit[1] * 2, this.angles.prec + jit[2]),
      orbitB: this.rotor(this.angles.gB, -0.55 - sx * 0.5 + jit[0] * 2, -this.angles.prec * 1.4 + 1.9 + jit[1]),
      ringA: this.rotor(this.angles.ring, 0.14 + 0.06 * Math.sin(t * 0.37) * wobble, -0.06 + 0.04 * Math.sin(t * 0.23) * wobble),
      ringB: this.rotor(this.angles.ring2, 0.05 + 0.1 * Math.sin(t * 0.29 + 1) * wobble, 1.05 + 0.05 * Math.sin(t * 0.17) * wobble),
      shell: this.rotor(this.angles.spin, tilt, 0),
      outer: this.rotor(-this.angles.outer, tilt, 0.08),
    };
    // Lean the whole sphere toward the cursor
    const lean = this.rotor(mo.x * 0.42, -mo.y * 0.36, 0);
    for (const key in rot) rot[key] = mul(lean, rot[key]);
    const scale = {
      core: 1 + this.p.pulseAmt * beat + this.level * 0.12 + sx * 0.35,
      orbitA: 1 - sx * 0.12,
      orbitB: 1 + sx * 0.12,
      ringA: 1,
      ringB: 1 + this.level * 0.04,
      shell: 1,
      outer: 1 + 0.018 * Math.sin(t * 0.8) * wobble + this.level * 0.05,
    };
    const glowOf = { core: 0.85 + 0.55 * corePulse + unrest * 0.9, orbitA: 1.3 + unrest * 0.8, orbitB: 1.3 + unrest * 0.8, ringA: 1, ringB: 1, shell: 1, outer: 1 };

    // Segments are collected into shared paths keyed by layer, depth bucket and
    // flicker group, so a frame costs about sixty strokes however many traces there are.
    const paths = new Map();
    const pads = [new Path2D(), new Path2D(), new Path2D()];
    const sparks = [new Path2D(), new Path2D(), new Path2D()];
    const flowT = this.angles.flow;
    const padR = 1.6 * this.dpr;
    const bucketOf = (z) => (z < -0.25 ? 0 : z < 0.35 ? 1 : 2);
    const pathFor = (layer, b, g) => {
      const key = `${layer}|${b}|${g}`;
      let p = paths.get(key);
      if (!p) { p = new Path2D(); paths.set(key, p); }
      return p;
    };

    for (const trace of this.traces) {
      const R = rot[trace.layer];
      const sc = scale[trace.layer];
      const pts = trace.pts;
      const n = pts.length / 3;
      const shown = Math.max(0, Math.min(1, (intro - trace.reveal) / 0.25));
      if (shown <= 0) continue;
      const count = Math.max(2, Math.ceil(n * shown));
      const buf = n * 3 > this.buf.length ? (this.buf = new Float32Array(n * 3)) : this.buf;

      for (let i = 0; i < count; i++) {
        const x = pts[i * 3] * sc, y = pts[i * 3 + 1] * sc, z = pts[i * 3 + 2] * sc;
        const rx = R[0] * x + R[1] * y + R[2] * z;
        const ry = R[3] * x + R[4] * y + R[5] * z;
        const rz = R[6] * x + R[7] * y + R[8] * z;
        const s = f / (f - rz);
        buf[i * 3] = cx + rx * s * size;
        buf[i * 3 + 1] = cy - ry * s * size;
        buf[i * 3 + 2] = rz;
      }

      let current = -1, path = null;
      for (let i = 0; i < count - 1; i++) {
        const b = bucketOf((buf[i * 3 + 2] + buf[i * 3 + 5]) / 2);
        if (b !== current) {
          current = b;
          path = pathFor(trace.layer, b, trace.group);
          path.moveTo(buf[i * 3], buf[i * 3 + 1]);
        }
        path.lineTo(buf[i * 3 + 3], buf[i * 3 + 4]);
      }

      // A pulse of light running along the trace
      if (trace.spark && shown >= 1 && count > 4) {
        const head = ((flowT * trace.speed + trace.phase) % 1) * (count - 1);
        const hi = Math.floor(head);
        const lo = Math.max(0, hi - 3);
        if (hi > lo) {
          const sp = sparks[bucketOf(buf[hi * 3 + 2])];
          sp.moveTo(buf[lo * 3], buf[lo * 3 + 1]);
          for (let i = lo + 1; i <= hi; i++) sp.lineTo(buf[i * 3], buf[i * 3 + 1]);
        }
      }

      if (trace.pad && shown >= 1) {
        const i = (count - 1) * 3;
        pads[bucketOf(buf[i + 2])].rect(buf[i] - padR / 2, buf[i + 1] - padR / 2, padR, padR);
      }
    }

    const depthAlpha = [0.2, 0.5, 1];
    for (const [key, path] of paths) {
      const [layer, b, g] = key.split("|");
      const L = LAYER[layer];
      const fl = Math.min(0.8, this.p.flicker + (layer === "core" ? unrest * 0.5 : 0));
      const flick = 1 - fl * (0.5 + 0.5 * Math.sin(t * (2.3 + unrest * 30) + g * 1.7));
      lctx.strokeStyle = `rgba(${cr},${cg},${cb},${Math.min(1, depthAlpha[b] * energy * flick * L.alpha * glowOf[layer])})`;
      lctx.lineWidth = L.width * this.dpr;
      lctx.stroke(path);
    }
    pads.forEach((p, b) => {
      lctx.fillStyle = `rgba(${cr},${cg},${cb},${Math.min(1, depthAlpha[b] * energy)})`;
      lctx.fill(p);
    });

    lctx.lineWidth = 1.8 * this.dpr;
    sparks.forEach((p, b) => {
      lctx.strokeStyle = `rgba(255,196,128,${Math.min(1, [0.1, 0.4, 0.85][b] * energy * intro)})`;
      lctx.stroke(p);
    });

    // Embers
    const em = new Path2D();
    const emDim = new Path2D();
    const eR = rot.outer;
    for (const e of this.embers) {
      const lon = e.lon + flowT * e.drift;
      const x0 = Math.cos(e.lat) * Math.cos(lon) * e.r * scale.outer;
      const y0 = Math.sin(e.lat) * e.r * scale.outer;
      const z0 = Math.cos(e.lat) * Math.sin(lon) * e.r * scale.outer;
      const rz = eR[6] * x0 + eR[7] * y0 + eR[8] * z0;
      const s2 = f / (f - rz);
      const px = cx + (eR[0] * x0 + eR[1] * y0 + eR[2] * z0) * s2 * size;
      const py = cy - (eR[3] * x0 + eR[4] * y0 + eR[5] * z0) * s2 * size;
      const tw = 0.5 + 0.5 * Math.sin(t * e.twRate + e.tw);
      const rad = e.size * this.dpr * (0.6 + tw * 0.6);
      (tw > 0.6 && rz > -0.2 ? em : emDim).rect(px - rad / 2, py - rad / 2, rad, rad);
    }
    lctx.fillStyle = `rgba(${cr},${cg},${cb},${0.85 * energy * intro})`;
    lctx.fill(em);
    lctx.fillStyle = `rgba(${cr},${cg},${cb},${0.3 * energy * intro})`;
    lctx.fill(emDim);

    this.drawBrackets(t, cx, cy, size, energy, intro, scale.outer + this.spring.x * 0.25);

    // Faint concentric rings facing the viewer, inside the core
    lctx.lineWidth = 0.8 * this.dpr;
    for (let i = 0; i < 7; i++) {
      const rr = size * (0.26 + i * 0.035) * scale.core * (1 + Math.sin(t * 0.7 + i) * 0.006);
      lctx.strokeStyle = `rgba(${cr},${cg},${cb},${(0.2 + 0.2 * corePulse) * energy * intro})`;
      lctx.beginPath();
      const a0 = this.angles.core * (i % 2 ? 1 : -1) + i;
      lctx.arc(cx, cy, rr, a0, a0 + TAU * (0.55 + (i % 3) * 0.15));
      lctx.stroke();
    }

    // Shockwaves: a ring of energy the core sheds as it stabilises
    for (const w of this.waves) {
      const k = w.age / 1.6;
      const rr = size * (0.5 + k * 0.85);
      const a = (1 - k) * (1 - k) * 0.55 * w.power * energy;
      lctx.lineWidth = (1.5 - k) * this.dpr;
      lctx.strokeStyle = `rgba(${cr},${cg},${cb},${a})`;
      lctx.beginPath();
      lctx.ellipse(cx, cy, rr, rr * 0.96, 0, 0, TAU);
      lctx.stroke();
    }

    // Compose: dark base, wide bloom, tight bloom, crisp lines, hot centre
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalCompositeOperation = "source-over";
    ctx.clearRect(0, 0, w, h);

    if (this.canFilter) {
      gctx.setTransform(1, 0, 0, 1, 0, 0);
      gctx.clearRect(0, 0, glow.width, glow.height);
      gctx.filter = "blur(6px)";
      gctx.drawImage(this.lines, 0, 0, glow.width, glow.height);
      gctx.filter = "none";
      ctx.globalCompositeOperation = "lighter";
      ctx.globalAlpha = 0.55 + this.level * 0.3;
      ctx.drawImage(glow, 0, 0, w, h);
      ctx.globalAlpha = 0.9;
      ctx.filter = `blur(${1.2 * this.dpr}px)`;
      ctx.drawImage(this.lines, 0, 0);
      ctx.filter = "none";
    }
    ctx.globalCompositeOperation = "lighter";
    ctx.globalAlpha = 1;
    ctx.drawImage(this.lines, 0, 0);

    const heat = (0.08 + energy * 0.08 + corePulse * 0.08 + unrest * 0.25 + this.level * 0.25) * intro;
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, size * 0.5 * scale.core);
    g.addColorStop(0, `rgba(255,214,160,${heat})`);
    g.addColorStop(1, "rgba(255,170,90,0)");
    ctx.fillStyle = g;
    ctx.fillRect(cx - size, cy - size, size * 2, size * 2);
    ctx.globalCompositeOperation = "source-over";
  }

  // Outer brackets: instrument-style half-circles facing the viewer. Two sets
  // turn in opposite directions; each has a main arc with gauge ticks, a thin
  // companion arc, segmented data bars, end caps and a sweeping highlight.
  drawBrackets(t, cx, cy, size, energy, intro, sc) {
    const { lctx, dpr } = this;
    const [cr, cg, cb] = this.color.map(Math.round);
    const ink = (a) => `rgba(${cr},${cg},${cb},${Math.min(1, a * energy * intro)})`;
    const th1 = -this.angles.outer * 1.6 + 0.35;
    const th2 = this.angles.outer * 2.4 + this.angles.flow * 0.05 - 0.5;

    const arc = (r, a0, a1, width, alpha) => {
      lctx.lineWidth = width * dpr;
      lctx.strokeStyle = ink(alpha);
      lctx.beginPath();
      lctx.arc(cx, cy, r, a0, a1);
      lctx.stroke();
    };

    // Set 1: two big brackets, left and right
    const R1 = size * 1.26 * sc;
    const span1 = 1.15; // half-span in radians (~130° each)
    const ticks = new Path2D(), majors = new Path2D();
    for (let side = 0; side < 2; side++) {
      const mid = th1 + side * Math.PI;
      const a0 = mid - span1, a1 = mid + span1;
      arc(R1, a0, a1, 1.3, 0.7);
      arc(R1 + 7 * dpr, a0 + 0.12, a1 - 0.12, 0.7, 0.35);
      for (let a = a0; a <= a1 + 1e-6; a += 0.052) {
        const k = Math.round((a - a0) / 0.052);
        const major = k % 5 === 0;
        const r0 = R1 - (major ? 10 : 5) * dpr;
        const p = major ? majors : ticks;
        p.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0);
        p.lineTo(cx + Math.cos(a) * (R1 - 1.5 * dpr), cy + Math.sin(a) * (R1 - 1.5 * dpr));
      }
      // End caps
      for (const a of [a0, a1]) {
        majors.moveTo(cx + Math.cos(a) * (R1 - 14 * dpr), cy + Math.sin(a) * (R1 - 14 * dpr));
        majors.lineTo(cx + Math.cos(a) * (R1 + 10 * dpr), cy + Math.sin(a) * (R1 + 10 * dpr));
      }
      // Sweeping highlight running along the bracket and back
      const sweep = mid + Math.sin(t * 0.9 + side * 2) * span1 * 0.92;
      arc(R1, sweep - 0.09, sweep + 0.09, 2.4, 1);
      arc(R1, sweep - 0.22, sweep + 0.22, 1.6, 0.45);
    }
    lctx.lineWidth = 0.8 * dpr;
    lctx.strokeStyle = ink(0.45);
    lctx.stroke(ticks);
    lctx.lineWidth = 1.2 * dpr;
    lctx.strokeStyle = ink(0.8);
    lctx.stroke(majors);

    // Set 2: shorter outer brackets made of data blocks, top and bottom
    const R2 = size * 1.4 * sc;
    for (let side = 0; side < 2; side++) {
      const mid = th2 + side * Math.PI + Math.PI / 2;
      const n = 22;
      const span2 = 0.62;
      for (let i = 0; i < n; i++) {
        const a = mid - span2 + (i / (n - 1)) * span2 * 2;
        // Blocks light up in a moving pattern, like a level readout
        const lit = 0.5 + 0.5 * Math.sin(i * 0.9 - t * (1.5 + this.p.flow) + side * 3);
        const len = 0.022;
        arc(R2, a - len, a + len, 3.2, 0.12 + lit * 0.55);
      }
      arc(R2 + 9 * dpr, mid - span2 * 0.6, mid + span2 * 0.6, 0.7, 0.3);
      arc(R2 - 8 * dpr, mid - span2 - 0.08, mid - span2 + 0.08, 1, 0.6);
      arc(R2 - 8 * dpr, mid + span2 - 0.08, mid + span2 + 0.08, 1, 0.6);
    }
  }

  // Rotation matrix: yaw (Y), then pitch (X), then roll (Z).
  rotor(yaw, pitch, roll) {
    const cy = Math.cos(yaw), sy = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);
    const cr = Math.cos(roll), sr = Math.sin(roll);
    // Ry
    const a = [cy, 0, sy, 0, 1, 0, -sy, 0, cy];
    // Rx
    const b = [1, 0, 0, 0, cp, -sp, 0, sp, cp];
    // Rz
    const c = [cr, -sr, 0, sr, cr, 0, 0, 0, 1];
    return mul(c, mul(b, a));
  }
}

function mul(a, b) {
  const o = new Array(9);
  for (let i = 0; i < 3; i++)
    for (let j = 0; j < 3; j++)
      o[i * 3 + j] = a[i * 3] * b[j] + a[i * 3 + 1] * b[3 + j] + a[i * 3 + 2] * b[6 + j];
  return o;
}

