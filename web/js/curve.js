import { translate } from "./i18n.js";
// Éditeur de courbes de phrase (vélocité cible 1–127 par phrase).
// Clic : ajouter un point · glisser : déplacer ou tracer · Maj+clic : supprimer.

const PAD = { l: 34, r: 10, t: 10, b: 18 };

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function interpolate(points, x) {
  if (!points.length) return null;
  if (points.length === 1) return points[0].y;
  if (x <= points[0].x) return points[0].y;
  const last = points[points.length - 1];
  if (x >= last.x) return last.y;
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i], b = points[i + 1];
    if (x >= a.x && x <= b.x) return a.y + ((x - a.x) / (b.x - a.x || 1)) * (b.y - a.y);
  }
  return last.y;
}

export class CurveEditor {
  constructor(canvas, { height = 180, onChange } = {}) {
    this.cv = canvas;
    this.h = height;
    this.onChange = onChange;
    this.phrases = [[]];
    this.index = 0;
    this.drag = null;
    this.meta = [];
    canvas.style.touchAction = "none";
    canvas.addEventListener("pointerdown", (e) => this.down(e));
    canvas.addEventListener("pointermove", (e) => this.move(e));
    canvas.addEventListener("pointerup", () => this.up());
    canvas.addEventListener("pointercancel", () => this.up());
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  setCount(n) {
    n = Math.max(1, n);
    while (this.phrases.length < n) this.phrases.push([]);
    if (this.phrases.length > n) this.phrases.length = n;
    this.index = Math.min(this.index, n - 1);
    this.draw();
  }

  set(phrases, meta = []) {
    this.phrases = phrases.map((pts) => (pts || []).map((p) => ({ x: +p.x, y: +p.y })).sort((a, b) => a.x - b.x));
    if (!this.phrases.length) this.phrases = [[]];
    this.meta = meta;
    this.index = 0;
    this.draw();
  }

  /** Courbes à envoyer au serveur ; phrases non dessinées = [] (aucun effet). */
  value() { return this.phrases.map((pts) => pts.map(({ x, y }) => ({ x: +x.toFixed(4), y: Math.round(y) }))); }
  hasCurves() { return this.phrases.some((p) => p.length >= 2); }
  go(delta) { this.index = Math.max(0, Math.min(this.phrases.length - 1, this.index + delta)); this.draw(); }
  resetCurrent() { this.phrases[this.index] = []; this.forgetMeta(); this.changed(); }
  /** La phrase courante a été modifiée à la main : son origine (« générée ») n'est plus valable. */
  forgetMeta() { this.meta = (this.meta || []).filter((m) => m.phrase !== this.index); }
  resetAll() { this.phrases = this.phrases.map(() => []); this.meta = []; this.changed(); }
  changed() { this.draw(); this.onChange?.(); }

  coords(e) {
    const r = this.cv.getBoundingClientRect();
    const iw = r.width - PAD.l - PAD.r, ih = this.h - PAD.t - PAD.b;
    const x = Math.max(0, Math.min(1, (e.clientX - r.left - PAD.l) / iw));
    const y = Math.max(1, Math.min(127, Math.round(127 - ((e.clientY - r.top - PAD.t) / ih) * 126)));
    return { x, y };
  }

  nearest(pts, x, y) {
    const r = this.cv.getBoundingClientRect();
    const iw = r.width - PAD.l - PAD.r, ih = this.h - PAD.t - PAD.b;
    let best = -1, bestD = 10;
    pts.forEach((p, i) => {
      const d = Math.hypot((p.x - x) * iw, ((p.y - y) / 126) * ih);
      if (d < bestD) { bestD = d; best = i; }
    });
    return best;
  }

  down(e) {
    const { x, y } = this.coords(e);
    const pts = this.phrases[this.index];
    const near = this.nearest(pts, x, y);
    if (e.shiftKey) {
      if (near >= 0) { pts.splice(near, 1); this.forgetMeta(); this.changed(); }
      return;
    }
    this.cv.setPointerCapture(e.pointerId);
    if (near >= 0) {
      this.drag = { mode: "move", point: pts[near] };
    } else {
      const p = { x, y };
      pts.push(p);
      pts.sort((a, b) => a.x - b.x);
      this.drag = { mode: "draw", last: p };
    }
    this.draw();
  }

  move(e) {
    if (!this.drag) return;
    const { x, y } = this.coords(e);
    const pts = this.phrases[this.index];
    if (this.drag.mode === "move") {
      this.drag.point.x = x;
      this.drag.point.y = y;
      pts.sort((a, b) => a.x - b.x);
    } else if (Math.abs(this.drag.last.x - x) > 0.015) {
      const p = { x, y };
      pts.push(p);
      pts.sort((a, b) => a.x - b.x);
      this.drag.last = p;
    }
    this.draw();
  }

  up() {
    if (!this.drag) return;
    this.drag = null;
    this.forgetMeta();
    this.changed();
  }

  draw() {
    const cv = this.cv;
    const w = cv.clientWidth;
    if (!w) return;
    const H = this.h, dpr = window.devicePixelRatio || 1;
    cv.width = w * dpr;
    cv.height = H * dpr;
    cv.style.height = `${H}px`;
    const ctx = cv.getContext("2d");
    ctx.scale(dpr, dpr);
    const iw = w - PAD.l - PAD.r, ih = H - PAD.t - PAD.b;
    const X = (x) => PAD.l + x * iw;
    const Y = (v) => PAD.t + (1 - (v - 1) / 126) * ih;
    ctx.fillStyle = css("--surface-2");
    ctx.fillRect(0, 0, w, H);
    ctx.font = "10px ui-monospace, Menlo, monospace";
    for (const v of [1, 32, 64, 96, 127]) {
      ctx.strokeStyle = css("--border");
      ctx.beginPath(); ctx.moveTo(PAD.l, Y(v)); ctx.lineTo(w - PAD.r, Y(v)); ctx.stroke();
      ctx.fillStyle = css("--muted");
      ctx.fillText(String(v), 4, Y(v) + 3);
    }
    ctx.fillText(translate("début de phrase"), PAD.l, H - 4);
    ctx.textAlign = "right";
    ctx.fillText(translate("fin"), w - PAD.r, H - 4);
    ctx.textAlign = "left";
    const pts = this.phrases[this.index] || [];
    if (pts.length >= 2) {
      ctx.strokeStyle = css("--accent");
      ctx.lineWidth = 2;
      ctx.beginPath();
      for (let px = 0; px <= iw; px += 2) {
        const v = interpolate(pts, px / iw);
        px ? ctx.lineTo(X(px / iw), Y(v)) : ctx.moveTo(X(0), Y(v));
      }
      ctx.stroke();
      ctx.lineWidth = 1;
    } else {
      ctx.fillStyle = css("--muted");
      ctx.font = "12px -apple-system, sans-serif";
      ctx.fillText(pts.length ? translate("Ajoutez au moins un second point") : translate("Phrase non dessinée : vélocités inchangées par la courbe"), PAD.l + 8, PAD.t + ih / 2);
    }
    for (const p of pts) {
      ctx.fillStyle = css("--surface");
      ctx.strokeStyle = css("--accent");
      ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(X(p.x), Y(p.y), 4, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }
    ctx.lineWidth = 1;
  }
}
