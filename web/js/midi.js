import { translate } from "./i18n.js";
// Lecture MIDI côté navigateur, piano-roll et lecteur de pré-écoute (WebAudio).
// Utilisé par Humanizer et Articulations pour visualiser et écouter le résultat.

/** Décode un fichier MIDI (ArrayBuffer) → {notes, cc, duration, tracks}. */
export function parseMidi(buf) {
  const d = new DataView(buf);
  let p = 0, end = d.byteLength;
  const requireBytes = (size) => {
    if (p + size > end) throw new Error(translate("Événement ou piste MIDI incomplet."));
  };
  const byte = () => { requireBytes(1); return d.getUint8(p++); };
  const dataByte = () => {
    const n = byte();
    if (n > 127) throw new Error(translate("Valeur de donnée MIDI invalide."));
    return n;
  };
  const chunk = () => String.fromCharCode(byte(), byte(), byte(), byte());
  const u32 = () => { requireBytes(4); const v = d.getUint32(p); p += 4; return v; };
  const u16 = () => { requireBytes(2); const v = d.getUint16(p); p += 2; return v; };
  const vlq = () => {
    let v = 0;
    for (let i = 0; i < 4; i++) {
      const part = byte();
      v = v * 128 + (part & 0x7f);
      if (!(part & 0x80)) return v;
    }
    throw new Error(translate("Longueur MIDI invalide."));
  };

  if (chunk() !== "MThd") throw new Error(translate("En-tête MIDI invalide."));
  const hlen = u32();
  if (hlen < 6) throw new Error(translate("En-tête MIDI trop court."));
  requireBytes(hlen);
  const format = u16(), ntrk = u16(), division = u16();
  if (format > 1 || !ntrk || (format === 0 && ntrk !== 1)) throw new Error(translate("Utilisez un MIDI de type 0 ou 1."));
  if (!division || division & 0x8000) throw new Error(translate("L’aperçu requiert une résolution en impulsions par noire."));
  p += hlen - 6;

  const tempos = [{ tick: 0, us: 500000 }];
  const raw = [];
  const ccRaw = [];
  for (let track = 0; track < ntrk; track++) {
    end = d.byteLength;
    if (chunk() !== "MTrk") throw new Error(translate("Piste MIDI attendue."));
    const size = u32();
    requireBytes(size);
    end = p + size;
    let tick = 0, running = 0;
    const pending = new Map();
    const close = (key) => {
      const q = pending.get(key);
      if (!q) return;
      const on = q.events[q.offset];
      if (tick <= on.st) return;
      on.et = tick;
      raw.push(on);
      if (++q.offset === q.events.length) pending.delete(key);
    };
    while (p < end) {
      tick += vlq();
      requireBytes(1);
      const status = d.getUint8(p) & 0x80 ? byte() : running;
      if (!status) throw new Error(translate("Événement MIDI sans statut."));
      if (status === 0xff || status === 0xf0 || status === 0xf7) {
        running = 0;
        const type = status === 0xff ? byte() : null;
        const length = vlq();
        requireBytes(length);
        if (type === 0x51 && length === 3) {
          const us = (byte() << 16) | (byte() << 8) | byte();
          if (!us) throw new Error(translate("Tempo MIDI nul."));
          tempos.push({ tick, us });
        } else {
          p += length;
        }
        continue;
      }
      if (status >= 0xf0) throw new Error(translate("Événement système MIDI non pris en charge."));
      running = status;
      const kind = status & 0xf0, ch = status & 0x0f;
      const a = dataByte();
      if (kind === 0xc0 || kind === 0xd0) continue;
      const b = dataByte();
      const key = ch * 128 + a;
      if (kind === 0x90 && b) {
        if (!pending.has(key)) pending.set(key, { events: [], offset: 0 });
        pending.get(key).events.push({ st: tick, pitch: a, vel: b, ch, track });
      } else if (kind === 0x80 || kind === 0x90) {
        close(key);
      } else if (kind === 0xb0) {
        ccRaw.push({ tick, ch, num: a, val: b, track });
      }
    }
    // Même règle que le lecteur Python pour les notes tenues jusqu’à la fin.
    for (const q of pending.values()) {
      for (let i = q.offset; i < q.events.length; i++) {
        const on = q.events[i];
        if (tick > on.st) raw.push({ ...on, et: tick });
      }
    }
  }

  tempos.sort((a, b) => a.tick - b.tick);
  const ticks = [], secs = [];
  let acc = 0, lastTick = 0, lastUs = 500000;
  for (const tp of tempos) {
    acc += ((tp.tick - lastTick) * lastUs) / (division * 1e6);
    ticks.push(tp.tick); secs.push(acc);
    lastTick = tp.tick; lastUs = tp.us;
  }
  const toSec = (tk) => {
    let lo = 0, hi = ticks.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (ticks[mid] <= tk) lo = mid; else hi = mid - 1; }
    return secs[lo] + ((tk - ticks[lo]) * tempos[lo].us) / (division * 1e6);
  };

  let duration = 0;
  for (const note of raw) {
    note.st = toSec(note.st);
    note.et = toSec(note.et);
    duration = Math.max(duration, note.et);
  }
  for (const cc of ccRaw) cc.time = toSec(cc.tick);
  return { notes: raw, cc: ccRaw, duration, tracks: ntrk };
}

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Piano-roll sur canvas. ``draw({main, ghost, playhead, ccLanes})``. */
export class PianoRoll {
  constructor(canvas, height = 280) {
    this.cv = canvas;
    this.h = height;
    this.state = {};
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  draw(next) {
    if (next) this.state = { ...this.state, ...next };
    const { main, ghost, playhead = 0, emptyText = translate("Aucune note à afficher") } = this.state;
    const cv = this.cv;
    const w = cv.clientWidth;
    if (!w) return;
    const H = this.h;
    const dpr = window.devicePixelRatio || 1;
    // À la lecture, déplacer uniquement le curseur. Le fond est recalculé si
    // le MIDI, la superposition, le thème ou la taille change.
    if (next && Object.keys(next).length === 1 && "playhead" in next && this.background
        && this.background.width === Math.floor(w * dpr)) {
      const ctx = cv.getContext("2d");
      ctx.drawImage(this.background, 0, 0, w, H);
      this._cursor(ctx, playhead);
      return;
    }
    this.background = null;
    cv.width = w * dpr;
    cv.height = H * dpr;
    cv.style.height = `${H}px`;
    const ctx = cv.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.fillStyle = css("--surface-2");
    ctx.fillRect(0, 0, w, H);
    const muted = css("--muted");
    const grid = css("--border");
    if (!main || !main.notes.length) {
      ctx.fillStyle = muted;
      ctx.font = "12px -apple-system, sans-serif";
      ctx.fillText(emptyText, 16, H / 2);
      return;
    }
    const dur = Math.max(main.duration, ghost ? ghost.duration : 0, 0.001);
    let pMin = 127, pMax = 0;
    for (const notes of [main.notes, ghost?.notes || []]) {
      for (const n of notes) { pMin = Math.min(pMin, n.pitch); pMax = Math.max(pMax, n.pitch); }
    }
    pMin -= 2; pMax += 2;
    // CC musicaux seulement (les RPN/NRPN 6, 38, 98–101 et changements de banque ne sont pas tracés)
    // Une seule piste tracée (celle qui a le plus de points), sinon les courbes de
    // dizaines de pistes s'entremêlent en zigzag.
    const TECH = new Set([0, 6, 32, 38, 96, 97, 98, 99, 100, 101, 120, 121, 123]);
    const musical = (main.cc || []).filter((c) => !TECH.has(c.num));
    const perTrack = new Map();
    for (const c of musical) perTrack.set(c.track, (perTrack.get(c.track) || 0) + 1);
    const ccTrack = [...perTrack.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
    const ccs = musical.filter((c) => c.track === ccTrack);
    const hasCC = ccs.length > 1;
    const padL = 34, padR = 8, padT = 8, padB = 20, ccH = hasCC ? 44 : 0;
    const iw = w - padL - padR, ih = H - padT - padB - ccH - (hasCC ? 6 : 0);
    const X = (t) => padL + (t / dur) * iw;
    const Y = (pt) => padT + (1 - (pt - pMin) / (pMax - pMin)) * ih;
    const rowH = Math.max(ih / (pMax - pMin) - 0.5, 1.5);

    ctx.font = "10px ui-monospace, Menlo, monospace";
    const steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120];
    const divisions = Math.max(1, Math.floor(iw / 80));
    const step = steps.find((s) => dur / s <= divisions) || Math.ceil(dur / divisions / 60) * 60;
    for (let t = 0; t <= dur; t += step) {
      const x = X(t);
      ctx.strokeStyle = grid;
      ctx.beginPath(); ctx.moveTo(x, padT); ctx.lineTo(x, H - padB); ctx.stroke();
      ctx.fillStyle = muted;
      const m = Math.floor(t / 60), s = Math.floor(t % 60);
      const label = `${m}:${String(s).padStart(2, "0")}${t % 1 ? ",5" : ""}`;
      ctx.fillText(label, Math.min(x + 3, w - ctx.measureText(label).width - 3), H - 6);
    }
    for (let pt = Math.ceil(pMin); pt <= pMax; pt++) {
      if (pt % 12 !== 0) continue;
      const y = Y(pt);
      ctx.strokeStyle = grid;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(w - padR, y); ctx.stroke();
      ctx.fillStyle = muted;
      ctx.fillText(`C${pt / 12 - 1}`, 4, y + 3);
    }
    if (ghost) {
      ctx.strokeStyle = muted;
      ctx.globalAlpha = 0.6;
      for (const n of ghost.notes) ctx.strokeRect(X(n.st) + 0.5, Y(n.pitch) + 0.5, Math.max(X(n.et) - X(n.st), 1.5), rowH);
      ctx.globalAlpha = 1;
    }
    // couleur unique, opacité = vélocité (lecture immédiate des nuances)
    ctx.fillStyle = css("--accent");
    for (const n of main.notes) {
      ctx.globalAlpha = 0.25 + 0.75 * (n.vel / 127);
      ctx.fillRect(X(n.st), Y(n.pitch), Math.max(X(n.et) - X(n.st), 1.5), rowH);
    }
    ctx.globalAlpha = 1;
    if (hasCC) {
      const top = H - padB - ccH;
      ctx.fillStyle = css("--surface-3");
      ctx.fillRect(padL, top, iw, ccH);
      const nums = [...new Set(ccs.map((c) => c.num))].slice(0, 4);
      const colors = [css("--accent"), css("--warn"), css("--ok"), css("--err")];
      nums.forEach((num, i) => {
        const pts = ccs.filter((c) => c.num === num).sort((a, b) => a.time - b.time);
        if (pts.length < 2) return;
        ctx.strokeStyle = colors[i];
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        pts.forEach((c, k) => { const x = X(c.time), y = top + ccH - (c.val / 127) * ccH; k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
        ctx.stroke();
        ctx.fillStyle = colors[i];
        ctx.fillText(`CC${num}${perTrack.size > 1 ? translate` · piste ${ccTrack}` : ""}`, padL + 4 + i * 90, top + 11);
      });
      ctx.lineWidth = 1;
    }
    this.background = document.createElement("canvas");
    this.background.width = cv.width;
    this.background.height = cv.height;
    this.background.getContext("2d").drawImage(cv, 0, 0);
    this._cursor = (context, time) => {
      if (!(time > 0)) return;
      context.strokeStyle = css("--err");
      context.lineWidth = 1.5;
      const x = X(time);
      context.beginPath(); context.moveTo(x, padT); context.lineTo(x, H - padB); context.stroke();
      context.lineWidth = 1;
    };
    this._cursor(ctx, playhead);
  }
}

/** Lecteur de pré-écoute (synthèse simple), pour juger timing et dynamique. */
export class Player {
  constructor({ onTick, onEnd } = {}) {
    this.ctx = null;
    this.timer = null;
    this.onTick = onTick;
    this.onEnd = onEnd;
  }

  get playing() { return !!this.ctx; }

  play(parsed) {
    this.stop(true);
    if (!parsed || !parsed.notes.length) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    const c = (this.ctx = new AC());
    const comp = c.createDynamicsCompressor();
    comp.threshold.value = -18; comp.ratio.value = 8;
    this.master = c.createGain();
    this.master.gain.value = 0.85;
    this.master.connect(comp); comp.connect(c.destination);
    this.notes = [...parsed.notes].sort((a, b) => a.st - b.st);
    this.duration = parsed.duration;
    this.i = 0;
    this.t0 = c.currentTime + 0.12;
    const b = c.createBuffer(1, (c.sampleRate * 0.3) | 0, c.sampleRate);
    const ch = b.getChannelData(0);
    for (let i = 0; i < ch.length; i++) ch[i] = Math.random() * 2 - 1;
    this.noise = b;
    this.timer = setInterval(() => this.tick(), 50);
    this.tick();
  }

  tick() {
    const c = this.ctx;
    if (!c) return;
    const horizon = c.currentTime + 0.4;
    while (this.i < this.notes.length && this.t0 + this.notes[this.i].st < horizon) {
      const n = this.notes[this.i++];
      this.voice(n, Math.max(this.t0 + n.st, c.currentTime + 0.005));
    }
    const rel = Math.max(0, c.currentTime - this.t0);
    this.onTick?.(rel, this.duration);
    if (rel > this.duration + 0.7) this.stop();
  }

  voice(n, when) {
    const c = this.ctx;
    const dur = Math.max(0.06, n.et - n.st);
    const vol = Math.pow(n.vel / 127, 1.6) * 0.3;
    if (n.ch === 9) return this.drum(n.pitch, when, vol);
    const f = 440 * Math.pow(2, (n.pitch - 69) / 12);
    const o1 = c.createOscillator(); o1.type = "triangle"; o1.frequency.value = f;
    const o2 = c.createOscillator(); o2.type = "sine"; o2.frequency.value = f; o2.detune.value = 6;
    const g = c.createGain();
    g.gain.setValueAtTime(0, when);
    g.gain.linearRampToValueAtTime(vol, when + 0.008);
    g.gain.exponentialRampToValueAtTime(Math.max(vol * 0.55, 0.0005), when + Math.min(0.22, dur));
    g.gain.setTargetAtTime(0.0001, when + dur, 0.035);
    o1.connect(g); o2.connect(g); g.connect(this.master);
    o1.start(when); o2.start(when);
    o1.stop(when + dur + 0.3); o2.stop(when + dur + 0.3);
  }

  drum(pitch, when, vol) {
    const c = this.ctx;
    if (pitch < 42) {
      const o = c.createOscillator(); o.type = "sine";
      o.frequency.setValueAtTime(140, when);
      o.frequency.exponentialRampToValueAtTime(45, when + 0.12);
      const g = c.createGain();
      g.gain.setValueAtTime(vol * 1.5, when);
      g.gain.exponentialRampToValueAtTime(0.001, when + 0.22);
      o.connect(g); g.connect(this.master);
      o.start(when); o.stop(when + 0.25);
      return;
    }
    const src = c.createBufferSource(); src.buffer = this.noise;
    const flt = c.createBiquadFilter();
    flt.type = pitch < 60 ? "bandpass" : "highpass";
    flt.frequency.value = pitch < 60 ? 1800 : 7000;
    const g = c.createGain();
    const len = pitch < 60 ? 0.14 : 0.05;
    g.gain.setValueAtTime(vol * (pitch < 60 ? 1.1 : 0.7), when);
    g.gain.exponentialRampToValueAtTime(0.001, when + len);
    src.connect(flt); flt.connect(g); g.connect(this.master);
    src.start(when); src.stop(when + len + 0.02);
  }

  stop(silent = false) {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    if (this.ctx) { try { this.ctx.close(); } catch (e) { /* déjà fermé */ } this.ctx = null; }
    this.master = this.noise = this.notes = null;
    if (!silent) this.onEnd?.();
  }
}
