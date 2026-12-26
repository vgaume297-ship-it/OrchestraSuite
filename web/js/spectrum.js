import { translate } from "./i18n.js";
// Graphique spectral (canvas) : axe des fréquences logarithmique, axe des dB.
// Sert l'affichage de la référence (phase 1), puis la comparaison et la courbe
// corrigée (phases 3 et 4).

const PAD = { l: 50, r: 16, t: 22, b: 34 };
const TICKS = [20, 30, 50, 100, 200, 300, 500, 1000, 2000, 3000, 5000, 10000, 20000];

function css(name, fallback) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
}

/** Couleur d'un jeton CSS, résolue pour le canvas (qui n'y connaît rien). */
export function cssVar(name, fallback = "#2f5bd3") { return css(name, fallback); }

const tickLabel = (f) => (f >= 1000 ? `${f / 1000}k` : String(f));

/**
 * Vue « Broad » (B1) : 4 barres — graves, bas-médiums, haut-médiums, aigus —
 * avec l'écart signé moyen avant et après correction (données C5).
 *
 * ``{labels, before, after}`` : mêmes unités (dB), valeurs nulles acceptées.
 */
export function drawBroad(canvas, { labels = [], before = [], after = [] } = {}) {
  const box = canvas.getBoundingClientRect();
  const w = Math.max(240, Math.round(box.width || canvas.parentElement?.clientWidth || 640));
  const h = Math.max(160, Math.round(box.height || 300));
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const surface = css("--surface", "#fff");
  const line = css("--line", "#e4e1db");
  const muted = css("--muted", "#8a857c");
  ctx.fillStyle = surface;
  ctx.fillRect(0, 0, w, h);

  const vals = [...before, ...after].filter(Number.isFinite);
  if (!labels.length || !vals.length) return;
  const peak = Math.max(...vals.map(Math.abs), 1);
  const stepY = niceStep(peak * 2, 5);
  const hi = Math.ceil(peak / stepY) * stepY;
  const lo = -hi;

  const pad = { l: 50, r: 16, t: 22, b: 44 };
  const innerW = w - pad.l - pad.r;
  const innerH = h - pad.t - pad.b;
  const Y = (db) => pad.t + (1 - (db - lo) / (hi - lo)) * innerH;

  ctx.font = `11px ${css("--font", "system-ui")}`;
  ctx.textBaseline = "middle";
  ctx.strokeStyle = line;
  ctx.fillStyle = muted;
  ctx.lineWidth = 1;
  for (let db = lo; db <= hi + 1e-9; db += stepY) {
    const y = Math.round(Y(db)) + 0.5;
    ctx.globalAlpha = Math.abs(db) < 1e-9 ? 1 : 0.7;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.textAlign = "right";
    ctx.fillText(`${db > 0 ? "+" : ""}${Number(db.toFixed(2))}`, pad.l - 7, y);
  }
  ctx.textAlign = "right";
  ctx.fillText("dB", pad.l - 7, 11);

  const groupW = innerW / labels.length;
  const barW = Math.min(46, groupW * 0.3);
  const beforeColor = css("--muted", "#8a857c");
  const afterColor = css("--accent", "#2f5bd3");
  labels.forEach((lab, i) => {
    const cx = pad.l + groupW * (i + 0.5);
    [["before", before[i], beforeColor, -1], ["after", after[i], afterColor, 1]].forEach(([kind, v, col, side]) => {
      if (!Number.isFinite(v)) return;
      const x = cx + side * (barW / 2 + 2) - (side > 0 ? 0 : barW);
      const y0 = Y(0);
      const y1 = Y(v);
      ctx.fillStyle = col;
      ctx.globalAlpha = kind === "before" ? 0.45 : 0.95;
      ctx.fillRect(x, Math.min(y0, y1), barW, Math.max(1, Math.abs(y1 - y0)));
      ctx.globalAlpha = 1;
      ctx.fillStyle = muted;
      ctx.textAlign = "center";
      ctx.fillText(`${v > 0 ? "+" : ""}${v.toFixed(1)}`, x + barW / 2,
        v >= 0 ? Math.min(y0, y1) - 8 : Math.max(y0, y1) + 12);
    });
    ctx.fillStyle = muted;
    ctx.textAlign = "center";
    ctx.textBaseline = "alphabetic";
    ctx.fillText(lab, cx, h - pad.b + 18);
    ctx.textBaseline = "middle";
  });

  ctx.textAlign = "left";
  ctx.fillStyle = beforeColor;
  ctx.fillText(translate("■ avant"), pad.l, 11);
  ctx.fillStyle = afterColor;
  ctx.fillText(translate("■ après"), pad.l + 52, 11);
}

