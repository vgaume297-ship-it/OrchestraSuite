import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { readStageFile, stageRequest } from "../../web/js/stage-project.js";

const layout = { type: "big_band", variante: "standard", instruments: [] };
const disposition = { type: "big_band", variante: "standard", tolerance: 0 };
const projet = { nom: "Essai", pistes: [{ id: "p1", nom: "Alto" }] };

test("la disposition sauvegardée prime sur le choix courant, même à tolérance nulle", () => {
  const saved = { projet, disposition };
  assert.deepEqual(stageRequest(saved, null), saved);
  assert.deepEqual(stageRequest(saved, { type: "different" }), saved);
  assert.deepEqual(stageRequest(projet, layout, 0), saved);
  assert.throws(() => stageRequest({ pistes: null }, layout), /liste de pistes/);
  assert.throws(() => stageRequest(projet, null), /disposition/);
});

test("l’exemple distribué s’ouvre sans sélection préalable", async () => {
  const example = readFileSync(new URL("../../suite/stagecal/exemples/projet_exemple.json", import.meta.url), "utf8");
  const file = new File(["\uFEFF", example], "pupitres.JSON");
  const doc = stageRequest(await readStageFile(file), null);
  assert.equal(doc.disposition.type, "symphonic_orchestra");
  assert.equal(doc.projet.pistes.length, 10);
});

test("fichier vide, taille excessive ou type incorrect", async () => {
  await assert.rejects(readStageFile(new File([""], "pupitres.json")), /illisible/);
  await assert.rejects(readStageFile({ name: "test.json", size: 2 ** 21 + 1 }), /2 Mio/);
  await assert.rejects(readStageFile(new File(["{}"], "notes.txt")), /format JSON/);
});
