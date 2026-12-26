import { test } from "node:test";
import assert from "node:assert/strict";
import { audioImportMessage, compatibleTools, midiImportMessage, newDocuments } from "../../web/js/imports.js";

const ids = (...names) => compatibleTools(names.map(name => ({ name }))).map(tool => tool.id);

test("l’accueil ne propose que les outils compatibles avec tout le lot audio", () => {
  assert.deepEqual(ids("une prise.WAV", "flute.AIF"), ["calibration", "sendcal", "tonalmatch"]);
  assert.deepEqual(ids("flute.wav", "alto.mp3"), ["calibration", "tonalmatch"]);
  assert.deepEqual(ids("alto.flac", "retour.m4a"), ["sendcal"]);
  assert.deepEqual(ids("alto.ogg", "fichier.mp3"), ["tonalmatch"]);
  assert.deepEqual(ids("export.wav", "partition.pdf"), []);
});

test("un seul MIDI ou projet, plusieurs PDF autorisés", () => {
  assert.deepEqual(ids("essai.v2.Midi"), ["articulations", "humanizer"]);
  assert.deepEqual(ids("essai.smf"), ["articulations"]);
  assert.deepEqual(ids("essai.mid", "suite.mid"), []);
  assert.deepEqual(ids("orchestre.json"), ["stagecal"]);
  assert.deepEqual(ids("piano.json", "bois.json"), []);
  assert.deepEqual(ids("page.PDF", "suite.pdf"), ["ocr"]);
  assert.deepEqual(ids("midi"), []);
  assert.deepEqual(ids(), []);
});

test("la file PDF écarte les doublons en préservant l’ordre et les versions modifiées", () => {
  const scan = { name: "scan.pdf", size: 12, lastModified: 1 };
  const page = { ...scan, name: "page.pdf" };
  const modified = { ...scan, lastModified: 2 };
  const queue = [scan];
  assert.deepEqual(newDocuments(queue, [{ ...scan }, page, modified, { ...page }]), [page, modified]);
  assert.deepEqual(queue, [scan]);
});

test("un MIDI tronqué explique la reprise possible, y compris avec un serveur déjà ouvert", () => {
  const initial = midiImportMessage("vide.mid", "Fichier MIDI illisible : ", false);
  assert.match(initial, /exportez de nouveau/);
  assert.doesNotMatch(initial, /précédent/);
  const retry = midiImportMessage("bis.mid", "Fichier MIDI invalide : EOFError", true);
  assert.match(retry, /précédent reste chargé/);
  assert.doesNotMatch(retry, /EOFError/);
  assert.match(midiImportMessage("lot.mid", "Limite de 50 Mio dépassée."), /50 Mio/);
});

test("le diagnostic audio masque le chemin du décodeur et conserve les messages métier", () => {
  const text = audioImportMessage("Error opening '/tmp/session/uploads/part.wav': Format not recognised.");
  assert.match(text, /WAV/);
  assert.doesNotMatch(text, /uploads/);
  assert.equal(audioImportMessage("Cinq canaux maximum."), "Cinq canaux maximum.");
});