/** Pas de graduations verticales « rond » (2, 5, 10, 20 dB). */
function niceStep(span, target = 7) {
  const raw = span / target;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const n = raw / pow;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow;
}

/**
 * Retire les handlers posés par ``drawSpectrum`` (clic/survol) — à appeler
 * quand le graphique est remplacé par un autre tracé (ex. vue « Broad »).
 */
export function offSpectrumEvents(canvas) {
  for (const [key, evName] of [["_tmClick", "click"], ["_tmMove", "mousemove"]]) {
    if (canvas[key]) canvas.removeEventListener(evName, canvas[key]);
    canvas[key] = null;
  }
}

/**
 * Dessine le graphique.
 *
 * ``bands``  : [{lo, hi, color}] — régions ombrées (ex. P10/P90 d'une section).
 * ``lines``  : [{centers, values, color, width, dash, label}] — courbes.
 * ``xRange`` : [min, max] Hz ; sinon déduit des courbes.
 * ``yMin/yMax`` : bornes forcées ; sinon déduites des données.
 */
export function drawSpectrum(canvas, { xRange, lines = [], bands = [], yMin, yMax, zero = true,
  onClick = null, onMove = null, cursor = null } = {}) {
  const box = canvas.getBoundingClientRect();
  const w = Math.max(240, Math.round(box.width || canvas.parentElement?.clientWidth || 640));
  const h = Math.max(160, Math.round(box.height || 300));
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const surface = css("--surface", "#fff");
  const line = css("--line", "#e4e1db");
  const muted = css("--muted", "#8a857c");
  ctx.fillStyle = surface;
  ctx.fillRect(0, 0, w, h);

  // handlers de clic/survol retirés d'abord : un tracé vide ne doit rien garder
  offSpectrumEvents(canvas);

  // ------------------------------------------------------------- bornes
  const all = [...lines.flatMap((l) => l.values),
    ...bands.flatMap((b) => [...(b.lo || []), ...(b.hi || [])])].filter(Number.isFinite);
  if (!all.length) return;

  let [fMin, fMax] = xRange || [Infinity, -Infinity];
  if (!xRange) {
    for (const l of lines) {
      if (l.centers?.length) { fMin = Math.min(fMin, l.centers[0]); fMax = Math.max(fMax, l.centers[l.centers.length - 1]); }
    }
    fMin = Number.isFinite(fMin) ? fMin : 20;
    fMax = Number.isFinite(fMax) ? fMax : 20000;
  }
  let lo = yMin ?? Math.min(...all);
  let hi = yMax ?? Math.max(...all);
  if (zero) { lo = Math.min(lo, -1); hi = Math.max(hi, 1); }
  const padY = Math.max(1, (hi - lo) * 0.08);
  lo -= padY; hi += padY;
  const stepY = niceStep(hi - lo);
  lo = Math.floor(lo / stepY) * stepY;
  hi = Math.ceil(hi / stepY) * stepY;

  const innerW = w - PAD.l - PAD.r;
  const innerH = h - PAD.t - PAD.b;
  const X = (f) => PAD.l + ((Math.log10(f) - Math.log10(fMin)) / (Math.log10(fMax) - Math.log10(fMin))) * innerW;
  const Y = (db) => PAD.t + (1 - (db - lo) / (hi - lo)) * innerH;

  // ------------------------------------------- clic → fréquence (B5, solo)
  const freqAt = (ev) => {
    const box2 = canvas.getBoundingClientRect();
    const px = (ev.clientX - box2.left) * (w / (box2.width || w));
    if (px < PAD.l || px > w - PAD.r) return null;
    const t = (px - PAD.l) / innerW;
    return Math.min(Math.max(10 ** (Math.log10(fMin) + t * (Math.log10(fMax) - Math.log10(fMin))), fMin), fMax);
  };
  if (typeof onClick === "function") {
    canvas._tmClick = (ev) => { const f = freqAt(ev); if (f != null) onClick(f, ev); };
    canvas.addEventListener("click", canvas._tmClick);
  }
  if (typeof onMove === "function") {
    canvas._tmMove = (ev) => { const f = freqAt(ev); if (f != null) onMove(f, ev); };
    canvas.addEventListener("mousemove", canvas._tmMove);
  }

  // ------------------------------------------------------------- grille
  ctx.font = `11px ${css("--font", "system-ui")}`;
  ctx.textBaseline = "middle";
  ctx.strokeStyle = line;
  ctx.fillStyle = muted;
  ctx.lineWidth = 1;
  for (let db = lo; db <= hi + 1e-9; db += stepY) {
    const y = Math.round(Y(db)) + 0.5;
    ctx.globalAlpha = Math.abs(db) < 1e-9 && zero ? 1 : 0.7;
    ctx.beginPath();
    ctx.moveTo(PAD.l, y);
    ctx.lineTo(w - PAD.r, y);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.textAlign = "right";
    ctx.fillText(`${db > 0 ? "+" : ""}${Number(db.toFixed(2))}`, PAD.l - 7, y);
  }
  ctx.textAlign = "right";
  ctx.fillStyle = muted;
  ctx.fillText("dB", PAD.l - 7, 11);
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  // Réserver une place à la dernière graduation, même sur écran étroit.
  let previousRight = -Infinity;
  const lastTick = TICKS.filter(f => f >= fMin && f <= fMax).pop();
  const lastLeft = lastTick ? X(lastTick) - ctx.measureText(tickLabel(lastTick)).width / 2 : Infinity;
  for (const f of TICKS) {
    if (f < fMin || f > fMax) continue;
    const x = Math.round(X(f)) + 0.5;
    ctx.strokeStyle = line;
    ctx.globalAlpha = 0.55;
    ctx.beginPath();
    ctx.moveTo(x, PAD.t);
    ctx.lineTo(x, h - PAD.b);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.fillStyle = muted;
    const label = tickLabel(f);
    const half = ctx.measureText(label).width / 2;
    if (x - half < previousRight + 6 || (f !== lastTick && x + half > lastLeft - 6)) continue;
    ctx.fillText(label, x, h - PAD.b + 15);
    previousRight = x + half;
  }

  // ------------------------------------------------------------- régions
  for (const b of bands) {
    if (!b.hi?.length) continue;
    const base = b.base || b.lo;
    ctx.beginPath();
    b.hi.forEach((v, i) => (i ? ctx.lineTo(X(b.x[i]), Y(v)) : ctx.moveTo(X(b.x[i]), Y(v))));
    for (let i = (base?.length || 0) - 1; i >= 0; i--) ctx.lineTo(X(b.x[i]), Y(base[i]));
    ctx.closePath();
    ctx.fillStyle = b.color || "rgba(47,91,211,.14)";
    ctx.fill();
  }

  // --------------------------------------------------- repère du solo (B5)
  if (Number.isFinite(cursor) && cursor >= fMin && cursor <= fMax) {
    const xc = Math.round(X(cursor)) + 0.5;
    ctx.save();
    ctx.strokeStyle = css("--accent", "#2f5bd3");
    ctx.globalAlpha = 0.6;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(xc, PAD.t);
    ctx.lineTo(xc, h - PAD.b);
    ctx.stroke();
    ctx.restore();
  }

  // ------------------------------------------------------------- courbes
  for (const l of lines) {
    if (!l.values?.length) continue;
    ctx.beginPath();
    l.values.forEach((v, i) => (i ? ctx.lineTo(X(l.centers[i]), Y(v)) : ctx.moveTo(X(l.centers[i]), Y(v))));
    ctx.strokeStyle = l.color || css("--accent", "#2f5bd3");
    ctx.lineWidth = l.width || 2;
    ctx.setLineDash(l.dash || []);
    ctx.lineJoin = "round";
    ctx.stroke();
    ctx.setLineDash([]);
  }
}

