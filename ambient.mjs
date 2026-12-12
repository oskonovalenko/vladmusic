// ambient.mjs — dependency-free helpers for cover/video ambient backgrounds.
// Framework-agnostic ES module: use it from React, Vue, Svelte or plain JS.
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

/* 1) PALETTE: 2–3 dominant colours from a tiny canvas. Never throws:
      on CORS / decode errors it resolves with a neutral fallback ({ok:false}). */
export async function extractPalette(src, { count = 3, size = 32 } = {}) {
  const fallback = { ok: false, colors: Array.from({ length: count }, () => ({ h: 0, s: 0 })) };
  try {
    const img = await new Promise((res, rej) => {
      const i = new Image();
      i.crossOrigin = "anonymous";           // required to read pixels of remote images
      i.onload = () => res(i); i.onerror = rej; i.src = src;
    });
    const c = document.createElement("canvas");
    c.width = c.height = size;
    const x = c.getContext("2d", { willReadFrequently: true });
    x.drawImage(img, 0, 0, size, size);
    const d = x.getImageData(0, 0, size, size).data;   // throws if the canvas is tainted
    const bins = Array.from({ length: 12 }, () => ({ w: 0, h: 0, s: 0 }));
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i] / 255, g = d[i + 1] / 255, b = d[i + 2] / 255;
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, df = mx - mn;
      if (df < 0.08) continue;                          // skip greys
      const sat = df / (1 - Math.abs(2 * l - 1));
      const h = (((mx === r ? ((g - b) / df) % 6 : mx === g ? (b - r) / df + 2 : (r - g) / df + 4) * 60) + 360) % 360;
      const w = sat * (1 - Math.abs(2 * l - 1)) + 0.01, B = bins[Math.floor(h / 30) % 12];
      B.w += w; B.h += h * w; B.s += sat * w;
    }
    const all = bins.filter(b => b.w > 0).map(b => ({ w: b.w, h: b.h / b.w, s: b.s / b.w * 100 })).sort((a, b) => b.w - a.w);
    const out = [];
    for (const c2 of all) {
      if (out.length >= count || c2.w < all[0].w * 0.12) break;
      if (out.every(o => { const dd = Math.abs(o.h - c2.h) % 360; return Math.min(dd, 360 - dd) >= 35; })) out.push(c2);
    }
    if (!out.length) return fallback;
    return { ok: true, colors: out.map(c2 => ({ h: Math.round(c2.h), s: Math.round(clamp(c2.s, 40, 92)) })) };
  } catch { return fallback; }
}

/* 2) MUTED CONTRAST: desaturate + darken so white UI text stays readable. */
export const soften = ({ h, s }, { sat = 0.55, light = 30 } = {}) =>
  `hsl(${h} ${Math.round(s < 12 ? s : s * sat)}% ${light}%)`;

export function meshGradient(colors, { sat = 0.55, light = 34, base = 12 } = {}) {
  const [a, b = a, c = b] = colors.length ? colors : [{ h: 0, s: 0 }];
  return [
    `radial-gradient(120% 75% at 12% 0%, ${soften(a, { sat, light })}, transparent 62%)`,
    `radial-gradient(100% 70% at 92% 28%, ${soften(b, { sat, light: light - 4 })}, transparent 58%)`,
    `radial-gradient(120% 80% at 40% 105%, ${soften(c, { sat, light: light - 6 })}, transparent 62%)`,
    `hsl(${a.h} ${Math.round(a.s * 0.3)}% ${base}%)`,
  ].join(",");
}

/* 3) BASS METER (Web Audio). Call start() from a user gesture / first "play";
      call tick() every animation frame. Returns a smoothed 0..1 level. */
export function createBassMeter(audio, { fft = 512, bins = 4, smooth = 0.12 } = {}) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  let ctx, an, buf, level = 0;
  const init = () => {
    if (ctx) return true;
    try {
      ctx = new Ctx();
      const src = ctx.createMediaElementSource(audio);   // once per <audio> element
      an = ctx.createAnalyser(); an.fftSize = fft; an.smoothingTimeConstant = 0.75;
      src.connect(an); an.connect(ctx.destination);
      buf = new Uint8Array(an.frequencyBinCount);
      return true;
    } catch { ctx = null; return false; }
  };
  return {
    start() { if (init() && ctx.state === "suspended") ctx.resume(); },
    tick() {
      let raw = 0.1;                                      // gentle "breathing" floor when idle
      if (an && !audio.paused) {
        an.getByteFrequencyData(buf);
        let sum = 0; for (let i = 0; i < bins; i++) sum += buf[i];
        raw = clamp((sum / bins / 255 - 0.42) * 3);
      }
      level += (raw - level) * smooth;                    // lerp = no jumps
      return level;
    },
  };
}

/* 4) VIDEO AMBIENT MODE: draw <video> into a 32x18 canvas ~12 fps.
      Stretch the canvas behind the player with CSS (see below).
      Pixel readback (onEdgeColor) fails silently on tainted video → keep palette gradient. */
export function startVideoAmbient(video, canvas, { w = 32, h = 18, fps = 12, onEdgeColor } = {}) {
  canvas.width = w; canvas.height = h;
  const cx = canvas.getContext("2d", { willReadFrequently: true });
  let raf, last = 0, avg = null;
  const loop = t => {
    raf = requestAnimationFrame(loop);
    if (t - last < 1000 / fps || video.readyState < 2) return;
    last = t;
    try { cx.drawImage(video, 0, 0, w, h); } catch { return; }   // drawing never needs CORS…
    if (!onEdgeColor) return;
    try {                                                           // …reading pixels does
      const d = cx.getImageData(0, 0, w, h).data;
      let r = 0, g = 0, b = 0, n = 0;
      const at = (x, y) => { const i = (y * w + x) * 4; r += d[i]; g += d[i + 1]; b += d[i + 2]; n++; };
      for (let x = 0; x < w; x++) { at(x, 0); at(x, h - 1); }
      for (let y = 1; y < h - 1; y++) { at(0, y); at(w - 1, y); }
      const now = [r / n, g / n, b / n];
      avg = avg ? avg.map((v, k) => v + (now[k] - v) * 0.25) : now;   // smoothing
      onEdgeColor(avg.map(Math.round));
    } catch { /* tainted: ignore */ }
  };
  raf = requestAnimationFrame(loop);
  return () => cancelAnimationFrame(raf);
}

/* CSS to pair with it:
   .ambient-canvas{position:absolute;inset:0;width:100%;height:100%;z-index:-1;pointer-events:none;
     filter:blur(70px) saturate(1.4);transform:scale(1.2);opacity:0;transition:opacity .6s}
   .player.video-mode .ambient-canvas{opacity:.6}
   .backdrop{transition:opacity .6s,background .6s}   // cover <-> video cross-fade

   Usage (React):
     useEffect(() => { extractPalette(coverUrl).then(p => setBg(meshGradient(p.colors))) }, [coverUrl]);
     const meter = useMemo(() => createBassMeter(audioRef.current), []);   // meter.start() on first play
     rAF: el.style.setProperty("--bass", meter.tick().toFixed(3));   // glow: box-shadow 0 0 calc(40px + var(--bass)*30px) …
     useEffect(() => startVideoAmbient(videoRef.current, canvasRef.current), [videoUrl]);
*/
