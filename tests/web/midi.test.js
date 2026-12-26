import { test } from "node:test";
import assert from "node:assert/strict";
import { parseMidi } from "../../web/js/midi.js";

const end = [0, 255, 47, 0];
const on = [0, 144, 60, 90];
const off = [131, 96, 128, 60, 0];
function midi(...tracks) {
  const size = n => [n >>> 24, n >>> 16, n >>> 8, n];
  const header = [77, 84, 104, 100, ...size(6), 0, tracks.length === 1 ? 0 : 1, 0, tracks.length, 1, 224];
  return Uint8Array.from([...header, ...tracks.flatMap(t => [77, 84, 114, 107, ...size(t.length), ...t])]).buffer;
}

test("les messages SysEx de longueur variable ne décalent pas la lecture", () => {
  for (const status of [0xf0, 0xf7]) {
    const data = midi([0, status, 129, 0, ...Array(127).fill(0), 247, ...on, ...off, ...end]);
    assert.deepEqual(parseMidi(data).notes, [{ st: 0, et: 0.5, pitch: 60, vel: 90, ch: 0, track: 0 }]);
  }
});

test("le tempo de la piste conductrice s’applique aux notes et aux contrôleurs", () => {
  const tempo = [131, 96, 255, 81, 3, 15, 66, 64, ...end]; // 1 seconde par noire après 480 ticks
  const out = parseMidi(midi(tempo, [...on, 135, 64, 144, 60, 0, 0, 176, 11, 64, ...end]));
  assert.equal(out.duration, 1.5);
  assert.equal(out.tracks, 2);
  assert.equal(out.notes[0].track, 1);
  assert.equal(out.cc[0].time, 1.5);
  assert.equal(out.cc[0].num, 11);
});

test("statut implicite, deux notes de même hauteur et fermeture FIFO", () => {
  const out = parseMidi(midi([...on, 120, 60, 80, 120, 60, 0, 120, 60, 0, ...end]));
  assert.deepEqual(out.notes.map(n => [n.st, n.et, n.vel]), [[0, 0.25, 90], [0.125, 0.375, 80]]);
});

test("une note sans relâchement est fermée à la fin de sa piste", () => {
  const parsed = parseMidi(midi([...on, 131, 96, 255, 47, 0]));
  assert.equal(parsed.duration, 0.5);
});

test("un fichier tronqué ne peut pas emprunter des octets à la piste suivante", () => {
  for (const data of [midi([0, 255, 81, 3, 0], end), midi([0, 64, 127]), midi([0, 144, 60, 200]),
    midi([255, 255, 255, 255, 0]), midi(end).slice(0, -1), new ArrayBuffer(0)]) {
    assert.throws(() => parseMidi(data), /MIDI/);
  }
  const header = midi(end);
  new DataView(header).setUint16(12, 0);
  assert.throws(() => parseMidi(header), /résolution/);
});