/**
 * Courbe de loudness court terme + sélection de plage à la souris (B4).
 *
 * ``points`` : ``[[t_s, dB], …]`` (``null`` = valeur non finie → trou dans le
 * tracé, jamais de Infinity dans le JSON).
 * ``sel``    : ``[t0, t1]`` surlignée.
 * ``onSel(range, done)`` : appelé à chaque mouvement (``done=false``) puis au
 * relâchement (``done=true``) — c'est la sélection à la souris demandée par B4.
 */
export function drawLoudness(canvas, { points = [], sel = null, onSel = null } = {}) {
  const box = canvas.getBoundingClientRect();
  const w = Math.max(240, Math.round(box.width || canvas.parentElement?.clientWidth || 640));
  const h = Math.max(72, Math.round(box.height || 96));
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const surface = css("--surface", "#fff");
  const muted = css("--muted", "#8a857c");
  const accent = css("--accent", "#2f5bd3");
  ctx.fillStyle = surface;
  ctx.fillRect(0, 0, w, h);

  const pad = { l: 36, r: 8, t: 8, b: 16 };
  const innerW = Math.max(1, w - pad.l - pad.r);
  const innerH = Math.max(1, h - pad.t - pad.b);
  const finite = points.filter((p) => Number.isFinite(p[1]));
  const tMax = Math.max(points.length ? points[points.length - 1][0] : 1, 1e-3);
  const X = (t) => pad.l + (Math.min(Math.max(t, 0), tMax) / tMax) * innerW;
  let lo = -60, hi = 0;
  if (finite.length) {
    lo = Math.min(...finite.map((p) => p[1]));
    hi = Math.max(...finite.map((p) => p[1]));
    if (hi - lo < 6) { const c = (hi + lo) / 2; lo = c - 3; hi = c + 3; }
  }
  const Y = (db) => pad.t + (1 - (db - lo) / (hi - lo)) * innerH;

  if (sel && sel[1] > sel[0]) {                       // portion choisie
    ctx.globalAlpha = 0.16;
    ctx.fillStyle = accent;
    ctx.fillRect(X(sel[0]), pad.t, X(sel[1]) - X(sel[0]), innerH);
    ctx.globalAlpha = 1;
  }

  ctx.strokeStyle = accent;                           // courbe de loudness
  ctx.lineWidth = 1.5;
  ctx.lineJoin = "round";
  ctx.beginPath();
  let pen = false;
  for (const [t, db] of points) {
    if (!Number.isFinite(db)) { pen = false; continue; }
    if (pen) ctx.lineTo(X(t), Y(db)); else { ctx.moveTo(X(t), Y(db)); pen = true; }
  }
  ctx.stroke();

  ctx.fillStyle = muted;                             // graduations
  ctx.font = `10px ${css("--font", "system-ui")}`;
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  ctx.fillText(`${hi.toFixed(0)}`, pad.l - 5, pad.t + 5);
  ctx.fillText(`${lo.toFixed(0)}`, pad.l - 5, pad.t + innerH - 5);
  ctx.textAlign = "left";
  ctx.fillText("0 s", pad.l, h - 5);
  ctx.textAlign = "right";
  ctx.fillText(`${tMax.toFixed(0)} s`, w - pad.r, h - 5);

  canvas.style.touchAction = "none";
  if (onSel) {
    const toT = (ev) => {
      const r = canvas.getBoundingClientRect();
      const x = ((ev.clientX - r.left) / Math.max(r.width, 1)) * w;
      return Math.min(Math.max(((x - pad.l) / innerW) * tMax, 0), tMax);
    };
    // l'état du glisser vit sur le canvas : le tracé recrée ses handlers à
    // chaque mouvement, la closure serait perdue au milieu du geste
    canvas.onpointerdown = (ev) => {
      canvas._tmStart = toT(ev);
      try { canvas.setPointerCapture(ev.pointerId); } catch { /* pointeur synthétique */ }
    };
    canvas.onpointermove = (ev) => {
      if (canvas._tmStart === null || canvas._tmStart === undefined) return;
      const t = toT(ev);
      onSel([Math.min(canvas._tmStart, t), Math.max(canvas._tmStart, t)], false);
    };
    canvas.onpointerup = (ev) => {
      if (canvas._tmStart === null || canvas._tmStart === undefined) return;
      const t = toT(ev);
      const range = [Math.min(canvas._tmStart, t), Math.max(canvas._tmStart, t)];
      canvas._tmStart = null;
      onSel(range, true);
    };
    canvas.onpointercancel = () => { canvas._tmStart = null; };
  } else {
    canvas.onpointerdown = canvas.onpointermove = canvas.onpointerup = null;
  }
}
